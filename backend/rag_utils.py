import base64
from contextlib import contextmanager
import io
import os
import re
import sqlite3
from typing import Any, Iterator

from PIL import Image, ImageOps
from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

try:
    from core.config import DB_PATH
    from db.database import get_connection as _shared_get_connection, is_postgres
except ImportError:
    _ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DB_PATH = os.path.join(_ROOT_DIR, "chatbot.db")
    _shared_get_connection = None

    def is_postgres() -> bool:
        return False


@contextmanager
def _rag_connection() -> Iterator[Any]:
    if _shared_get_connection is not None:
        with _shared_get_connection() as conn:
            yield conn
    else:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        try:
            yield conn
        finally:
            conn.close()

SUPPORTED_EXTENSIONS = {
    "pdf", "txt", "md", "csv", "json", "py", "js", "ts",
    "html", "css", "java", "cpp", "c", "log", "yaml", "yml", "xml",
}
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
ALL_UPLOAD_EXTENSIONS = SUPPORTED_EXTENSIONS | IMAGE_EXTENSIONS


def is_image_file(filename: str) -> bool:
    """Return True if the uploaded filename is a supported image format."""
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    return ext in IMAGE_EXTENSIONS


def prepare_image_data_url(raw_bytes: bytes, max_dim: int = 1024) -> tuple[str, bytes]:
    """Normalize, resize, and encode an image to a JPEG data URL and thumbnail bytes."""
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)

    # Convert transparent/palette images onto a clean white background for JPEG
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    # Groq Vision requires at least 32x32 pixels
    w, h = img.size
    if w < 32 or h < 32:
        scale = max(32 / max(1, w), 32 / max(1, h))
        img = img.resize((max(32, int(w * scale)), max(32, int(h * scale))), Image.Resampling.LANCZOS)
    elif max(w, h) > max_dim:
        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True)
    jpeg_bytes = buf.getvalue()
    b64 = base64.b64encode(jpeg_bytes).decode("utf-8")
    return f"data:image/jpeg;base64,{b64}", jpeg_bytes


def init_rag_db() -> None:
    """Create tables for storing thread-scoped documents and chunks."""
    id_col = "SERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with _rag_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS thread_documents (
                id {id_col},
                thread_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                chunk_count INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(thread_id, filename)
            )
            """
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id {id_col},
                thread_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_thread ON document_chunks(thread_id)"
        )
        conn.commit()


def extract_text_from_bytes(filename: str, raw_bytes: bytes) -> str:
    """Extract clean readable text from PDF or text/code files."""
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext == "pdf":
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                pages.append(f"[Page {idx}]\n{page_text}")
        return "\n\n".join(pages)

    # Decode text, markdown, csv, json, code, or logs
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return raw_bytes.decode("latin-1", errors="replace")


def smart_chunk_text(
    text: str,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> list[str]:
    """Split text recursively along paragraph, line, and sentence boundaries."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)
    separators = ["\n\n", "\n", ". ", " "]

    while start < total_len:
        end = min(start + chunk_size, total_len)
        if end < total_len:
            split_at = -1
            for sep in separators:
                candidate = cleaned.rfind(sep, start + int(chunk_size * 0.4), end)
                if candidate != -1:
                    split_at = candidate + len(sep)
                    break
            if split_at != -1:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total_len:
            break
        next_start = max(start + 1, end - chunk_overlap)
        start = next_start

    return chunks


def store_document_chunks(
    thread_id: str,
    filename: str,
    raw_size: int,
    text: str,
) -> dict[str, Any]:
    """Chunk extracted text and persist it under the given thread_id in SQLite."""
    init_rag_db()
    tid = str(thread_id)
    chunks = smart_chunk_text(text)
    if not chunks:
        return {
            "ok": False,
            "filename": filename,
            "chunks": 0,
            "error": "Document was empty after text extraction.",
        }

    with _rag_connection() as conn:
        cur = conn.cursor()
        # Replace older upload with the same filename in this thread
        cur.execute(
            "DELETE FROM document_chunks WHERE thread_id=? AND filename=?",
            (tid, filename),
        )
        cur.execute(
            """
            INSERT INTO thread_documents (thread_id, filename, file_size, chunk_count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(thread_id, filename) DO UPDATE SET
                file_size=excluded.file_size,
                chunk_count=excluded.chunk_count,
                created_at=CURRENT_TIMESTAMP
            """,
            (tid, filename, raw_size, len(chunks)),
        )
        cur.executemany(
            "INSERT INTO document_chunks (thread_id, filename, chunk_index, content) VALUES (?, ?, ?, ?)",
            [(tid, filename, idx, chunk) for idx, chunk in enumerate(chunks, start=1)],
        )
        conn.commit()

    return {
        "ok": True,
        "filename": filename,
        "chunks": len(chunks),
        "chars": len(text),
    }


def ingest_uploaded_file(thread_id: str, filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Extract, chunk, and store an uploaded file scoped to the given chat thread."""
    text = extract_text_from_bytes(filename, raw_bytes)
    if not text.strip():
        return {
            "ok": False,
            "filename": filename,
            "chunks": 0,
            "error": "No extractable text found in this file (scanned/image PDFs are not supported).",
        }
    return store_document_chunks(thread_id, filename, len(raw_bytes), text)


def get_thread_documents(thread_id: str) -> list[dict[str, Any]]:
    """Return metadata of all uploaded documents attached to a thread."""
    init_rag_db()
    with _rag_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT filename, file_size, chunk_count FROM thread_documents WHERE thread_id=? ORDER BY id ASC",
            (str(thread_id),),
        )
        rows = cur.fetchall()
        return [
            {"filename": row[0], "file_size": row[1], "chunk_count": row[2]}
            for row in rows
        ]


def delete_thread_documents(thread_id: str) -> None:
    """Delete all uploaded documents and chunks for a deleted chat thread."""
    init_rag_db()
    with _rag_connection() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM document_chunks WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_documents WHERE thread_id=?", (str(thread_id),))
        conn.commit()


def search_thread_documents(thread_id: str, query: str, top_k: int = 4, max_chars: int = 2800) -> str:
    """Retrieve the most relevant chunks from uploaded documents in this thread using TF-IDF + keyword scoring."""
    init_rag_db()
    with _rag_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT filename, chunk_index, content FROM document_chunks WHERE thread_id=? ORDER BY id ASC",
            (str(thread_id),),
        )
        rows = cur.fetchall()

    if not rows:
        return "No documents have been uploaded in this conversation yet."

    # Small documents fit cleanly without needing ranking
    if len(rows) <= top_k:
        selected = rows
    else:
        texts = [r[2] for r in rows]
        scores = [0.0] * len(rows)

        # TF-IDF cosine similarity (fallback without stop_words if vocabulary is empty)
        for stop_cfg in ("english", None):
            try:
                vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words=stop_cfg)
                matrix = vectorizer.fit_transform(texts + [query])
                sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
                scores = [float(s) for s in sims]
                break
            except ValueError:
                continue

        # Add exact query term overlap boost across content + filename
        q_terms = {t for t in re.findall(r"[a-zA-Z0-9_]+", query.lower()) if len(t) >= 2}
        if q_terms:
            for idx, (fname, _, txt) in enumerate(rows):
                low = f"{fname} {txt}".lower()
                hits = sum(1 for term in q_terms if term in low)
                scores[idx] += 0.15 * (hits / len(q_terms))

        # If no keywords matched (e.g. generic/Hinglish question like 'isame ky hai'), return chunks from the latest upload
        if max(scores, default=0.0) <= 0.0:
            latest_filename = rows[-1][0]
            latest_indices = [i for i, r in enumerate(rows) if r[0] == latest_filename]
            ranked_indices = latest_indices[:top_k]
        else:
            ranked_indices = sorted(range(len(rows)), key=lambda i: scores[i], reverse=True)[:top_k]

            # For summary/overview questions, ensure chunk #1 (index 0) is included for context
            if any(w in query.lower() for w in ("summary", "summarize", "overview", "about", "explain", "what is")):
                if 0 not in ranked_indices:
                    ranked_indices = [0] + ranked_indices[: top_k - 1]

        # Preserve natural reading order of selected chunks
        selected = [rows[i] for i in sorted(ranked_indices)]

    formatted_parts = []
    total_chars = 0
    for filename, chunk_idx, content in selected:
        block = f"[Source: {filename} | Chunk {chunk_idx}]\n{content}"
        if total_chars + len(block) > max_chars and formatted_parts:
            break
        formatted_parts.append(block)
        total_chars += len(block)

    return "\n\n---\n\n".join(formatted_parts)
