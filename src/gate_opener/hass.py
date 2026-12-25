"""Send the open command through the Home Assistant REST API."""

import http.client
import json
import re
import urllib.error
import urllib.request
from typing import Any

from .config import HomeAssistantConfig

SERVICES = {
    "cover": "open_cover",
    "button": "press",
    "input_button": "press",
    "switch": "turn_on",
    "script": "turn_on",
    "lock": "unlock",
}


class HomeAssistantError(Exception):
    """maybe_sent is True if the gate could have received the command."""

    def __init__(self, message: str, maybe_sent: bool = False):
        super().__init__(message)
        self.maybe_sent = maybe_sent


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Following a redirect could hand the token to another server.
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class HomeAssistant:
    def __init__(self, config: HomeAssistantConfig, token: str):
        entity_id = config.entity_id or ""
        if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity_id):
            raise HomeAssistantError(f"entity_id '{entity_id}' is not valid. Example: cover.gate")
        self.entity_id = entity_id
        self.domain = entity_id.split(".")[0]
        service = config.service or SERVICES.get(self.domain)
        if service is None:
            raise HomeAssistantError(f"set home_assistant.service for entity type '{self.domain}'")
        self.service = service.removeprefix(self.domain + ".")
        self.state_entity = config.state_entity or (self.entity_id if self.domain == "cover" else None)
        # YAML turns an unquoted on or off into true or false.
        words = {True: "on", False: "off"}
        self._skip = {words[s] if isinstance(s, bool) else str(s).lower() for s in config.skip_when_state}
        if not re.match(r"https?://[^/]", config.url):
            raise HomeAssistantError(f"url '{config.url}' must start with http:// or https://")
        self._url = config.url.rstrip("/")
        self._token = token
        self._timeout = config.timeout_s
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _request(self, path: str, body: dict[str, str] | None = None) -> Any:
        writing = body is not None
        request = urllib.request.Request(  # noqa: S310  the scheme is checked in __init__
            self._url + path,
            data=json.dumps(body).encode() if writing else None,
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as err:
            hint = {401: "token not accepted", 404: "entity or service not found"}.get(err.code, err.reason)
            raise HomeAssistantError(f"HTTP {err.code}: {hint}", writing and err.code >= 500) from err
        except urllib.error.URLError as err:
            # The connection could not be made. A timeout can also occur after sending.
            raise HomeAssistantError(
                f"no connection to {self._url}: {err.reason}",
                writing and isinstance(err.reason, TimeoutError),
            ) from err
        except (OSError, ValueError, http.client.HTTPException) as err:
            raise HomeAssistantError(f"no valid answer: {err or type(err).__name__}", writing) from err

    def state(self, entity_id: str) -> str:
        return str(self._request(f"/api/states/{entity_id}")["state"]).lower()

    def open_gate(self) -> str:
        """Open the gate. Returns a sentence for the log."""
        if self.state_entity:
            state = self.state(self.state_entity)
            if state in self._skip:
                return f"no command sent, {self.state_entity} is already '{state}'"
            if state == "unavailable":
                raise HomeAssistantError(f"{self.state_entity} is unavailable")
        self._request(f"/api/services/{self.domain}/{self.service}", {"entity_id": self.entity_id})
        return f"sent {self.domain}.{self.service} to {self.entity_id}"
