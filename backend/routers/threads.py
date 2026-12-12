import asyncio
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException

from core.security import get_current_user
from db.threads import (
    assert_thread_access,
    assign_thread_owner,
    delete_thread_all,
    save_thread_title,
    set_thread_pinned,
)
from schemas.threads import PinThreadRequest, RenameThreadRequest
from services.threads import get_user_thread_detail, list_user_threads

router = APIRouter(prefix="/api/threads", tags=["threads"])


@router.get("")
async def get_threads(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    threads = await asyncio.to_thread(list_user_threads, user["id"])
    return {"threads": threads}


@router.post("")
async def create_thread(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    tid = str(uuid.uuid4())
    await asyncio.to_thread(assign_thread_owner, tid, user["id"])
    return {"thread_id": tid, "title": "Start Chat", "pinned": False}


@router.get("/{thread_id}")
async def get_thread_detail(
    thread_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await asyncio.to_thread(get_user_thread_detail, thread_id, user["id"])


@router.patch("/{thread_id}/pin")
async def toggle_thread_pin(
    thread_id: str,
    payload: PinThreadRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    def _do() -> None:
        assert_thread_access(thread_id, user["id"])
        set_thread_pinned(thread_id, payload.pinned)

    await asyncio.to_thread(_do)
    return {"thread_id": thread_id, "pinned": payload.pinned}


@router.patch("/{thread_id}/title")
async def rename_thread(
    thread_id: str,
    payload: RenameThreadRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    clean_title = payload.title.strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty.")
    clean_title = clean_title[:80]

    def _do() -> None:
        assert_thread_access(thread_id, user["id"])
        save_thread_title(thread_id, clean_title)

    await asyncio.to_thread(_do)
    return {"thread_id": thread_id, "title": clean_title}


@router.delete("/{thread_id}")
async def remove_thread(
    thread_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, bool]:
    def _do() -> None:
        assert_thread_access(thread_id, user["id"])
        delete_thread_all(thread_id)

    await asyncio.to_thread(_do)
    return {"deleted": True}
