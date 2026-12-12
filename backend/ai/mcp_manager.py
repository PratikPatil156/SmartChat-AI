import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import load_mcp_tools as _load_session_mcp_tools
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from ai.runtime import ASYNC_LOOP, register_shutdown_hook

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

MCP_TOOL_CACHE: dict[str, list[Any]] = {}
MCP_STATUS: dict[str, dict[str, Any]] = {}
_MCP_SESSION_CONTROLS: dict[str, tuple[asyncio.Task[Any], asyncio.Event]] = {}
_CANVA_JOB_READY_AT: dict[str, float] = {}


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
                            cur = MCP_STATUS.get(server_name, {})
                            if cur.get("auth_url") != url:
                                MCP_STATUS[server_name] = {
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
                    loaded = await _load_session_mcp_tools(session, server_name=server_name)
                    loaded = _finalize_loaded_tools(loaded, cfg)
                    if not ready_future.done():
                        ready_future.set_result(loaded)
                    await stop_event.wait()
        else:
            async with create_session(cfg["connection"]) as session:
                await session.initialize()
                loaded = await _load_session_mcp_tools(session, server_name=server_name)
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
    if server_name in MCP_TOOL_CACHE and MCP_STATUS.get(server_name, {}).get("ok"):
        return MCP_TOOL_CACHE[server_name]

    MCP_STATUS[server_name] = {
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
        MCP_TOOL_CACHE[server_name] = loaded
        MCP_STATUS[server_name] = {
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
        MCP_STATUS[server_name] = {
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
    wanted = set(server_names)
    for active_name in list(_MCP_SESSION_CONTROLS.keys()):
        if active_name not in wanted:
            task, stop_event = _MCP_SESSION_CONTROLS.pop(active_name)
            stop_event.set()
            MCP_TOOL_CACHE.pop(active_name, None)
            MCP_STATUS[active_name] = {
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
                ASYNC_LOOP.call_soon_threadsafe(task.cancel)
            except Exception:
                pass

    for name in server_names:
        if name not in MCP_SERVER_CATALOG:
            continue
        cur = MCP_STATUS.get(name, {})
        if name in MCP_TOOL_CACHE and cur.get("ok"):
            continue
        if cur.get("connecting"):
            continue
        MCP_STATUS[name] = {
            "ok": False,
            "connecting": True,
            "count": 0,
            "tools": [],
            "auth_url": None,
            "error": None,
        }
        asyncio.run_coroutine_threadsafe(_load_single_mcp_server(name), ASYNC_LOOP)

    return get_mcp_status()


async def load_mcp_tools(server_names: list[str]) -> list[Any]:
    """Load tools for all requested MCP servers concurrently, reusing persistent sessions."""
    missing = [name for name in server_names if name in MCP_SERVER_CATALOG and name not in MCP_TOOL_CACHE]
    if missing:
        await asyncio.gather(*[_load_single_mcp_server(name) for name in missing])

    combined: list[Any] = []
    for name in server_names:
        combined.extend(MCP_TOOL_CACHE.get(name, []))
    return combined


def get_mcp_status() -> dict[str, dict[str, Any]]:
    """Return connection status and loaded tool counts for all cataloged MCP servers."""
    return dict(MCP_STATUS)


async def close_mcp_sessions() -> None:
    for _, stop_event in list(_MCP_SESSION_CONTROLS.values()):
        stop_event.set()
    for task, _ in list(_MCP_SESSION_CONTROLS.values()):
        try:
            await asyncio.wait_for(task, timeout=3)
        except Exception:
            pass
    _MCP_SESSION_CONTROLS.clear()


register_shutdown_hook(close_mcp_sessions)
