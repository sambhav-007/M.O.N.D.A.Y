from core.planner import MasterPlanner


def test_new_memory_command_is_not_consumed_by_market_question() -> None:
    planner = MasterPlanner()
    planner.process_command("tell me a stock in automotive industry which has the potential to be a multi bagger")
    result = planner.process_command("remember my favorite color is blue")["execution_result"]
    assert result["skill"] == "remember_fact"
    assert result["success"] is True
    assert "previous market" in result["message"].lower()


def test_new_question_is_not_consumed_by_study_quiz() -> None:
    planner = MasterPlanner()
    planner.process_command("quiz me on machine learning")
    result = planner.process_command("what is the weather")["execution_result"]
    assert result["skill"] == "weather"