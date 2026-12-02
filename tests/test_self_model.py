from core.self_model import SelfModel


class _Planner:
    pending_clarification = None
    autonomy_daemon = type("Daemon", (), {"running": False})()
    last_routing_decision = None


def test_self_model_reports_operations_not_consciousness() -> None:
    snapshot = SelfModel(_Planner()).snapshot()
    assert snapshot["self_awareness"] == "operational_introspection_only"
    assert "tier_2_gated" in snapshot["capabilities"]


def test_self_model_proposals_require_approval_and_do_not_edit() -> None:
    model = SelfModel(_Planner())
    result = model.propose_change("Improve retrieval ranking", ["agents/memory_agent.py"])
    assert result["success"] is True
    assert result["proposal"]["requires_user_approval"] is True
    assert result["proposal"]["can_modify_security_policy"] is False


def test_self_model_rejects_absolute_paths() -> None:
    result = SelfModel(_Planner()).propose_change("change", ["C:\\Windows\\system32"])
    assert result["error"] == "INVALID_CHANGE_PROPOSAL"