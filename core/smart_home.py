"""Small, configuration-gated Home Assistant client.

The client is deliberately synchronous because tool handlers are synchronous.
It never attempts a network call until both the hub URL and access token are
configured, and it returns the project's result contract for every outcome.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit
from typing import Any, Dict

import requests

from core.contracts import AgentResult, SystemQuery


class HomeAssistantClient:
    """Run a small allowlist of Home Assistant entity services."""

    _SERVICES = {
        "light": {"turn_on", "turn_off"},
        "switch": {"turn_on", "turn_off"},
        "fan": {"turn_on", "turn_off"},
        "media_player": {"turn_on", "turn_off"},
        "cover": {"open_cover", "close_cover", "stop_cover"},
        "lock": {"lock", "unlock"},
    }

    def __init__(self, base_url: str | None = None, token: str | None = None,
                 timeout: float = 5.0) -> None:
        self.base_url = (base_url or os.getenv("MONDAY_HA_URL", "")).rstrip("/")
        self.token = token or os.getenv("MONDAY_HA_TOKEN", "")
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        try:
            url = urlsplit(self.base_url)
            return bool(url.scheme in {"http", "https"} and url.hostname and self.token.strip()
                        and not url.username and not url.password and not url.query and not url.fragment
                        and "\\" not in self.base_url and (url.port is None or url.port > 0))
        except ValueError:
            return False

    def toggle_light(self, entity_id: str, state: str) -> Dict[str, Any]:
        """Turn a configured light entity on or off."""
        state = state.strip().lower()
        if state not in {"on", "off"}:
            return AgentResult.failed(
                "Smart-home state must be 'on' or 'off'.", error="INVALID_STATE"
            ).as_dict()
        result = self.control("light", entity_id, f"turn_{state}")
        if result.get("success"):
            result["state"] = state
        return result

    def control(self, domain: str, entity_id: str, service: str) -> Dict[str, Any]:
        """Call one explicitly allowlisted service on one matching entity."""
        domain = str(domain or "").strip().lower()
        service = str(service or "").strip().lower()
        entity_id = str(entity_id or "").strip().lower()
        if domain not in self._SERVICES or service not in self._SERVICES.get(domain, set()):
            return AgentResult.failed(
                "That Home Assistant device action is not supported.", error="UNSUPPORTED_SERVICE"
            ).as_dict()
        if not re.fullmatch(rf"{domain}\.[a-z0-9]+(?:_[a-z0-9]+)*", entity_id):
            return AgentResult.failed(
                f"Give me an entity ID in the {domain} domain.", error="INVALID_ENTITY_ID"
            ).as_dict()
        if not self.configured:
            return AgentResult.not_configured(
                "Home Assistant device control",
                needs="MONDAY_HA_URL and MONDAY_HA_TOKEN",
            ).as_dict()

        url = f"{self.base_url}/api/services/{domain}/{service}"
        try:
            response = requests.post(
                url,
                headers={"Authorization": f"Bearer {self.token}"},
                json={"entity_id": entity_id},
                timeout=self.timeout, allow_redirects=False,
            )
            response.raise_for_status()
            if not 200 <= response.status_code < 300:
                raise requests.RequestException("Unexpected service response")
        except requests.RequestException as exc:
            return AgentResult.failed(
                f"Home Assistant could not perform {service} on '{entity_id}' ({type(exc).__name__}).",
                error="HOME_ASSISTANT_REQUEST_FAILED",
            ).as_dict()

        return AgentResult.ok(
            f"Home Assistant accepted {service} for '{entity_id}'.",
            evidence=SystemQuery(source=url, detail=f"HTTP {response.status_code}"),
            data={"entity_id": entity_id, "domain": domain, "service": service},
        ).as_dict()
