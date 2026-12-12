from pydantic import BaseModel


class PinThreadRequest(BaseModel):
    pinned: bool


class RenameThreadRequest(BaseModel):
    title: str
