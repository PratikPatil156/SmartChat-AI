from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from ai.graph import get_thread_messages, invoke_with_fallback, retrieve_all_threads
from db.threads import (
    assert_thread_access,
    get_pinned_thread_ids,
    get_saved_thread_title,
    get_thread_image_map,
    get_user_owned_thread_ids,
)
from rag_utils import get_thread_documents


def resolve_thread_title(thread_id: str) -> str:
    saved = get_saved_thread_title(thread_id)
    if saved:
        return saved
    try:
        messages = get_thread_messages(thread_id)
        for msg in messages:
            if isinstance(msg, HumanMessage) and msg.content:
                text = str(msg.content).strip()
                if text.startswith("[Attached files:"):
                    lines = text.splitlines()
                    text = "\n".join(lines[1:]).strip() or text
                return (text[:25] + "...") if len(text) > 28 else text
    except Exception:
        pass
    return "Start Chat"


def generate_title_from_messages(messages: list[Any]) -> str | None:
    turns = []
    for msg in messages:
        if isinstance(msg, HumanMessage) and msg.content:
            turns.append(f"User: {msg.content}")
        elif isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
            turns.append(f"Assistant: {msg.content}")
    if not turns:
        return None

    prompt = (
        "You are a chat title generator. Summarize the following conversation segment into a single, "
        "extremely brief, highly specific topic-based title of 3-5 words. Do not use quotes, punctuation, "
        "or explanations. Just output the clean title.\n\n"
        f"Conversation:\n{chr(10).join(turns[-6:])}\n\nTitle:"
    )
    try:
        title = invoke_with_fallback(prompt).strip()
        title = title.replace('"', "").replace("'", "").replace(".", "").strip()
        return (title[:25] + "...") if len(title) > 28 else title
    except Exception:
        return None


def format_ui_messages(thread_id: str) -> list[dict[str, Any]]:
    messages = get_thread_messages(thread_id)
    image_map = get_thread_image_map(thread_id)
    history: list[dict[str, Any]] = []

    for msg in messages:
        if isinstance(msg, HumanMessage) and msg.content:
            raw = str(msg.content)
            attached_names: list[str] = []
            display = raw
            if raw.startswith("[Attached files: "):
                first_line, _, rest = raw.partition("\n")
                names_part = first_line.removeprefix("[Attached files: ").removesuffix("]")
                attached_names = [n.strip() for n in names_part.split(",") if n.strip()]
                display = rest.strip()
            images = [
                {"filename": name, "data_url": image_map[name]}
                for name in attached_names
                if name in image_map
            ]
            history.append(
                {
                    "role": "user",
                    "content": display,
                    "attached_files": attached_names,
                    "images": images,
                }
            )
        elif isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
            history.append({"role": "assistant", "content": msg.content})
    return history


def list_user_threads(user_id: str) -> list[dict[str, Any]]:
    owned_ids = get_user_owned_thread_ids(user_id)
    thread_ids = retrieve_all_threads()
    pinned_ids = get_pinned_thread_ids()
    items = []
    for tid in reversed(thread_ids):
        tid_str = str(tid)
        if tid_str not in owned_ids:
            continue
        items.append(
            {
                "thread_id": tid_str,
                "title": resolve_thread_title(tid_str),
                "pinned": tid_str in pinned_ids,
            }
        )
    return items


def get_user_thread_detail(thread_id: str, user_id: str) -> dict[str, Any]:
    assert_thread_access(thread_id, user_id)
    pinned_ids = get_pinned_thread_ids()
    return {
        "thread_id": thread_id,
        "title": resolve_thread_title(thread_id),
        "pinned": str(thread_id) in pinned_ids,
        "messages": format_ui_messages(thread_id),
        "documents": get_thread_documents(thread_id),
    }
