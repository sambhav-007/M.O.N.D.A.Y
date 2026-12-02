def test_remote_model_identity_is_configurable_without_claiming_frontier_access(monkeypatch):
    monkeypatch.setenv("MONDAY_REMOTE_MODEL", "provider-compatible-model")
    from core.llm_remote import RemoteAnswerStage

    assert RemoteAnswerStage.model == "gemini-1.5-flash"  # class default remains honest
    assert RemoteAnswerStage().model == "provider-compatible-model"