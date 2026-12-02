"""Small, configuration-gated Home Assistant client.

The client is deliberately synchronous because tool handlers are synchronous.
It never attempts a network call until both the hub URL and access token are
configured, and it returns the project's result contract for every outcome.
"""

from __future__ import annotations

import os
from typing import Any, Dict

import requests

from core.contracts import AgentResult, SystemQuery


class HomeAssistantClient:
    """Toggle Home Assistant light entities through its REST API."""

    def __init__(self, base_url: str | None = None, token: str | None = None,
                 timeout: float = 5.0) -> None:
        self.base_url = (base_url or os.getenv("MONDAY_HA_URL", "")).rstrip("/")
        self.token = token or os.getenv("MONDAY_HA_TOKEN", "")
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.token)

    def toggle_light(self, entity_id: str, state: str) -> Dict[str, Any]:
        """Turn a configured light entity on or off."""
        state = state.strip().lower()
        if state not in {"on", "off"}:
            return AgentResult.failed(
                "Smart-home state must be 'on' or 'off'.", error="INVALID_STATE"
            ).as_dict()
        if not self.configured:
            return AgentResult.unsupported(
                f"switch '{entity_id}' {state}",
                detail="Set MONDAY_HA_URL and MONDAY_HA_TOKEN to enable Home Assistant.",
            ).as_dict()

        url = f"{self.base_url}/api/services/light/turn_{state}"
        try:
            response = requests.post(
                url,
                headers={"Authorization": f"Bearer {self.token}"},
                json={"entity_id": entity_id},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            return AgentResult.failed(
                f"Home Assistant could not switch '{entity_id}' {state}: {exc}",
                error="HOME_ASSISTANT_REQUEST_FAILED",
            ).as_dict()

        return AgentResult.ok(
            f"Smart-home light '{entity_id}' turned {state}.",
            evidence=SystemQuery(source=url, detail=f"HTTP {response.status_code}"),
            data={"entity_id": entity_id, "state": state},
        ).as_dict()