import asyncio
import atexit
from datetime import datetime
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Annotated, Any, TypedDict

import aiosqlite
from ddgs import DDGS
from dotenv import load_dotenv
from groq import Groq
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import START, StateGraph
from langgraph.graph.message import RemoveMessage, add_messages
from langgraph.prebuilt import ToolNode, tools_condition
import requests

from rag_utils import (
    get_thread_documents,
    init_rag_db,
    prepare_image_data_url,
    search_thread_documents,
    store_document_chunks,
)

load_dotenv()
init_rag_db()

# -------------------
# Paths & Constants
# -------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chatbot.db")

# -------------------
# Dedicated Background Async Event Loop
# -------------------
_ASYNC_LOOP = asyncio.new_event_loop()


def _loop_worker(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()


_LOOP_THREAD = threading.Thread(target=_loop_worker, args=(_ASYNC_LOOP,), daemon=True)
_LOOP_THREAD.start()


def run_async(coro: Any) -> Any:
    """Execute an async coroutine safely from synchronous Streamlit code."""
    future = asyncio.run_coroutine_threadsafe(coro, _ASYNC_LOOP)
    return future.result()


# -------------------
# 1. LLM (with automatic Groq TPM fallback chain)
# -------------------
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
_FALLBACK_LLMS = [ChatGroq(model=m, max_retries=0) for m in GROQ_MODEL_CHAIN]
_VISION_CLIENT = Groq(max_retries=1)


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
            transcript = _VISION_CLIENT.audio.transcriptions.create(
                file=(safe_name, raw_bytes),
                model=model_name,
                response_format="text",
                prompt="Hindi, English, and Hinglish conversational and technical speech.",
            )
            text = (transcript if isinstance(transcript, str) else getattr(transcript, "text", str(transcript))).strip()
            if not text:
                return {"ok": False, "error": "No speech detected in the recording."}
            return {"ok": True, "text": text}
        except Exception as exc:
            err_s = str(exc).lower()
            is_rate = "429" in err_s or "rate_limit" in err_s or "tokens per minute" in err_s
            if is_rate and idx < len(WHISPER_MODEL_CHAIN) - 1:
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
    """Analyze an uploaded image with Groq Vision and index its description for follow-up RAG queries."""
    try:
        data_url, jpeg_bytes = prepare_image_data_url(raw_bytes)
        prompt = (
            f"Analyze this image carefully to help answer the user's request: '{user_question}'. "
            "Describe the main subjects, objects, colors, layout, actions, and transcribe any readable text verbatim."
        )
        resp = _VISION_CLIENT.chat.completions.create(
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
            max_tokens=700,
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

# -------------------
# 2. Local Tools
# -------------------
_ddg_runner = DuckDuckGoSearchRun(region="us-en")
_NEWS_KEYWORDS = ("news", "headline", "headlines", "latest", "today", "breaking", "current affairs", "recent")


def _format_ddg_news(items: list[dict[str, Any]]) -> str:
    sorted_items = sorted(items, key=lambda x: str(x.get("date") or ""), reverse=True)
    lines = []
    for item in sorted_items:
        date_str = str(item.get("date") or "")[:10]
        title = str(item.get("title") or "").strip()
        source = str(item.get("source") or "").strip()
        body = str(item.get("body") or "").strip()
        url = str(item.get("url") or "").strip()
        header = f"[{date_str}] {title}" if date_str else title
        if source:
            header += f" ({source})"
        lines.append(f"{header}\n{body}\nURL: {url}".strip())
    return "\n\n".join(lines)


def _format_ddg_text(items: list[dict[str, Any]]) -> str:
    lines = []
    for item in items:
        title = str(item.get("title") or "").strip()
        body = str(item.get("body") or "").strip()
        href = str(item.get("href") or item.get("url") or "").strip()
        lines.append(f"{title}\n{body}\nURL: {href}".strip())
    return "\n\n".join(lines)


@tool
def duckduckgo_search(query: str) -> str:
    """Search the web or recent news for current information, headlines, releases, or facts."""
    q_lower = query.lower()
    is_news_query = any(kw in q_lower for kw in _NEWS_KEYWORDS)
    try:
        ddgs = DDGS()
        if is_news_query:
            news_items = list(ddgs.news(query, region="wt-wt", timelimit="w", max_results=6) or [])
            if news_items:
                return _format_ddg_news(news_items)

        text_items = list(ddgs.text(query, region="wt-wt", max_results=6) or [])
        if text_items:
            return _format_ddg_text(text_items)

        fallback = _ddg_runner.run(query)
        return fallback or "No search results found. Try rephrasing with more specific keywords."
    except Exception as exc:
        try:
            fallback = _ddg_runner.run(query)
            if fallback:
                return fallback
        except Exception:
            pass
        return f"Search failed ({exc}). Please try a simpler query."


@tool
def calculator(first_num: float, second_num: float, operation: str) -> dict:
    """
    Perform a basic arithmetic operation on two numbers.
    Supported operations: add, sub, mul, div
    """
    try:
        if operation == "add":
            result = first_num + second_num
        elif operation == "sub":
            result = first_num - second_num
        elif operation == "mul":
            result = first_num * second_num
        elif operation == "div":
            if second_num == 0:
                return {"error": "Division by zero is not allowed"}
            result = first_num / second_num
        else:
            return {"error": f"Unsupported operation '{operation}'"}

        return {
            "first_num": first_num,
            "second_num": second_num,
            "operation": operation,
            "result": result,
        }
    except Exception as e:
        return {"error": str(e)}


@tool
def get_stock_price(symbol: str) -> dict:
    """
    Fetch latest stock price for a given symbol (e.g. 'AAPL', 'TSLA')
    using Alpha Vantage with API key in the URL.
    """
    try:
        url = f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey=C9PE94QUEW9VWGFM"
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        return {"error": str(exc)}


@tool
def search_uploaded_documents(query: str, config: RunnableConfig) -> str:
    """
    Search the documents/files uploaded by the user in the current conversation (RAG).
    Use this whenever the user asks about, summarizes, or references an uploaded PDF, text, CSV, or code file.
    """
    thread_id = str(config.get("configurable", {}).get("thread_id", ""))
    return search_thread_documents(thread_id, query)


LOCAL_TOOLS = [duckduckgo_search, get_stock_price, calculator, search_uploaded_documents]

# -------------------
# 3. Ready-Made MCP Server Catalog (excluding GitHub)
# -------------------
_NPX_BIN = shutil.which("npx") or "npx"

MCP_SERVER_CATALOG: dict[str, dict[str, Any]] = {
    "time": {
        "label": "⏰ Time & Timezone",
        "description": "Live time & timezone conversion",
        "default": True,
        "timeout": 45,
        "connection": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcp_server_time", "--local-timezone", "Asia/Kolkata"],
        },
    },
    "canva": {
        "label": "🎨 Canva",
        "description": "Create presentations, social posts, resumes, posters & flyers (Free OAuth)",
        "default": False,
        "timeout": 300,
        "capture_auth_url": True,
        "auth_url_pattern": r"https://mcp\.canva\.com/authorize[^\s]+",
        "allowed_tools": [
            "create-design",
            "get-create-design-async-job",
            "search-designs",
            "export-design",
        ],
        "compact_schemas": True,
        "connection": {
            "transport": "stdio",
            "command": _NPX_BIN,
            "args": ["-y", "mcp-remote", "https://mcp.canva.com/mcp"],
        },
    },
}

DEFAULT_MCP_SERVERS = [
    name for name, cfg in MCP_SERVER_CATALOG.items() if cfg.get("default", True)
]

# Persistent MCP sessions (kept open in dedicated tasks on _ASYNC_LOOP)
_MCP_TOOL_CACHE: dict[str, list[Any]] = {}
_MCP_STATUS: dict[str, dict[str, Any]] = {}
_MCP_SESSION_CONTROLS: dict[str, tuple[asyncio.Task[Any], asyncio.Event]] = {}
_GRAPH_CACHE: dict[tuple[Any, ...], Any] = {}
_BUILD_LOCK = threading.Lock()


def _kill_stale_mcp_remote(target_url: str) -> None:
    """Terminate lingering Windows node/npx mcp-remote child processes holding OAuth callback ports."""
    if os.name != "nt" or not target_url:
        return
    try:
        ps_cmd = (
            "Get-CimInstance Win32_Process -Filter \"Name = 'node.exe'\" | "
            f"Where-Object {{ $_.CommandLine -like '*mcp-remote*' -and $_.CommandLine -like '*{target_url}*' }} | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except Exception:
        pass


def _compact_schema_dict(obj: Any, max_desc: int = 55) -> Any:
    """Recursively trim verbose JSON-schema metadata so MCP tools fit free-tier TPM limits."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if k in ("examples", "$schema", "additionalProperties"):
                continue
            if k == "description" and isinstance(v, str) and len(v) > max_desc:
                cleaned[k] = v[:max_desc].rstrip() + "..."
            else:
                cleaned[k] = _compact_schema_dict(v, max_desc)
        return cleaned
    if isinstance(obj, list):
        return [_compact_schema_dict(item, max_desc) for item in obj]
    return obj


_CANVA_JOB_READY_AT: dict[str, float] = {}


def _extract_mcp_json(tool_content: Any) -> dict[str, Any] | None:
    """Parse JSON payload from MCP list-of-blocks content when present."""
    if isinstance(tool_content, list):
        for block in tool_content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                try:
                    parsed = json.loads(block["text"])
                    if isinstance(parsed, dict):
                        return parsed
                except Exception:
                    pass
    elif isinstance(tool_content, str):
        try:
            parsed = json.loads(tool_content)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


def _wrap_canva_async_tools(loaded: list[Any]) -> None:
    """Auto-wait and poll Canva async design generation jobs inside a single tool call."""
    for tool_obj in loaded:
        orig_coro = getattr(tool_obj, "coroutine", None)
        if not callable(orig_coro):
            continue

        if tool_obj.name == "create-design":
            async def _wrapped_create(_orig=orig_coro, **kwargs: Any) -> Any:
                res = await _orig(**kwargs)
                content = res[0] if isinstance(res, tuple) and res else res
                data = _extract_mcp_json(content)
                if data and data.get("job_id"):
                    wait_sec = int((data.get("polling_policy") or {}).get("wait_seconds", 15))
                    _CANVA_JOB_READY_AT[str(data["job_id"])] = time.time() + min(max(wait_sec, 1), 25)
                return res

            tool_obj.coroutine = _wrapped_create

        elif tool_obj.name == "get-create-design-async-job":
            async def _wrapped_poll(_orig=orig_coro, **kwargs: Any) -> Any:
                call_kwargs = dict(kwargs)
                job_id = str(call_kwargs.get("job_id") or "")
                ready_at = _CANVA_JOB_READY_AT.pop(job_id, None)
                if ready_at:
                    wait_now = ready_at - time.time()
                    if wait_now > 0:
                        await asyncio.sleep(min(wait_now, 25))

                res = await _orig(**call_kwargs)
                for _ in range(4):
                    content = res[0] if isinstance(res, tuple) and res else res
                    data = _extract_mcp_json(content)
                    if not data:
                        break
                    status = str(data.get("status") or "").lower()
                    if status not in ("pending", "in_progress", "polled_too_early"):
                        break
                    if data.get("continuation_token"):
                        call_kwargs["continuation_token"] = data["continuation_token"]
                    wait_sec = int((data.get("polling_policy") or {}).get("wait_seconds", 8))
                    await asyncio.sleep(min(max(wait_sec, 2), 20))
                    res = await _orig(**call_kwargs)
                return res

            tool_obj.coroutine = _wrapped_poll


def _finalize_loaded_tools(loaded: list[Any], cfg: dict[str, Any]) -> list[Any]:
    """Filter allowed MCP tools, compact schemas, and wrap Canva async polling."""
    allowed = cfg.get("allowed_tools")
    if allowed:
        allowed_set = set(allowed)
        loaded = [t for t in loaded if t.name in allowed_set]

    if cfg.get("compact_schemas"):
        for tool_obj in loaded:
            desc = getattr(tool_obj, "description", None)
            if isinstance(desc, str) and len(desc) > 140:
                tool_obj.description = desc[:140].rstrip() + "..."
            schema = getattr(tool_obj, "args_schema", None)
            if isinstance(schema, dict):
                compacted = _compact_schema_dict(schema)
                if tool_obj.name == "search-designs":
                    props = compacted.get("properties")
                    if isinstance(props, dict):
                        props.pop("design_types", None)
                        props.pop("continuation", None)
                tool_obj.args_schema = compacted
        _wrap_canva_async_tools(loaded)
    return loaded


async def _run_persistent_mcp_session(
    server_name: str,
    ready_future: asyncio.Future[list[Any]],
    stop_event: asyncio.Event,
) -> None:
    """Keep a persistent MCP ClientSession open inside a single asyncio Task."""
    cfg = MCP_SERVER_CATALOG[server_name]
    errlog_path: str | None = None
    errlog_file: Any = None
    watch_task: asyncio.Task[Any] | None = None

    try:
        if cfg.get("capture_auth_url"):
            conn = cfg["connection"]
            args = list(conn.get("args", []))
            if args:
                await asyncio.to_thread(_kill_stale_mcp_remote, args[-1])

            fd, errlog_path = tempfile.mkstemp(prefix=f"mcp_{server_name}_", suffix=".log")
            os.close(fd)
            errlog_file = open(errlog_path, "w", encoding="utf-8", errors="ignore")
            pattern = re.compile(cfg.get("auth_url_pattern", r"https://[^\s]+authorize[^\s]+"))

            async def _watch_auth_url() -> None:
                while not ready_future.done() and not stop_event.is_set():
                    try:
                        with open(errlog_path, "r", encoding="utf-8", errors="ignore") as f:
                            text = f.read()
                        match = pattern.search(text)
                        if match:
                            url = match.group(0).strip()
                            cur = _MCP_STATUS.get(server_name, {})
                            if cur.get("auth_url") != url:
                                _MCP_STATUS[server_name] = {
                                    **cur,
                                    "ok": False,
                                    "connecting": True,
                                    "auth_url": url,
                                    "error": None,
                                }
                    except Exception:
                        pass
                    await asyncio.sleep(0.25)

            watch_task = asyncio.create_task(_watch_auth_url())
            server_params = StdioServerParameters(command=conn["command"], args=args)
            async with stdio_client(server_params, errlog=errlog_file) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    loaded = await load_mcp_tools(session, server_name=server_name)
                    loaded = _finalize_loaded_tools(loaded, cfg)
                    if not ready_future.done():
                        ready_future.set_result(loaded)
                    await stop_event.wait()
        else:
            async with create_session(cfg["connection"]) as session:
                await session.initialize()
                loaded = await load_mcp_tools(session, server_name=server_name)
                loaded = _finalize_loaded_tools(loaded, cfg)
                if not ready_future.done():
                    ready_future.set_result(loaded)
                await stop_event.wait()
    except Exception as exc:
        if not ready_future.done():
            ready_future.set_exception(exc)
    finally:
        if watch_task and not watch_task.done():
            watch_task.cancel()
        if errlog_file is not None:
            try:
                errlog_file.close()
            except Exception:
                pass
        if errlog_path and os.path.exists(errlog_path):
            try:
                os.remove(errlog_path)
            except Exception:
                pass


async def _load_single_mcp_server(server_name: str) -> list[Any]:
    """Start a persistent MCP session and load its tools with fault isolation."""
    if server_name in _MCP_TOOL_CACHE and _MCP_STATUS.get(server_name, {}).get("ok"):
        return _MCP_TOOL_CACHE[server_name]

    _MCP_STATUS[server_name] = {
        "ok": False,
        "connecting": True,
        "count": 0,
        "tools": [],
        "auth_url": None,
        "error": None,
    }

    loop = asyncio.get_running_loop()
    ready_future: asyncio.Future[list[Any]] = loop.create_future()
    stop_event = asyncio.Event()
    task = asyncio.create_task(
        _run_persistent_mcp_session(server_name, ready_future, stop_event)
    )
    _MCP_SESSION_CONTROLS[server_name] = (task, stop_event)

    cfg = MCP_SERVER_CATALOG.get(server_name, {})
    timeout_sec = int(cfg.get("timeout", 45))
    try:
        loaded = await asyncio.wait_for(ready_future, timeout=timeout_sec)
        _MCP_TOOL_CACHE[server_name] = loaded
        _MCP_STATUS[server_name] = {
            "ok": True,
            "connecting": False,
            "count": len(loaded),
            "tools": [t.name for t in loaded],
            "auth_url": None,
            "error": None,
        }
        return loaded
    except Exception as exc:
        stop_event.set()
        _MCP_SESSION_CONTROLS.pop(server_name, None)
        if cfg.get("capture_auth_url"):
            args = list(cfg.get("connection", {}).get("args", []))
            if args:
                await asyncio.to_thread(_kill_stale_mcp_remote, args[-1])
        err_msg = str(exc).strip()
        if not err_msg and isinstance(exc, asyncio.TimeoutError):
            err_msg = f"Timed out after {timeout_sec}s waiting for authorization."
        _MCP_STATUS[server_name] = {
            "ok": False,
            "connecting": False,
            "count": 0,
            "tools": [],
            "auth_url": None,
            "error": err_msg or "Connection failed.",
        }
        return []


def start_mcp_servers_background(server_names: list[str]) -> dict[str, dict[str, Any]]:
    """Trigger background connection for uncached MCP servers without blocking HTTP callers."""
    # Disconnect any active/connecting servers that were explicitly turned off
    wanted = set(server_names)
    for active_name in list(_MCP_SESSION_CONTROLS.keys()):
        if active_name not in wanted:
            task, stop_event = _MCP_SESSION_CONTROLS.pop(active_name)
            stop_event.set()
            _MCP_TOOL_CACHE.pop(active_name, None)
            _MCP_STATUS[active_name] = {
                "ok": False,
                "connecting": False,
                "count": 0,
                "tools": [],
                "auth_url": None,
                "error": None,
            }
            cfg = MCP_SERVER_CATALOG.get(active_name, {})
            if cfg.get("capture_auth_url"):
                args = list(cfg.get("connection", {}).get("args", []))
                if args:
                    _kill_stale_mcp_remote(args[-1])
            try:
                _ASYNC_LOOP.call_soon_threadsafe(task.cancel)
            except Exception:
                pass

    for name in server_names:
        if name not in MCP_SERVER_CATALOG:
            continue
        cur = _MCP_STATUS.get(name, {})
        if name in _MCP_TOOL_CACHE and cur.get("ok"):
            continue
        if cur.get("connecting"):
            continue
        _MCP_STATUS[name] = {
            "ok": False,
            "connecting": True,
            "count": 0,
            "tools": [],
            "auth_url": None,
            "error": None,
        }
        asyncio.run_coroutine_threadsafe(_load_single_mcp_server(name), _ASYNC_LOOP)

    return get_mcp_status()


async def _load_mcp_tools(server_names: list[str]) -> list[Any]:
    """Load tools for all requested MCP servers concurrently, reusing persistent sessions."""
    missing = [name for name in server_names if name in MCP_SERVER_CATALOG and name not in _MCP_TOOL_CACHE]
    if missing:
        await asyncio.gather(*[_load_single_mcp_server(name) for name in missing])

    combined: list[Any] = []
    for name in server_names:
        combined.extend(_MCP_TOOL_CACHE.get(name, []))
    return combined


# -------------------
# 4. Async SQLite Checkpointer
# -------------------
async def _init_checkpointer() -> tuple[aiosqlite.Connection, AsyncSqliteSaver]:
    conn = await aiosqlite.connect(DB_PATH)
    saver = AsyncSqliteSaver(conn=conn)
    await saver.setup()
    return conn, saver


_ASYNC_DB_CONN, checkpointer = run_async(_init_checkpointer())


async def _close_all_resources() -> None:
    for _, stop_event in list(_MCP_SESSION_CONTROLS.values()):
        stop_event.set()
    for task, _ in list(_MCP_SESSION_CONTROLS.values()):
        try:
            await asyncio.wait_for(task, timeout=3)
        except Exception:
            pass
    _MCP_SESSION_CONTROLS.clear()
    await _ASYNC_DB_CONN.close()


def _shutdown_backend() -> None:
    try:
        if _ASYNC_LOOP.is_running():
            run_async(_close_all_resources())
            _ASYNC_LOOP.call_soon_threadsafe(_ASYNC_LOOP.stop)
    except Exception:
        pass


atexit.register(_shutdown_backend)

# -------------------
# 5. State & Graph Builder
# -------------------
class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


SYSTEM_PROMPT_TEXT = (
    "You are SmartChat AI, a helpful, intelligent, and natural conversational assistant.\n"
    "You have access to local tools (Web Search, Stock Price, Calculator, and Document RAG Search over user-uploaded files) "
    "and connected MCP servers (such as Time & Timezone and Canva when enabled).\n"
    "Guidelines:\n"
    "- Respond directly, clearly, and concisely to the user's specific query.\n"
    "- Do NOT write rigid, repetitive 10-point textbook essays or massive encyclopedic outlines unless the user explicitly asks for in-depth notes or an extensive breakdown.\n"
    "- For conceptual questions (e.g., 'what is Java', 'what is a function'), explain the concept in 2-3 focused, readable paragraphs or brief bullet points with a simple code example when helpful.\n"
    "- When files are uploaded in this conversation, always use search_uploaded_documents to retrieve relevant passages before answering questions about them.\n"
    "- Tool efficiency: Run at most 1-2 tool calls per turn whenever possible. After running duckduckgo_search or search_uploaded_documents once, answer directly from the retrieved results without chaining redundant calls.\n"
    "- Never narrate internal tool-calling steps or raw tool output in your response; present only the clean final result.\n"
    "- Keep your tone conversational, natural, and friendly."
)


_LOCAL_TOOL_NAMES = [t.name for t in LOCAL_TOOLS]


def get_chatbot(
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> Any:
    """Return a compiled LangGraph chatbot with selected local tools + active MCP tools."""
    selected_mcp = list(DEFAULT_MCP_SERVERS if enabled_mcp_servers is None else enabled_mcp_servers)
    selected_local = list(_LOCAL_TOOL_NAMES if enabled_local_tools is None else enabled_local_tools)
    cache_key = (tuple(sorted(selected_mcp)), tuple(sorted(selected_local)))

    with _BUILD_LOCK:
        if cache_key in _GRAPH_CACHE:
            return _GRAPH_CACHE[cache_key]

        mcp_tools = run_async(_load_mcp_tools(selected_mcp)) if selected_mcp else []
        local_tools = [t for t in LOCAL_TOOLS if t.name in selected_local]
        all_tools = local_tools + mcp_tools
        has_canva_tools = any(t.name == "create-design" for t in all_tools)
        bound_llms = [m.bind_tools(all_tools) for m in _FALLBACK_LLMS] if all_tools else _FALLBACK_LLMS

        def _prepare_llm_messages(
            state_messages: list[BaseMessage],
            thread_id: str,
            extra_context: str = "",
        ) -> tuple[list[BaseMessage], int]:
            """Keep recent context bounded and attach active document/image context note."""
            recent = list(state_messages[-8:])
            # Ensure we start on a HumanMessage so tool_call/ToolMessage pairs are never split
            for idx, msg in enumerate(recent):
                if isinstance(msg, HumanMessage):
                    recent = recent[idx:]
                    break

            tool_calls_in_turn = 0
            for msg in reversed(recent):
                if isinstance(msg, HumanMessage):
                    break
                if isinstance(msg, ToolMessage):
                    tool_calls_in_turn += 1

            today_str = datetime.now().strftime("%A, %B %d, %Y")
            sys_text = f"{SYSTEM_PROMPT_TEXT}\nCurrent local date: {today_str}."
            if has_canva_tools:
                sys_text += (
                    "\nCanva tools are enabled: when the user asks to create or design a presentation, "
                    "Instagram/social media post, resume, poster, or flyer, call create-design and then "
                    "get-create-design-async-job to generate the actual Canva design and share its Canva link(s). "
                    "To find or export existing designs, call search-designs (with 'query' or empty args) "
                    "and export-design with the 11-char design_id and format={'type': 'png' or 'pdf'}. "
                    "When export-design returns an image URL (PNG/JPG), include it as `![Canva Design](url)` and a short download link."
                )
            if thread_id:
                docs = get_thread_documents(thread_id)
                if docs:
                    doc_summary = ", ".join(
                        f"{d['filename']} ({d['chunk_count']} chunks)" for d in docs
                    )
                    sys_text += (
                        f"\n[Uploaded files/images in this thread: {doc_summary}. "
                        "Use search_uploaded_documents to search or recall details from them.]"
                    )
            if extra_context and tool_calls_in_turn == 0:
                sys_text += f"\n[Fresh visual analysis of newly attached image(s):\n{extra_context}]"

            compact: list[BaseMessage] = [SystemMessage(content=sys_text)]
            for msg in recent:
                if isinstance(msg, ToolMessage):
                    text = msg.content if isinstance(msg.content, str) else str(msg.content)
                    if len(text) > 2200:
                        compact.append(
                            ToolMessage(
                                content=text[:2200] + "\n...[truncated]",
                                tool_call_id=msg.tool_call_id,
                                name=msg.name,
                            )
                        )
                    else:
                        compact.append(msg)
                else:
                    compact.append(msg)

            return compact, tool_calls_in_turn

        async def chat_node(state: ChatState, config: RunnableConfig) -> dict[str, list[BaseMessage]]:
            configurable = config.get("configurable", {})
            thread_id = str(configurable.get("thread_id", ""))
            extra_context = str(configurable.get("extra_context", ""))
            messages, tool_calls_in_turn = _prepare_llm_messages(
                list(state["messages"]), thread_id, extra_context
            )
            # After 3 tool executions in one turn, summarize without further tool calls to prevent loops/TPM overflow
            candidates = list(_FALLBACK_LLMS if tool_calls_in_turn >= 3 else bound_llms)
            if tool_calls_in_turn >= 1 and tool_calls_in_turn < 3:
                # Fallback to unbound summary models if tool results + schemas exceed 413 TPM
                candidates.extend(_FALLBACK_LLMS)
            last_exc: Exception | None = None
            for idx, candidate in enumerate(candidates):
                try:
                    response = await candidate.ainvoke(messages)
                    has_text = isinstance(response.content, str) and bool(response.content.strip())
                    has_tools = bool(getattr(response, "tool_calls", None))
                    if not has_text and not has_tools and idx < len(candidates) - 1:
                        continue
                    return {"messages": [response]}
                except Exception as exc:
                    err_s = str(exc).lower()
                    is_retryable = (
                        "429" in err_s
                        or "rate_limit" in err_s
                        or "tokens per minute" in err_s
                        or "413" in err_s
                        or "tool call validation failed" in err_s
                        or "tool_use_failed" in err_s
                    )
                    if is_retryable and idx < len(candidates) - 1:
                        last_exc = exc
                        continue
                    raise
            raise last_exc  # pragma: no cover

        tool_node = ToolNode(
            all_tools,
            handle_tool_errors=lambda exc: f"Tool execution error: {exc}",
        )

        graph = StateGraph(ChatState)
        graph.add_node("chat_node", chat_node)
        graph.add_node("tools", tool_node)
        graph.add_edge(START, "chat_node")
        graph.add_conditional_edges("chat_node", tools_condition)
        graph.add_edge("tools", "chat_node")

        compiled = graph.compile(checkpointer=checkpointer)
        all_mcp_ready = all(
            _MCP_STATUS.get(name, {}).get("ok", False) for name in selected_mcp
        )
        if all_mcp_ready:
            _GRAPH_CACHE[cache_key] = compiled
        return compiled


def get_mcp_status() -> dict[str, dict[str, Any]]:
    """Return connection status and loaded tool counts for all cataloged MCP servers."""
    return dict(_MCP_STATUS)


def invoke_with_fallback(prompt: str) -> str:
    """Invoke plain text LLM with automatic Groq TPM fallback for auxiliary tasks (e.g. titles)."""
    last_exc: Exception | None = None
    for idx, candidate in enumerate(_FALLBACK_LLMS):
        try:
            response = candidate.invoke(prompt)
            return response.content if isinstance(response.content, str) else str(response.content)
        except Exception as exc:
            err_s = str(exc).lower()
            is_rate = "429" in err_s or "rate_limit" in err_s or "tokens per minute" in err_s
            if is_rate and idx < len(_FALLBACK_LLMS) - 1:
                last_exc = exc
                continue
            raise
    raise last_exc  # pragma: no cover


# Default compiled instance on import
chatbot = get_chatbot(DEFAULT_MCP_SERVERS)


# -------------------
# 6. Sync Bridge Helpers for Streamlit
# -------------------
def stream_chat_sync(
    user_input: str | None,
    config: dict[str, Any],
    enabled_mcp_servers: list[str] | None = None,
    cancel_event: threading.Event | None = None,
    enabled_local_tools: list[str] | None = None,
):
    """Stream (message_chunk, metadata) synchronously from the async LangGraph agent."""
    active_bot = get_chatbot(enabled_mcp_servers, enabled_local_tools)
    msg_queue: queue.Queue[Any] = queue.Queue()
    sentinel = object()
    graph_input = {"messages": [HumanMessage(content=user_input)]} if user_input is not None else None

    async def _produce() -> None:
        try:
            async for item in active_bot.astream(
                graph_input,
                config=config,
                stream_mode="messages",
            ):
                if cancel_event and cancel_event.is_set():
                    break
                msg_queue.put(item)
        except Exception as exc:
            msg_queue.put(exc)
        finally:
            msg_queue.put(sentinel)

    asyncio.run_coroutine_threadsafe(_produce(), _ASYNC_LOOP)

    while True:
        if cancel_event and cancel_event.is_set():
            break
        try:
            item = msg_queue.get(timeout=0.25)
        except queue.Empty:
            continue
        if item is sentinel:
            break
        if isinstance(item, Exception):
            raise item
        yield item


async def _rollback_last_turn_async(
    thread_id: Any,
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> str | None:
    active_bot = get_chatbot(enabled_mcp_servers, enabled_local_tools)
    cfg = {"configurable": {"thread_id": str(thread_id)}}
    state = await active_bot.aget_state(config=cfg)
    messages = list(state.values.get("messages", [])) if state and state.values else []

    last_human_idx = -1
    last_human_content = ""
    for idx in range(len(messages) - 1, -1, -1):
        if isinstance(messages[idx], HumanMessage):
            last_human_idx = idx
            last_human_content = str(messages[idx].content or "")
            break

    if last_human_idx == -1 or not last_human_content:
        return None

    removals = [RemoveMessage(id=m.id) for m in messages[last_human_idx + 1 :] if getattr(m, "id", None)]
    await active_bot.aupdate_state(cfg, {"messages": removals}, as_node="tools")
    return last_human_content


def rollback_last_turn(
    thread_id: Any,
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> str | None:
    """Remove the latest user+assistant turn from LangGraph state and return its user prompt."""
    return run_async(_rollback_last_turn_async(thread_id, enabled_mcp_servers, enabled_local_tools))


async def _prepare_edit_turn_async(
    thread_id: Any,
    user_turn_index: int,
    new_text: str,
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> str | None:
    active_bot = get_chatbot(enabled_mcp_servers, enabled_local_tools)
    cfg = {"configurable": {"thread_id": str(thread_id)}}
    state = await active_bot.aget_state(config=cfg)
    messages = list(state.values.get("messages", [])) if state and state.values else []

    human_indices = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if user_turn_index < 0 or user_turn_index >= len(human_indices):
        return None

    target_idx = human_indices[user_turn_index]
    orig_msg = messages[target_idx]
    orig_raw = str(orig_msg.content or "")

    clean_new = new_text.strip()
    if not clean_new:
        return None

    if orig_raw.startswith("[Attached files: "):
        first_line, _, _ = orig_raw.partition("\n")
        updated_content = f"{first_line}\n{clean_new}"
    else:
        updated_content = clean_new

    updates: list[BaseMessage] = []
    if getattr(orig_msg, "id", None):
        updates.append(HumanMessage(id=orig_msg.id, content=updated_content))
    else:
        updates.append(HumanMessage(content=updated_content))

    for msg in messages[target_idx + 1 :]:
        if getattr(msg, "id", None):
            updates.append(RemoveMessage(id=msg.id))

    await active_bot.aupdate_state(cfg, {"messages": updates}, as_node="tools")
    return updated_content


def prepare_edit_turn(
    thread_id: Any,
    user_turn_index: int,
    new_text: str,
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> str | None:
    """Update a specific user turn in-place and remove subsequent turns for clean re-generation."""
    return run_async(
        _prepare_edit_turn_async(
            thread_id,
            user_turn_index,
            new_text,
            enabled_mcp_servers,
            enabled_local_tools,
        )
    )


async def _get_thread_messages_async(thread_id: Any) -> list[BaseMessage]:
    state = await chatbot.aget_state(config={"configurable": {"thread_id": thread_id}})
    return state.values.get("messages", []) if state and state.values else []


def get_thread_messages(thread_id: Any) -> list[BaseMessage]:
    """Fetch stored conversation messages for a given thread_id."""
    return run_async(_get_thread_messages_async(thread_id))


async def _retrieve_all_threads_async() -> list[Any]:
    all_threads = set()
    async for checkpoint in checkpointer.alist(None):
        all_threads.add(checkpoint.config["configurable"]["thread_id"])
    return list(all_threads)


def retrieve_all_threads() -> list[Any]:
    """Return all saved thread IDs from the SQLite checkpointer."""
    return run_async(_retrieve_all_threads_async())
