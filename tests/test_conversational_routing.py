from core.planner import MasterPlanner


def test_greeting_with_identity_question_is_conversational() -> None:
    planner = MasterPlanner()
    result = planner.process_command("hey what are you monday")['execution_result']
    assert result["success"] is True
    assert result["skill"] == "chitchat"
    assert "explore" in result["message"].lower()


def test_study_cross_question_creates_follow_up_state() -> None:
    planner = MasterPlanner()
    result = planner.process_command("quiz me on subject ai ml")['execution_result']
    assert result["pending_clarification"] is True
    assert result["question_number"] == 1
    answer = planner.process_command("machine learning learns patterns from data")['execution_result']
    assert answer["question_number"] == 2


def test_stock_recommendation_asks_for_scope() -> None:
    planner = MasterPlanner()
    result = planner.process_command("tell me about the best overperforming stocks in indian market")['execution_result']
    assert result["pending_clarification"] is True
    assert result["error"] == "NEEDS_MARKET_SCOPE"