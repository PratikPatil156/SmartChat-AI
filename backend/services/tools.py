from typing import Any

from ai.graph import get_chatbot
from ai.local_tools import LOCAL_TOOLS
from ai.mcp_manager import (
    DEFAULT_MCP_SERVERS,
    MCP_SERVER_CATALOG,
    get_mcp_status,
    start_mcp_servers_background,
)
from rag_utils import ALL_UPLOAD_EXTENSIONS

ALL_LOCAL_TOOL_NAMES = [t.name for t in LOCAL_TOOLS]


def parse_local_tools_selection(raw_list: list[str] | None) -> list[str]:
    if raw_list is None:
        return list(ALL_LOCAL_TOOL_NAMES)
    return [name for name in raw_list if name in ALL_LOCAL_TOOL_NAMES]


def parse_selected_mcp_servers(servers: list[str]) -> list[str]:
    return [s for s in servers if s in MCP_SERVER_CATALOG]


def get_tool_status_labels(tool_name: str) -> tuple[str, str]:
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


def build_tools_payload() -> dict[str, Any]:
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
        "default_local_tools": ALL_LOCAL_TOOL_NAMES,
        "default_mcp_servers": DEFAULT_MCP_SERVERS,
        "mcp_status": get_mcp_status(),
        "supported_extensions": sorted(ALL_UPLOAD_EXTENSIONS),
    }


def apply_tools_selection(
    enabled_mcp_servers: list[str],
    enabled_local_tools: list[str] | None,
) -> dict[str, Any]:
    valid_mcp = parse_selected_mcp_servers(enabled_mcp_servers)
    valid_local = parse_local_tools_selection(enabled_local_tools)
    status_map = start_mcp_servers_background(valid_mcp)
    return {
        "enabled_mcp_servers": valid_mcp,
        "enabled_local_tools": valid_local,
        "mcp_status": status_map,
    }
