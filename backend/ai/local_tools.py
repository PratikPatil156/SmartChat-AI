import os
from typing import Any

from ddgs import DDGS
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
import requests

from rag_utils import search_thread_documents

_ddg_runner = DuckDuckGoSearchRun(region="us-en")
_NEWS_KEYWORDS = (
    "news",
    "headline",
    "headlines",
    "latest",
    "today",
    "breaking",
    "current affairs",
    "recent",
)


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
    except Exception as exc:
        return {"error": str(exc)}


@tool
def get_stock_price(symbol: str) -> dict:
    """
    Fetch latest stock price for a given symbol (e.g. 'AAPL', 'TSLA')
    using Alpha Vantage with API key in the URL.
    """
    try:
        api_key = os.getenv("ALPHAVANTAGE_API_KEY", "C9PE94QUEW9VWGFM").strip()
        url = f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey={api_key}"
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
