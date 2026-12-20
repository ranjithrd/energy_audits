import json

import pytest
from shared import ChatTurn, ScriptedLLMClient, ToolCall, assistant_message


def test_scripted_client_replays_turns_and_records_messages():
    turn = ChatTurn(tool_calls=[ToolCall("c1", "search_cases", {"query": "boiler"})])
    client = ScriptedLLMClient([turn, ChatTurn(content="done")])
    assert client.chat([{"role": "user", "content": "audit"}], tools=[]) is turn
    assert client.chat([], tools=[]).content == "done"
    assert client.received[0] == [{"role": "user", "content": "audit"}]
    with pytest.raises(RuntimeError):
        client.chat([], tools=[])


def test_assistant_message_serialises_tool_calls():
    message = assistant_message(ChatTurn(tool_calls=[ToolCall("c1", "get_case", {"case_id": "dpr-x"})]))
    call = message["tool_calls"][0]
    assert call["id"] == "c1" and call["function"]["name"] == "get_case"
    assert json.loads(call["function"]["arguments"]) == {"case_id": "dpr-x"}


def test_anthropic_requests_mark_cache_breakpoints_without_changing_the_conversation():
    from shared import ApiLLMClient

    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "audit this"},
        {"role": "assistant", "content": None, "tool_calls": []},
        {"role": "tool", "tool_call_id": "1", "content": "result"},
    ]
    marked = ApiLLMClient("anthropic/claude-haiku-5.5", "key")._cached(messages)
    assert marked[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert marked[-1]["content"][0]["text"] == "result"
    assert marked[1]["content"] == "audit this" and messages[0]["content"] == "rules"
    assert ApiLLMClient("openai/gpt-x", "key")._cached(messages) is messages
