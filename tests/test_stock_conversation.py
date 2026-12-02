from core.planner import MasterPlanner


def test_multibagger_question_enters_safe_market_clarification() -> None:
    planner = MasterPlanner()
    result = planner.process_command(
        "tell me a stock in automotive industry which has the potential to be a multi bagger"
    )["execution_result"]
    assert result["pending_clarification"] is True
    assert result["error"] == "NEEDS_MARKET_SCOPE"