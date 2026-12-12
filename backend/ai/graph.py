import asyncio
from datetime import datetime
import queue
import threading
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import START, StateGraph
from langgraph.graph.message import RemoveMessage, add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from ai.local_tools import LOCAL_TOOLS
from ai.mcp_manager import DEFAULT_MCP_SERVERS, MCP_STATUS, load_mcp_tools
from ai.media import FALLBACK_LLMS, is_rate_limit_error
from ai.runtime import ASYNC_LOOP, checkpointer, run_async
from rag_utils import get_thread_documents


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
    "- When the user's current message includes [Fresh visual analysis...], answer directly from that analysis — do NOT call search_uploaded_documents unless they explicitly ask about an older uploaded file.\n"
    "- When non-image documents (PDF, text, CSV, code) are uploaded in this conversation and the user asks about them, use search_uploaded_documents to retrieve relevant passages.\n"
    "- Formatting: Use clean headings and Markdown bullet lists for detailed multi-point answers or resume/document summaries. If you use a Markdown table, keep cells short and NEVER emit raw HTML tags such as <br>.\n"
    "- Tool efficiency: Run at most 1-2 tool calls per turn whenever possible. After running duckduckgo_search or search_uploaded_documents once, answer directly from the retrieved results without chaining redundant calls.\n"
    "- Never narrate internal tool-calling steps or raw tool output in your response; present only the clean final result.\n"
    "- Keep your tone conversational, natural, and friendly."
)

_LOCAL_TOOL_NAMES = [t.name for t in LOCAL_TOOLS]
_GRAPH_CACHE: dict[tuple[Any, ...], Any] = {}
_BUILD_LOCK = threading.Lock()


def get_chatbot(
    enabled_mcp_servers: list[str] | None = None,
    enabled_local_tools: list[str] | None = None,
) -> Any:
    """Return a compiled LangGraph chatbot with selected local tools and active MCP tools."""
    selected_mcp = list(DEFAULT_MCP_SERVERS if enabled_mcp_servers is None else enabled_mcp_servers)
    selected_local = list(_LOCAL_TOOL_NAMES if enabled_local_tools is None else enabled_local_tools)
    cache_key = (tuple(sorted(selected_mcp)), tuple(sorted(selected_local)))

    with _BUILD_LOCK:
        if cache_key in _GRAPH_CACHE:
            return _GRAPH_CACHE[cache_key]

        mcp_tools = run_async(load_mcp_tools(selected_mcp)) if selected_mcp else []
        local_tools = [t for t in LOCAL_TOOLS if t.name in selected_local]
        all_tools = local_tools + mcp_tools
        has_canva_tools = any(t.name == "create-design" for t in all_tools)
        bound_llms = [m.bind_tools(all_tools) for m in FALLBACK_LLMS] if all_tools else []

        def _prepare_llm_messages(
            state_messages: list[BaseMessage],
            thread_id: str,
            extra_context: str = "",
        ) -> tuple[list[BaseMessage], int]:
            """Keep recent context bounded and attach active document/image context note."""
            recent = list(state_messages[-8:])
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
            if extra_context:
                sys_text += (
                    f"\n[Fresh visual analysis of the image(s) attached to the user's CURRENT message:\n{extra_context}\n"
                    "IMPORTANT: Answer the user's question about the attached image directly from this visual analysis. "
                    "Do NOT call search_uploaded_documents unless the user explicitly asks about an older uploaded document.]"
                )

            def _tool_content_to_text(content: Any) -> str:
                if isinstance(content, str):
                    return content
                if isinstance(content, list):
                    parts = []
                    for block in content:
                        if isinstance(block, dict) and isinstance(block.get("text"), str):
                            parts.append(block["text"])
                        else:
                            parts.append(str(block))
                    return "\n".join(parts)
                return str(content)

            compact: list[BaseMessage] = [SystemMessage(content=sys_text)]
            for msg in recent:
                if isinstance(msg, ToolMessage):
                    text = _tool_content_to_text(msg.content)
                    if len(text) > 2200:
                        text = text[:2200] + "\n...[truncated]"
                    compact.append(
                        ToolMessage(
                            content=text,
                            tool_call_id=msg.tool_call_id,
                            name=msg.name,
                        )
                    )
                else:
                    compact.append(msg)

            return compact, tool_calls_in_turn

        def _strip_tool_frames_for_unbound(messages: list[BaseMessage]) -> list[BaseMessage]:
            """Convert tool_calls/ToolMessages into plain text notes so unbound models never fail with tool_choice=none."""
            plain_msgs: list[BaseMessage] = []
            tool_notes: list[str] = []
            for msg in messages:
                if isinstance(msg, ToolMessage):
                    t_name = getattr(msg, "name", "tool") or "tool"
                    tool_notes.append(f"- {t_name}: {msg.content}")
                elif isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                    if isinstance(msg.content, str) and msg.content.strip():
                        plain_msgs.append(AIMessage(content=msg.content))
                else:
                    plain_msgs.append(msg)

            if tool_notes:
                note_block = (
                    "[Tool outputs already retrieved for this turn:\n"
                    + "\n".join(tool_notes)
                    + "\n]\nUse these retrieved results to answer the user directly in plain text. "
                    "Do NOT attempt to call any tools."
                )
                if plain_msgs and isinstance(plain_msgs[0], SystemMessage):
                    plain_msgs[0] = SystemMessage(
                        content=f"{plain_msgs[0].content}\n\n{note_block}"
                    )
                else:
                    plain_msgs.insert(0, SystemMessage(content=note_block))
            return plain_msgs

        async def chat_node(state: ChatState, config: RunnableConfig) -> dict[str, list[BaseMessage]]:
            configurable = config.get("configurable", {})
            thread_id = str(configurable.get("thread_id", ""))
            extra_context = str(configurable.get("extra_context", ""))
            messages, tool_calls_in_turn = _prepare_llm_messages(
                list(state["messages"]), thread_id, extra_context
            )

            candidates: list[tuple[bool, Any]] = []
            if tool_calls_in_turn >= 3 or not bound_llms:
                candidates = [(False, m) for m in FALLBACK_LLMS]
            else:
                candidates = [(True, m) for m in bound_llms]
                if 1 <= tool_calls_in_turn < 3:
                    candidates.extend((False, m) for m in FALLBACK_LLMS)

            unbound_messages: list[BaseMessage] | None = None
            last_exc: Exception | None = None
            for idx, (is_bound, candidate) in enumerate(candidates):
                try:
                    invoke_msgs = messages
                    if not is_bound:
                        if unbound_messages is None:
                            unbound_messages = _strip_tool_frames_for_unbound(messages)
                        invoke_msgs = unbound_messages

                    response = await candidate.ainvoke(invoke_msgs)
                    has_text = isinstance(response.content, str) and bool(response.content.strip())
                    has_tools = bool(getattr(response, "tool_calls", None))
                    if not is_bound and has_tools and idx < len(candidates) - 1:
                        continue
                    if not has_text and not has_tools and idx < len(candidates) - 1:
                        continue
                    return {"messages": [response]}
                except Exception as exc:
                    err_s = str(exc).lower()
                    is_retryable = (
                        is_rate_limit_error(exc)
                        or "413" in err_s
                        or "tool choice is none" in err_s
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
            MCP_STATUS.get(name, {}).get("ok", False) for name in selected_mcp
        )
        if all_mcp_ready:
            _GRAPH_CACHE[cache_key] = compiled
        return compiled


def invoke_with_fallback(prompt: str) -> str:
    """Invoke plain text LLM with automatic Groq TPM fallback for auxiliary tasks."""
    last_exc: Exception | None = None
    for idx, candidate in enumerate(FALLBACK_LLMS):
        try:
            response = candidate.invoke(prompt)
            return response.content if isinstance(response.content, str) else str(response.content)
        except Exception as exc:
            if is_rate_limit_error(exc) and idx < len(FALLBACK_LLMS) - 1:
                last_exc = exc
                continue
            raise
    raise last_exc  # pragma: no cover


chatbot = get_chatbot(DEFAULT_MCP_SERVERS)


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

    asyncio.run_coroutine_threadsafe(_produce(), ASYNC_LOOP)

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
