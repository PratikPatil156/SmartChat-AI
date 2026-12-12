import asyncio
from typing import Any

from fastapi import APIRouter, Depends

from ai.mcp_manager import get_mcp_status
from core.security import get_current_user
from schemas.chat import ToolsSelectionRequest
from services.tools import apply_tools_selection, build_tools_payload

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("")
async def list_tools() -> dict[str, Any]:
    return await asyncio.to_thread(build_tools_payload)


@router.get("/status")
async def tools_status() -> dict[str, Any]:
    return {"mcp_status": get_mcp_status()}


@router.post("/select")
async def select_tools(
    payload: ToolsSelectionRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await asyncio.to_thread(
        apply_tools_selection,
        payload.enabled_mcp_servers,
        payload.enabled_local_tools,
    )
