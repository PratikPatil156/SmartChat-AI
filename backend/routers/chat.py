import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse

from ai.graph import prepare_edit_turn, rollback_last_turn
from ai.mcp_manager import DEFAULT_MCP_SERVERS
from core.security import get_current_user
from db.threads import assert_thread_access
from rag_utils import get_thread_documents
from schemas.chat import EditTurnRequest, RegenerateRequest
from services.streaming import create_sse_stream, process_chat_uploads, stream_langgraph_turn
from services.tools import parse_local_tools_selection, parse_selected_mcp_servers

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/stream")
async def chat_stream(
    request: Request,
    thread_id: str = Form(...),
    message: str = Form(""),
    enabled_mcp_servers: str = Form(""),
    enabled_local_tools: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    await asyncio.to_thread(assert_thread_access, thread_id, user["id"])
    prompt_text = message.strip()

    try:
        parsed_servers = json.loads(enabled_mcp_servers) if enabled_mcp_servers else DEFAULT_MCP_SERVERS
        if not isinstance(parsed_servers, list):
            parsed_servers = DEFAULT_MCP_SERVERS
    except json.JSONDecodeError:
        parsed_servers = DEFAULT_MCP_SERVERS
    selected_servers = parse_selected_mcp_servers(parsed_servers)

    selected_local_tools: list[str] | None = None
    if enabled_local_tools:
        try:
            parsed_local = json.loads(enabled_local_tools)
            if isinstance(parsed_local, list):
                selected_local_tools = parse_local_tools_selection(parsed_local)
        except json.JSONDecodeError:
            selected_local_tools = None

    raw_uploads: list[tuple[str, bytes]] = []
    for up in files:
        raw_bytes = await up.read()
        if up.filename and raw_bytes:
            raw_uploads.append((up.filename, raw_bytes))

    if not prompt_text and not raw_uploads:
        raise HTTPException(status_code=400, detail="Please provide a message or attach a file.")

    def _worker(emit, cancel_event) -> None:
        attached_names, attached_images, vision_notes = process_chat_uploads(
            thread_id, raw_uploads, prompt_text, emit, cancel_event
        )
        effective_prompt = prompt_text
        if attached_names and not effective_prompt:
            if attached_images and len(attached_images) == len(attached_names):
                effective_prompt = "Describe and explain the attached photo(s)."
            else:
                effective_prompt = "Please summarize the attached file(s)."

        if not effective_prompt:
            emit({"type": "error", "message": "No valid text or supported attachments could be processed.", "is_rate_limit": False})
            return

        llm_query = (
            f"[Attached files: {', '.join(attached_names)}]\n{effective_prompt}"
            if attached_names
            else effective_prompt
        )
        emit(
            {
                "type": "user_preview",
                "content": effective_prompt,
                "attached_files": attached_names,
                "images": attached_images,
                "documents": get_thread_documents(thread_id),
            }
        )
        stream_langgraph_turn(
            thread_id=thread_id,
            llm_query=llm_query,
            selected_servers=selected_servers,
            extra_context="\n\n".join(vision_notes),
            emit=emit,
            cancel_event=cancel_event,
            selected_local_tools=selected_local_tools,
        )

    return create_sse_stream(request, _worker)


@router.post("/regenerate")
async def chat_regenerate(
    request: Request,
    payload: RegenerateRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    await asyncio.to_thread(assert_thread_access, payload.thread_id, user["id"])
    selected_servers = parse_selected_mcp_servers(payload.enabled_mcp_servers)
    selected_local = parse_local_tools_selection(payload.enabled_local_tools)

    def _worker(emit, cancel_event) -> None:
        last_prompt = rollback_last_turn(
            payload.thread_id, selected_servers, selected_local
        )
        if not last_prompt:
            emit({"type": "error", "message": "No previous prompt found to regenerate.", "is_rate_limit": False})
            return
        stream_langgraph_turn(
            thread_id=payload.thread_id,
            llm_query=None,
            selected_servers=selected_servers,
            extra_context="",
            emit=emit,
            cancel_event=cancel_event,
            selected_local_tools=selected_local,
        )

    return create_sse_stream(request, _worker)


@router.post("/edit")
async def chat_edit_turn(
    request: Request,
    payload: EditTurnRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="Edited message cannot be empty.")

    await asyncio.to_thread(assert_thread_access, payload.thread_id, user["id"])
    selected_servers = parse_selected_mcp_servers(payload.enabled_mcp_servers)
    selected_local = parse_local_tools_selection(payload.enabled_local_tools)

    def _worker(emit, cancel_event) -> None:
        updated_prompt = prepare_edit_turn(
            payload.thread_id,
            payload.user_turn_index,
            payload.message,
            selected_servers,
            selected_local,
        )
        if not updated_prompt:
            emit({"type": "error", "message": "Could not locate that question to edit.", "is_rate_limit": False})
            return
        stream_langgraph_turn(
            thread_id=payload.thread_id,
            llm_query=None,
            selected_servers=selected_servers,
            extra_context="",
            emit=emit,
            cancel_event=cancel_event,
            selected_local_tools=selected_local,
        )

    return create_sse_stream(request, _worker)
