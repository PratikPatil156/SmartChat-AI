from pydantic import BaseModel


class ToolsSelectionRequest(BaseModel):
    enabled_mcp_servers: list[str]
    enabled_local_tools: list[str] | None = None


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
