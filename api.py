import asyncio
import json
import os
import sqlite3
import threading
import uuid
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel

from backend import (
    DB_PATH,
    DEFAULT_MCP_SERVERS,
    LOCAL_TOOLS,
    MCP_SERVER_CATALOG,
    analyze_uploaded_image,
    get_chatbot,
    get_mcp_status,
    get_thread_messages,
    invoke_with_fallback,
    prepare_edit_turn,
    retrieve_all_threads,
    rollback_last_turn,
    start_mcp_servers_background,
    stream_chat_sync,
    transcribe_audio_bytes,
)
from rag_utils import (
    ALL_UPLOAD_EXTENSIONS,
    delete_thread_documents,
    get_thread_documents,
    ingest_uploaded_file,
    is_image_file,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIST_DIR = os.path.join(BASE_DIR, "frontend", "dist")

app = FastAPI(title="SmartChat AI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -------------------
# SQLite Helpers (Thread Titles & Image Previews)
# -------------------
def _init_ui_tables() -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_titles (
                thread_id TEXT PRIMARY KEY,
                title TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                data_url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_pins (
                thread_id TEXT PRIMARY KEY,
                pinned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


_init_ui_tables()


def _get_saved_thread_title(thread_id: str) -> str | None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute("SELECT title FROM thread_titles WHERE thread_id=?", (str(thread_id),))
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def _save_thread_title(thread_id: str, title: str) -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO thread_titles (thread_id, title)
            VALUES (?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET title=excluded.title
            """,
            (str(thread_id), title),
        )
        conn.commit()
    finally:
        conn.close()


def _save_thread_image(thread_id: str, filename: str, data_url: str) -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO thread_images (thread_id, filename, data_url) VALUES (?, ?, ?)",
            (str(thread_id), filename, data_url),
        )
        conn.commit()
    finally:
        conn.close()


def _get_thread_image_map(thread_id: str) -> dict[str, str]:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT filename, data_url FROM thread_images WHERE thread_id=? ORDER BY id ASC",
            (str(thread_id),),
        )
        return {row[0]: row[1] for row in cur.fetchall()}
    finally:
        conn.close()


def _get_pinned_thread_ids() -> set[str]:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute("SELECT thread_id FROM thread_pins")
        return {str(row[0]) for row in cur.fetchall()}
    finally:
        conn.close()


def _set_thread_pinned(thread_id: str, pinned: bool) -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        if pinned:
            cur.execute(
                """
                INSERT INTO thread_pins (thread_id, pinned_at)
                VALUES (?, CURRENT_TIMESTAMP)
                ON CONFLICT(thread_id) DO UPDATE SET pinned_at=CURRENT_TIMESTAMP
                """,
                (str(thread_id),),
            )
        else:
            cur.execute("DELETE FROM thread_pins WHERE thread_id=?", (str(thread_id),))
        conn.commit()
    finally:
        conn.close()


def _delete_thread_all(thread_id: str) -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM checkpoints WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM writes WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_titles WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_images WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_pins WHERE thread_id=?", (str(thread_id),))
        conn.commit()
    finally:
        conn.close()
    delete_thread_documents(thread_id)


def _resolve_thread_title(thread_id: str) -> str:
    saved = _get_saved_thread_title(thread_id)
    if saved:
        return saved
    try:
        messages = get_thread_messages(thread_id)
        for msg in messages:
            if isinstance(msg, HumanMessage) and msg.content:
                text = str(msg.content).strip()
                if text.startswith("[Attached files:"):
                    lines = text.splitlines()
                    text = "\n".join(lines[1:]).strip() or text
                return (text[:25] + "...") if len(text) > 28 else text
    except Exception:
        pass
    return "Start Chat"


def _generate_title_from_messages(messages: list[Any]) -> str | None:
    turns = []
    for msg in messages:
        if isinstance(msg, HumanMessage) and msg.content:
            turns.append(f"User: {msg.content}")
        elif isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
            turns.append(f"Assistant: {msg.content}")
    if not turns:
        return None

    prompt = (
        "You are a chat title generator. Summarize the following conversation segment into a single, "
        "extremely brief, highly specific topic-based title of 3-5 words. Do not use quotes, punctuation, "
        "or explanations. Just output the clean title.\n\n"
        f"Conversation:\n{chr(10).join(turns[-6:])}\n\nTitle:"
    )
    try:
        title = invoke_with_fallback(prompt).strip()
        title = title.replace('"', "").replace("'", "").replace(".", "").strip()
        return (title[:25] + "...") if len(title) > 28 else title
    except Exception:
        return None


def _get_tool_status_labels(tool_name: str) -> tuple[str, str]:
    exact = {
        "duckduckgo_search": ("🔍 Calling Web Search...", "🔍 Web Search"),
        "get_stock_price": ("📊 Calling Stock Price...", "📊 Stock Price"),
        "calculator": ("🧮 Calling Calculator...", "🧮 Calculator"),
        "search_uploaded_documents": ("📄 Calling Document Search...", "📄 Document Search"),
        "get_current_time": ("⏰ Calling Current Time...", "⏰ Current Time"),
        "convert_time": ("⏰ Calling Timezone Converter...", "⏰ Timezone Converter"),
    }
    if tool_name in exact:
        return exact[tool_name]
    lower = tool_name.lower()
    if any(k in lower for k in ("canva", "design", "folder", "export", "asset", "autofill", "resize")):
        pretty = tool_name.replace("_", " ").replace("-", " ").title()
        return (f"🎨 Calling Canva ({pretty})...", f"🎨 Canva {pretty}")
    return (f"🔧 Calling {tool_name}...", f"🔧 {tool_name}")


def _format_ui_messages(thread_id: str) -> list[dict[str, Any]]:
    messages = get_thread_messages(thread_id)
    image_map = _get_thread_image_map(thread_id)
    history: list[dict[str, Any]] = []

    for msg in messages:
        if isinstance(msg, HumanMessage) and msg.content:
            raw = str(msg.content)
            attached_names: list[str] = []
            display = raw
            if raw.startswith("[Attached files: "):
                first_line, _, rest = raw.partition("\n")
                names_part = first_line.removeprefix("[Attached files: ").removesuffix("]")
                attached_names = [n.strip() for n in names_part.split(",") if n.strip()]
                display = rest.strip()
            images = [
                {"filename": name, "data_url": image_map[name]}
                for name in attached_names
                if name in image_map
            ]
            history.append(
                {
                    "role": "user",
                    "content": display,
                    "attached_files": attached_names,
                    "images": images,
                }
            )
        elif isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
            history.append({"role": "assistant", "content": msg.content})
    return history


# -------------------
# Request Schemas
# -------------------
_ALL_LOCAL_TOOL_NAMES = [t.name for t in LOCAL_TOOLS]


def _parse_local_tools_selection(raw_list: list[str] | None) -> list[str]:
    if raw_list is None:
        return list(_ALL_LOCAL_TOOL_NAMES)
    return [name for name in raw_list if name in _ALL_LOCAL_TOOL_NAMES]


class ToolsSelectionRequest(BaseModel):
    enabled_mcp_servers: list[str]
    enabled_local_tools: list[str] | None = None


class PinThreadRequest(BaseModel):
    pinned: bool


class RenameThreadRequest(BaseModel):
    title: str


class RegenerateRequest(BaseModel):
    thread_id: str
    enabled_mcp_servers: list[str] = []
    enabled_local_tools: list[str] | None = None


class EditTurnRequest(BaseModel):
    thread_id: str
    user_turn_index: int
    message: str
    enabled_mcp_servers: list[str] = []
    enabled_local_tools: list[str] | None = None


# -------------------
# API Routes
# -------------------
@app.get("/api/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/tools")
async def list_tools() -> dict[str, Any]:
    def _build():
        get_chatbot(DEFAULT_MCP_SERVERS)
        return {
            "local_tools": [
                {"name": t.name, "description": (t.description or "").strip()}
                for t in LOCAL_TOOLS
            ],
            "mcp_catalog": {
                k: {
                    "label": v["label"],
                    "description": v["description"],
                    "default": v.get("default", True),
                }
                for k, v in MCP_SERVER_CATALOG.items()
            },
            "default_local_tools": _ALL_LOCAL_TOOL_NAMES,
            "default_mcp_servers": DEFAULT_MCP_SERVERS,
            "mcp_status": get_mcp_status(),
            "supported_extensions": sorted(ALL_UPLOAD_EXTENSIONS),
        }

    return await asyncio.to_thread(_build)


@app.get("/api/tools/status")
async def tools_status() -> dict[str, Any]:
    return {"mcp_status": get_mcp_status()}


@app.post("/api/tools/select")
async def select_tools(payload: ToolsSelectionRequest) -> dict[str, Any]:
    valid_mcp = [s for s in payload.enabled_mcp_servers if s in MCP_SERVER_CATALOG]
    valid_local = _parse_local_tools_selection(payload.enabled_local_tools)
    status_map = await asyncio.to_thread(start_mcp_servers_background, valid_mcp)
    return {
        "enabled_mcp_servers": valid_mcp,
        "enabled_local_tools": valid_local,
        "mcp_status": status_map,
    }


@app.get("/api/threads")
async def get_threads() -> dict[str, Any]:
    def _load():
        thread_ids = retrieve_all_threads()
        pinned_ids = _get_pinned_thread_ids()
        items = []
        for tid in reversed(thread_ids):
            tid_str = str(tid)
            items.append(
                {
                    "thread_id": tid_str,
                    "title": _resolve_thread_title(tid_str),
                    "pinned": tid_str in pinned_ids,
                }
            )
        return items

    threads = await asyncio.to_thread(_load)
    return {"threads": threads}


@app.post("/api/threads")
async def create_thread() -> dict[str, Any]:
    tid = str(uuid.uuid4())
    return {"thread_id": tid, "title": "Start Chat", "pinned": False}


@app.get("/api/threads/{thread_id}")
async def get_thread_detail(thread_id: str) -> dict[str, Any]:
    def _load():
        pinned_ids = _get_pinned_thread_ids()
        return {
            "thread_id": thread_id,
            "title": _resolve_thread_title(thread_id),
            "pinned": str(thread_id) in pinned_ids,
            "messages": _format_ui_messages(thread_id),
            "documents": get_thread_documents(thread_id),
        }

    return await asyncio.to_thread(_load)


@app.patch("/api/threads/{thread_id}/pin")
async def toggle_thread_pin(thread_id: str, payload: PinThreadRequest) -> dict[str, Any]:
    await asyncio.to_thread(_set_thread_pinned, thread_id, payload.pinned)
    return {"thread_id": thread_id, "pinned": payload.pinned}


@app.patch("/api/threads/{thread_id}/title")
async def rename_thread(thread_id: str, payload: RenameThreadRequest) -> dict[str, str]:
    clean_title = payload.title.strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty.")
    clean_title = clean_title[:80]
    await asyncio.to_thread(_save_thread_title, thread_id, clean_title)
    return {"thread_id": thread_id, "title": clean_title}


@app.delete("/api/threads/{thread_id}")
async def remove_thread(thread_id: str) -> dict[str, bool]:
    await asyncio.to_thread(_delete_thread_all, thread_id)
    return {"deleted": True}


def _stream_langgraph_turn(
    thread_id: str,
    llm_query: str | None,
    selected_servers: list[str],
    extra_context: str,
    emit: Any,
    cancel_event: threading.Event,
    selected_local_tools: list[str] | None = None,
) -> None:
    """Run one LangGraph streaming turn and emit SSE events cleanly."""
    config = {
        "configurable": {
            "thread_id": thread_id,
            "extra_context": extra_context,
        },
        "metadata": {"thread_id": thread_id},
        "run_name": "chat_turn",
    }

    seen_tools: set[str] = set()
    active_tool_names: set[str] = set()
    for msg_chunk, _ in stream_chat_sync(
        llm_query,
        config,
        enabled_mcp_servers=selected_servers,
        cancel_event=cancel_event,
        enabled_local_tools=selected_local_tools,
    ):
        if cancel_event.is_set():
            break

        if isinstance(msg_chunk, AIMessage) and getattr(msg_chunk, "tool_calls", None):
            for tc in msg_chunk.tool_calls:
                t_name = tc.get("name", "")
                tc_id = tc.get("id") or ""
                if not t_name:
                    continue
                if tc_id and tc_id in seen_tools:
                    continue
                if not tc_id and t_name in active_tool_names:
                    continue
                emit_id = tc_id or t_name
                seen_tools.add(emit_id)
                active_tool_names.add(t_name)
                run_lbl, _ = _get_tool_status_labels(t_name)
                emit({"type": "tool_start", "id": emit_id, "name": t_name, "label": run_lbl})

        if msg_chunk.__class__.__name__ == "ToolMessage":
            t_name = getattr(msg_chunk, "name", "tool") or "tool"
            tc_id = getattr(msg_chunk, "tool_call_id", None) or t_name
            active_tool_names.discard(t_name)
            _, fin_lbl = _get_tool_status_labels(t_name)
            emit(
                {
                    "type": "tool_end",
                    "id": tc_id,
                    "name": t_name,
                    "label": fin_lbl,
                }
            )

        if isinstance(msg_chunk, AIMessage) and isinstance(msg_chunk.content, str) and msg_chunk.content:
            emit({"type": "token", "content": msg_chunk.content})

    if cancel_event.is_set():
        return

    if not _get_saved_thread_title(thread_id):
        messages = get_thread_messages(thread_id)
        new_title = _generate_title_from_messages(messages)
        if new_title:
            _save_thread_title(thread_id, new_title)
            emit({"type": "title", "thread_id": thread_id, "title": new_title})

    emit({"type": "done"})


def _build_sse_response(request: Request, worker_fn: Any, cancel_event: threading.Event, event_queue: asyncio.Queue[str | None]) -> StreamingResponse:
    threading.Thread(target=worker_fn, daemon=True).start()

    async def _sse_generator():
        try:
            while True:
                if await request.is_disconnected():
                    cancel_event.set()
                    break
                try:
                    item = await asyncio.wait_for(event_queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if item is None:
                    break
                yield item
        except asyncio.CancelledError:
            cancel_event.set()
            raise
        finally:
            cancel_event.set()

    return StreamingResponse(_sse_generator(), media_type="text/event-stream")


@app.post("/api/chat/stream")
async def chat_stream(
    request: Request,
    thread_id: str = Form(...),
    message: str = Form(""),
    enabled_mcp_servers: str = Form(""),
    enabled_local_tools: str = Form(""),
    files: list[UploadFile] = File(default=[]),
) -> StreamingResponse:
    prompt_text = message.strip()
    try:
        parsed_servers = json.loads(enabled_mcp_servers) if enabled_mcp_servers else DEFAULT_MCP_SERVERS
        if not isinstance(parsed_servers, list):
            parsed_servers = DEFAULT_MCP_SERVERS
    except json.JSONDecodeError:
        parsed_servers = DEFAULT_MCP_SERVERS

    selected_servers = [s for s in parsed_servers if s in MCP_SERVER_CATALOG]

    selected_local_tools: list[str] | None = None
    if enabled_local_tools:
        try:
            parsed_local = json.loads(enabled_local_tools)
            if isinstance(parsed_local, list):
                selected_local_tools = _parse_local_tools_selection(parsed_local)
        except json.JSONDecodeError:
            selected_local_tools = None

    # Read uploaded file bytes up front before entering streaming generator
    raw_uploads: list[tuple[str, bytes]] = []
    for up in files:
        raw_bytes = await up.read()
        if up.filename and raw_bytes:
            raw_uploads.append((up.filename, raw_bytes))

    if not prompt_text and not raw_uploads:
        raise HTTPException(status_code=400, detail="Please provide a message or attach a file.")

    fastapi_loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[str | None] = asyncio.Queue()
    cancel_event = threading.Event()

    def _emit(payload: dict[str, Any]) -> None:
        line = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, line)

    def _worker() -> None:
        import base64

        try:
            attached_names: list[str] = []
            attached_images: list[dict[str, str]] = []
            vision_notes: list[str] = []

            if raw_uploads:
                _emit({"type": "status", "text": "📎 Processing attached file(s)..."})
                img_question = prompt_text or "Describe this image in detail and transcribe any visible text."
                for filename, raw_bytes in raw_uploads:
                    if cancel_event.is_set():
                        return
                    if is_image_file(filename):
                        vision_res = analyze_uploaded_image(thread_id, filename, raw_bytes, img_question)
                        if vision_res["ok"]:
                            b64 = base64.b64encode(vision_res["preview_bytes"]).decode("utf-8")
                            data_url = f"data:image/jpeg;base64,{b64}"
                            _save_thread_image(thread_id, filename, data_url)
                            attached_names.append(filename)
                            attached_images.append({"filename": filename, "data_url": data_url})
                            vision_notes.append(f"[Image: {filename}]\n{vision_res['analysis']}")
                        else:
                            _emit({"type": "warning", "message": f"{filename}: {vision_res['error']}"})
                    else:
                        ingest_res = ingest_uploaded_file(thread_id, filename, raw_bytes)
                        if ingest_res["ok"]:
                            attached_names.append(filename)
                        else:
                            _emit({"type": "warning", "message": f"{filename}: {ingest_res['error']}"})

            effective_prompt = prompt_text
            if attached_names and not effective_prompt:
                if attached_images and len(attached_images) == len(attached_names):
                    effective_prompt = "Describe and explain the attached photo(s)."
                else:
                    effective_prompt = "Please summarize the attached file(s)."

            if not effective_prompt:
                _emit({"type": "error", "message": "No valid text or supported attachments could be processed.", "is_rate_limit": False})
                return

            llm_query = (
                f"[Attached files: {', '.join(attached_names)}]\n{effective_prompt}"
                if attached_names
                else effective_prompt
            )

            _emit(
                {
                    "type": "user_preview",
                    "content": effective_prompt,
                    "attached_files": attached_names,
                    "images": attached_images,
                    "documents": get_thread_documents(thread_id),
                }
            )

            _stream_langgraph_turn(
                thread_id=thread_id,
                llm_query=llm_query,
                selected_servers=selected_servers,
                extra_context="\n\n".join(vision_notes),
                emit=_emit,
                cancel_event=cancel_event,
                selected_local_tools=selected_local_tools,
            )
        except Exception as exc:
            err_text = str(exc)
            is_rate = (
                "rate_limit" in err_text.lower()
                or "429" in err_text
                or "tokens per minute" in err_text.lower()
            )
            _emit({"type": "error", "message": err_text, "is_rate_limit": is_rate})
        finally:
            fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, None)

    return _build_sse_response(request, _worker, cancel_event, event_queue)


@app.post("/api/audio/transcribe")
async def transcribe_audio(audio: UploadFile = File(...)) -> dict[str, Any]:
    raw_bytes = await audio.read()
    result = await asyncio.to_thread(
        transcribe_audio_bytes,
        audio.filename or "recording.webm",
        raw_bytes,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "Transcription failed."))
    return {"ok": True, "text": result["text"]}


@app.post("/api/chat/regenerate")
async def chat_regenerate(request: Request, payload: RegenerateRequest) -> StreamingResponse:
    selected_servers = [s for s in payload.enabled_mcp_servers if s in MCP_SERVER_CATALOG]
    selected_local = _parse_local_tools_selection(payload.enabled_local_tools)
    fastapi_loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[str | None] = asyncio.Queue()
    cancel_event = threading.Event()

    def _emit(data: dict[str, Any]) -> None:
        line = f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, line)

    def _worker() -> None:
        try:
            last_prompt = rollback_last_turn(
                payload.thread_id, selected_servers, selected_local
            )
            if not last_prompt:
                _emit({"type": "error", "message": "No previous prompt found to regenerate.", "is_rate_limit": False})
                return
            _stream_langgraph_turn(
                thread_id=payload.thread_id,
                llm_query=None,
                selected_servers=selected_servers,
                extra_context="",
                emit=_emit,
                cancel_event=cancel_event,
                selected_local_tools=selected_local,
            )
        except Exception as exc:
            err_text = str(exc)
            is_rate = (
                "rate_limit" in err_text.lower()
                or "429" in err_text
                or "tokens per minute" in err_text.lower()
            )
            _emit({"type": "error", "message": err_text, "is_rate_limit": is_rate})
        finally:
            fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, None)

    return _build_sse_response(request, _worker, cancel_event, event_queue)


@app.post("/api/chat/edit")
async def chat_edit_turn(request: Request, payload: EditTurnRequest) -> StreamingResponse:
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="Edited message cannot be empty.")

    selected_servers = [s for s in payload.enabled_mcp_servers if s in MCP_SERVER_CATALOG]
    selected_local = _parse_local_tools_selection(payload.enabled_local_tools)
    fastapi_loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[str | None] = asyncio.Queue()
    cancel_event = threading.Event()

    def _emit(data: dict[str, Any]) -> None:
        line = f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, line)

    def _worker() -> None:
        try:
            updated_prompt = prepare_edit_turn(
                payload.thread_id,
                payload.user_turn_index,
                payload.message,
                selected_servers,
                selected_local,
            )
            if not updated_prompt:
                _emit({"type": "error", "message": "Could not locate that question to edit.", "is_rate_limit": False})
                return
            _stream_langgraph_turn(
                thread_id=payload.thread_id,
                llm_query=None,
                selected_servers=selected_servers,
                extra_context="",
                emit=_emit,
                cancel_event=cancel_event,
                selected_local_tools=selected_local,
            )
        except Exception as exc:
            err_text = str(exc)
            is_rate = (
                "rate_limit" in err_text.lower()
                or "429" in err_text
                or "tokens per minute" in err_text.lower()
            )
            _emit({"type": "error", "message": err_text, "is_rate_limit": is_rate})
        finally:
            fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, None)

    return _build_sse_response(request, _worker, cancel_event, event_queue)


# Serve built React production bundle if present
if os.path.isdir(FRONTEND_DIST_DIR):
    assets_dir = os.path.join(FRONTEND_DIST_DIR, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_react_app(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        index_path = os.path.join(FRONTEND_DIST_DIR, "index.html")
        if os.path.isfile(index_path):
            return FileResponse(index_path)
        raise HTTPException(status_code=404, detail="Frontend build not found")
