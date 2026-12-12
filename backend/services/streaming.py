import asyncio
import base64
import json
import threading
from typing import Any, Callable

from fastapi import Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage

from ai.graph import get_thread_messages, stream_chat_sync
from ai.media import analyze_uploaded_image, is_rate_limit_error
from db.threads import get_saved_thread_title, save_thread_image, save_thread_title
from rag_utils import ingest_uploaded_file, is_image_file
from services.threads import generate_title_from_messages
from services.tools import get_tool_status_labels


def stream_langgraph_turn(
    thread_id: str,
    llm_query: str | None,
    selected_servers: list[str],
    extra_context: str,
    emit: Callable[[dict[str, Any]], None],
    cancel_event: threading.Event,
    selected_local_tools: list[str] | None = None,
) -> None:
    """Run one LangGraph streaming turn and emit SSE events."""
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
                run_lbl, _ = get_tool_status_labels(t_name)
                emit({"type": "tool_start", "id": emit_id, "name": t_name, "label": run_lbl})

        if msg_chunk.__class__.__name__ == "ToolMessage":
            t_name = getattr(msg_chunk, "name", "tool") or "tool"
            tc_id = getattr(msg_chunk, "tool_call_id", None) or t_name
            active_tool_names.discard(t_name)
            _, fin_lbl = get_tool_status_labels(t_name)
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

    if not get_saved_thread_title(thread_id):
        messages = get_thread_messages(thread_id)
        new_title = generate_title_from_messages(messages)
        if new_title:
            save_thread_title(thread_id, new_title)
            emit({"type": "title", "thread_id": thread_id, "title": new_title})

    emit({"type": "done"})


def process_chat_uploads(
    thread_id: str,
    raw_uploads: list[tuple[str, bytes]],
    prompt_text: str,
    emit: Callable[[dict[str, Any]], None],
    cancel_event: threading.Event,
) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """Process uploaded image and document attachments for a chat turn."""
    attached_names: list[str] = []
    attached_images: list[dict[str, str]] = []
    vision_notes: list[str] = []

    if not raw_uploads:
        return attached_names, attached_images, vision_notes

    emit({"type": "status", "text": "📎 Processing attached file(s)..."})
    img_question = prompt_text or "Describe this image in detail and transcribe any visible text."
    for filename, raw_bytes in raw_uploads:
        if cancel_event.is_set():
            break
        if is_image_file(filename):
            vision_res = analyze_uploaded_image(thread_id, filename, raw_bytes, img_question)
            if vision_res["ok"]:
                b64 = base64.b64encode(vision_res["preview_bytes"]).decode("utf-8")
                data_url = f"data:image/jpeg;base64,{b64}"
                save_thread_image(thread_id, filename, data_url)
                attached_names.append(filename)
                attached_images.append({"filename": filename, "data_url": data_url})
                vision_notes.append(f"[Image: {filename}]\n{vision_res['analysis']}")
            else:
                emit({"type": "warning", "message": f"{filename}: {vision_res['error']}"})
        else:
            ingest_res = ingest_uploaded_file(thread_id, filename, raw_bytes)
            if ingest_res["ok"]:
                attached_names.append(filename)
            else:
                emit({"type": "warning", "message": f"{filename}: {ingest_res['error']}"})

    return attached_names, attached_images, vision_notes


def create_sse_stream(
    request: Request,
    worker_task: Callable[[Callable[[dict[str, Any]], None], threading.Event], None],
) -> StreamingResponse:
    """Wrap a blocking worker callback in a cancellable SSE StreamingResponse."""
    fastapi_loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[str | None] = asyncio.Queue()
    cancel_event = threading.Event()

    def _emit(payload: dict[str, Any]) -> None:
        line = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, line)

    def _runner() -> None:
        try:
            worker_task(_emit, cancel_event)
        except Exception as exc:
            _emit({"type": "error", "message": str(exc), "is_rate_limit": is_rate_limit_error(exc)})
        finally:
            fastapi_loop.call_soon_threadsafe(event_queue.put_nowait, None)

    threading.Thread(target=_runner, daemon=True).start()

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
