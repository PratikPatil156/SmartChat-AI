import asyncio
import atexit
import sys
import threading
from typing import Any, Awaitable, Callable

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from core.config import DB_PATH, get_database_url
from rag_utils import init_rag_db

init_rag_db()

ASYNC_LOOP = (
    asyncio.SelectorEventLoop()
    if sys.platform == "win32" and get_database_url()
    else asyncio.new_event_loop()
)


def _loop_worker(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()


_LOOP_THREAD = threading.Thread(target=_loop_worker, args=(ASYNC_LOOP,), daemon=True)
_LOOP_THREAD.start()

_SHUTDOWN_HOOKS: list[Callable[[], Awaitable[None]]] = []


def register_shutdown_hook(hook: Callable[[], Awaitable[None]]) -> None:
    """Register an async cleanup coroutine to run before closing the background loop."""
    _SHUTDOWN_HOOKS.append(hook)


def run_async(coro: Any) -> Any:
    """Execute an async coroutine safely from synchronous code on ASYNC_LOOP."""
    future = asyncio.run_coroutine_threadsafe(coro, ASYNC_LOOP)
    return future.result()


async def _init_checkpointer() -> tuple[Any, Any, bool]:
    db_url = get_database_url()
    if db_url:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        pool = AsyncConnectionPool(
            conninfo=db_url,
            min_size=1,
            max_size=5,
            max_idle=180.0,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            check=AsyncConnectionPool.check_connection,
        )
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        return pool, saver, True

    conn = await aiosqlite.connect(DB_PATH)
    saver = AsyncSqliteSaver(conn=conn)
    await saver.setup()
    return conn, saver, False


_ASYNC_DB_RESOURCE, checkpointer, _IS_PG_CHECKPOINTER = run_async(_init_checkpointer())


async def _close_all_resources() -> None:
    for hook in list(_SHUTDOWN_HOOKS):
        try:
            await hook()
        except Exception:
            pass
    await _ASYNC_DB_RESOURCE.close()


def _shutdown_runtime() -> None:
    try:
        if ASYNC_LOOP.is_running():
            run_async(_close_all_resources())
            ASYNC_LOOP.call_soon_threadsafe(ASYNC_LOOP.stop)
    except Exception:
        pass


atexit.register(_shutdown_runtime)
