"""Provider-agnostic LLM client so the API model and the open model stay swappable
behind one interface, per the Agent component's "works with an API model and an open
model" requirement."""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatTurn:
    """One model reply in a tool-calling conversation."""

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)


def assistant_message(turn: ChatTurn) -> dict[str, Any]:
    """The turn as an OpenAI-style message, to append to the conversation."""
    message: dict[str, Any] = {"role": "assistant", "content": turn.content}
    if turn.tool_calls:
        message["tool_calls"] = [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
            }
            for c in turn.tool_calls
        ]
    return message


class LLMClient(ABC):
    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        """Return the model's text completion for a single-turn prompt."""

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatTurn:
        """One turn of a tool-calling conversation. Messages and tools use the OpenAI format."""
        raise NotImplementedError(f"{type(self).__name__} does not support tool calling")


class ApiLLMClient(LLMClient):
    """A hosted model through OpenRouter. total_cost_usd accumulates OpenRouter's reported cost."""

    def __init__(self, model: str, api_key: str, timeout: float = 180.0) -> None:
        self.model = model
        self._api_key = api_key
        self._timeout = timeout
        self.total_cost_usd = 0.0
        self.cached_tokens = 0
        self.prompt_tokens = 0

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        body = {
            "model": self.model,
            # Only the system prompt is marked: batch jobs repeat it on every call, the prompt itself differs.
            "messages": self._cached(messages[:1]) + messages[1:] if system else messages,
            "temperature": temperature,
            "usage": {"include": True},
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return self._post(body)["content"]

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatTurn:
        body = {
            "model": self.model,
            "messages": self._cached(messages),
            "tools": tools,
            "temperature": 0.0,
            "usage": {"include": True},
        }
        message = self._post(body)
        calls = [
            ToolCall(c["id"], c["function"]["name"], json.loads(c["function"]["arguments"] or "{}"))
            for c in message.get("tool_calls") or []
        ]
        return ChatTurn(content=message.get("content"), tool_calls=calls)

    def web_search(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        """OpenRouter's web plugin: the pages it found, as {url, title, content}, from the reply's citations.
        Billed per result on top of the (short) model reply."""
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": f"Search the web for: {query}. Reply in one line."}],
            "plugins": [{"id": "web", "max_results": max_results}],
            "usage": {"include": True},
        }
        annotations = self._post(body).get("annotations") or []
        return [
            {"url": c.get("url", ""), "title": c.get("title", ""), "content": c.get("content", "")}
            for a in annotations
            if a.get("type") == "url_citation" and (c := a.get("url_citation"))
        ]

    def _cached(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Marks cache breakpoints for Anthropic models: after the system prompt (which also caches the tool
        list ahead of it) and on the newest message, so each turn of a tool loop re-reads everything before
        it at the cached-input price instead of the full one. Works on a copy; the caller's list is kept."""
        if not self.model.startswith("anthropic/"):
            return messages
        marked = [dict(m) for m in messages]
        for index in {0, len(marked) - 1}:
            message = marked[index]
            if isinstance(message.get("content"), str) and message["content"]:
                message["content"] = [
                    {"type": "text", "text": message["content"], "cache_control": {"type": "ephemeral"}}
                ]
        return marked

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json=body,
            timeout=self._timeout,
        )
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage", {})
        self.total_cost_usd += usage.get("cost") or 0.0
        self.prompt_tokens += usage.get("prompt_tokens") or 0
        self.cached_tokens += (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return data["choices"][0]["message"]


class OpenLLMClient(LLMClient):
    """Wraps a locally or self-hosted open-weight model."""

    def __init__(self, model_path: str) -> None:
        self.model_path = model_path

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        raise NotImplementedError("wire up the chosen open model's inference server here")


class ScriptedLLMClient(LLMClient):
    """Replays fixed model turns, for developing and testing tool-calling loops without API spend.
    `received` keeps every message list the loop sent, so tests can check what the model would see."""

    def __init__(self, turns: list[ChatTurn], completions: list[str] | None = None) -> None:
        self._turns = list(turns)
        self._completions = list(completions or [])
        self.received: list[list[dict[str, Any]]] = []
        self.total_cost_usd = 0.0
        self.cached_tokens = 0
        self.prompt_tokens = 0

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        if not self._completions:
            raise RuntimeError("ScriptedLLMClient ran out of scripted completions")
        return self._completions.pop(0)

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatTurn:
        self.received.append([dict(m) for m in messages])
        if not self._turns:
            raise RuntimeError("ScriptedLLMClient ran out of scripted turns")
        return self._turns.pop(0)


def get_llm_client(provider: str, **kwargs: str) -> LLMClient:
    if provider == "api":
        return ApiLLMClient(**kwargs)
    if provider == "open":
        return OpenLLMClient(**kwargs)
    raise ValueError(f"unknown provider: {provider!r}")
