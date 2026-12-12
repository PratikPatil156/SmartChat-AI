from typing import Any

from groq import Groq
from langchain_groq import ChatGroq

import core.config  # noqa: F401 - ensures .env is loaded before Groq client creation
from rag_utils import prepare_image_data_url, store_document_chunks

GROQ_MODEL_CHAIN = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]
VISION_MODEL = "qwen/qwen3.8-27b"
WHISPER_MODEL_CHAIN = [
    "whisper-large-v3-turbo",
    "whisper-large-v3",
]

FALLBACK_LLMS = [ChatGroq(model=m, max_retries=0) for m in GROQ_MODEL_CHAIN]
_GROQ_CLIENT = Groq(max_retries=1)


def is_rate_limit_error(exc: Exception) -> bool:
    """Return True if an exception represents a Groq rate limit / TPM overflow."""
    err_s = str(exc).lower()
    return "429" in err_s or "rate_limit" in err_s or "tokens per minute" in err_s


def transcribe_audio_bytes(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Transcribe Hindi/English/Hinglish speech audio using Groq Whisper with fallback."""
    if not raw_bytes or len(raw_bytes) < 500:
        return {"ok": False, "error": "Recording is too short. Please speak a little longer."}
    if len(raw_bytes) > 25 * 1024 * 1024:
        return {"ok": False, "error": "Audio file exceeds the 25MB limit."}

    safe_name = filename or "recording.webm"
    last_exc: Exception | None = None
    for idx, model_name in enumerate(WHISPER_MODEL_CHAIN):
        try:
            transcript = _GROQ_CLIENT.audio.transcriptions.create(
                file=(safe_name, raw_bytes),
                model=model_name,
                response_format="text",
                prompt="Hindi, English, and Hinglish conversational and technical speech.",
            )
            text = (
                transcript
                if isinstance(transcript, str)
                else getattr(transcript, "text", str(transcript))
            ).strip()
            if not text:
                return {"ok": False, "error": "No speech detected in the recording."}
            return {"ok": True, "text": text}
        except Exception as exc:
            if is_rate_limit_error(exc) and idx < len(WHISPER_MODEL_CHAIN) - 1:
                last_exc = exc
                continue
            return {"ok": False, "error": f"Speech transcription failed: {exc}"}
    return {"ok": False, "error": f"Speech transcription failed: {last_exc}"}


def analyze_uploaded_image(
    thread_id: str,
    filename: str,
    raw_bytes: bytes,
    user_question: str,
) -> dict[str, Any]:
    """Analyze an uploaded image with Groq Vision and index its description for RAG queries."""
    try:
        data_url, jpeg_bytes = prepare_image_data_url(raw_bytes)
        prompt = (
            "Describe this image objectively and completely in clear detail:\n"
            "1. Identify what the image is (e.g., UI screenshot, app settings menu, resume, slide, photo, chart).\n"
            "2. Transcribe ALL visible headings, labels, menu items, buttons, and text verbatim.\n"
            "3. Briefly describe the visual layout and colors.\n"
            f"User question for context: '{user_question}'"
        )
        resp = _GROQ_CLIENT.chat.completions.create(
            model=VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=1000,
        )
        analysis = (resp.choices[0].message.content or "").strip()
        if not analysis:
            return {"ok": False, "filename": filename, "error": "Vision model returned an empty description."}

        store_document_chunks(thread_id, f"[Image] {filename}", len(jpeg_bytes), analysis)
        return {
            "ok": True,
            "filename": filename,
            "analysis": analysis,
            "preview_bytes": jpeg_bytes,
        }
    except Exception as exc:
        return {"ok": False, "filename": filename, "error": str(exc)}
