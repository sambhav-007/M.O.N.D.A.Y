from agents.comms_agent import CommunicationAgent
from agents.computer_agent import ComputerAgent
from core.planner import MasterPlanner


def test_contacts_do_not_contain_sample_people(monkeypatch) -> None:
    monkeypatch.setattr("agents.comms_agent.scan_outlook_com_contacts", lambda _: [])
    assert CommunicationAgent().get_contacts() == []


def test_create_folder_requires_a_real_name() -> None:
    planner = MasterPlanner()
    result = planner.process_command("create a new folder on my desktop")["execution_result"]
    assert result["success"] is False
    assert result["error"] == "NO_FOLDER_NAME"


def test_network_lookup_does_not_claim_loopback_as_machine_ip(monkeypatch) -> None:
    monkeypatch.setattr("socket.gethostbyname", lambda _: (_ for _ in ()).throw(OSError("offline")))
    result = ComputerAgent().get_network_info()
    assert result["success"] is False
    assert result["error"] == "LOCAL_IP_UNAVAILABLE"