import asyncio
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ai.media import transcribe_audio_bytes
from core.security import get_current_user

router = APIRouter(prefix="/api/audio", tags=["audio"])


@router.post("/transcribe")
async def transcribe_audio(
    audio: UploadFile = File(...),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    raw_bytes = await audio.read()
    result = await asyncio.to_thread(
        transcribe_audio_bytes,
        audio.filename or "recording.webm",
        raw_bytes,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "Transcription failed."))
    return {"ok": True, "text": result["text"]}
