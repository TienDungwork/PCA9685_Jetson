from __future__ import annotations

from typing import Any, Dict

import requests


class JetsonApiError(RuntimeError):
    pass


class EmergencyStopActiveError(JetsonApiError):
    pass


class JetsonClient:
    def __init__(self, base_url: str, timeout_s: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _request(self, method: str, path: str, **kwargs: Any) -> Dict[str, Any]:
        response = requests.request(method, self._url(path), timeout=self.timeout_s, **kwargs)
        if response.status_code == 423:
            detail = self._extract_detail(response)
            raise EmergencyStopActiveError(str(detail))
        if response.status_code >= 400:
            detail = self._extract_detail(response)
            raise JetsonApiError(f"{response.status_code} {path}: {detail}")
        return response.json()

    @staticmethod
    def _extract_detail(response: requests.Response) -> Any:
        try:
            payload = response.json()
        except ValueError:
            return response.text
        return payload.get("detail", payload)

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health")

    def joints_state(self) -> Dict[str, Any]:
        return self._request("GET", "/joints")

    def profiles(self) -> Dict[str, Any]:
        return self._request("GET", "/profiles")

    def apply_pose(self, name: str, step_delay_ms: int = 0) -> Dict[str, Any]:
        return self._request("POST", f"/poses/{name}/apply", params={"step_delay_ms": step_delay_ms})

    def move_many(self, targets: Dict[str, float], step_delay_ms: int = 0) -> Dict[str, Any]:
        payload = {"targets": targets, "step_delay_ms": step_delay_ms}
        return self._request("POST", "/joints/move", json=payload)

    def release_all(self) -> Dict[str, Any]:
        return self._request("POST", "/joints/release-all")
