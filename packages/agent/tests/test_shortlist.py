from agent.shortlist import rank_families
from contracts import FAMILIES
from shared import ChatTurn, ScriptedLLMClient, ToolCall

HISTORY = [{"role": "system", "content": "s"}, {"role": "user", "content": "unit"}]


def _ranking(families):
    return ChatTurn(tool_calls=[ToolCall(id="r", name="rank_families", arguments={"families": families})])


def test_agent_ranking_comes_first_and_every_family_is_covered():
    llm = ScriptedLLMClient([_ranking(["vfd", "efficient_motor", "not_a_family", "vfd"])])
    ranked = rank_families(llm, HISTORY, proposed=["efficient_motor"])
    assert ranked[:2] == ["vfd", "efficient_motor"]
    assert sorted(ranked) == FAMILIES
    # The finished conversation is extended for the ranking, not changed.
    assert llm.received[0][:2] == HISTORY and len(HISTORY) == 2


def test_a_proposed_family_the_ranking_leaves_out_goes_first():
    ranked = rank_families(ScriptedLLMClient([_ranking(["lighting"])]), HISTORY, proposed=["boiler_thermal"])
    assert ranked[:2] == ["boiler_thermal", "lighting"]


def test_no_ranking_falls_back_to_the_report_order():
    ranked = rank_families(ScriptedLLMClient([ChatTurn(content="done")]), HISTORY, proposed=["pump", "vfd"])
    assert ranked[:2] == ["pump", "vfd"] and sorted(ranked) == FAMILIES
