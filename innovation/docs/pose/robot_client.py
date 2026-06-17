"""HTTP client cho Jetson PCA9685 Servo API — docs/api/arm-control.openapi.json."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import requests

from robot_config import REQUEST_TIMEOUT_S, ROBOT_BASE_URL


class RobotApiError(Exception):
    """Lỗi gọi API cánh tay robot."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class RobotClient:
    """Client gọn cho các endpoint điều khiển khớp."""

    base_url: str = ROBOT_BASE_URL
    timeout: float = REQUEST_TIMEOUT_S
    _joint_limits: Dict[str, Dict[str, float]] = field(default_factory=dict)
    _emergency_stopped: bool = False

    def _url(self, path: str) -> str:
        return f"{self.base_url.rstrip('/')}{path}"

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = requests.request(method, self._url(path), timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise RobotApiError(f"Không kết nối được {self.base_url}: {exc}") from exc

        if resp.status_code == 423:
            self._emergency_stopped = True
            detail = resp.json().get("detail", "emergency stop active")
            raise RobotApiError(str(detail), status_code=423)

        if resp.status_code >= 400:
            detail = resp.text
            try:
                detail = resp.json().get("detail", detail)
            except Exception:
                pass
            raise RobotApiError(str(detail), status_code=resp.status_code)

        if resp.content:
            return resp.json()
        return {}

    def health(self) -> dict:
        return self._request("GET", "/health")

    def get_joints(self) -> dict:
        from robot_limits import effective_limits

        data = self._request("GET", "/joints")
        self._emergency_stopped = bool(data.get("emergency_stopped", False))
        joints = data.get("joints", {})
        self._joint_limits = {}
        for name, info in joints.items():
            lo, hi = effective_limits(info)
            self._joint_limits[name] = {"min_angle": lo, "max_angle": hi}
        return data

    def clamp_angle(self, joint_name: str, angle: float) -> float:
        limits = self._joint_limits.get(joint_name)
        if not limits:
            return angle
        return max(limits["min_angle"], min(limits["max_angle"], angle))

    def move_joints(self, targets: Dict[str, float], step_delay_ms: int = 0) -> dict:
        clamped = {name: self.clamp_angle(name, ang) for name, ang in targets.items()}
        return self._request(
            "POST",
            "/joints/move",
            json={"targets": clamped, "step_delay_ms": step_delay_ms},
        )

    def release_all(self) -> dict:
        return self._request("POST", "/joints/release-all")

    def emergency_stop(self) -> dict:
        data = self._request("POST", "/emergency/stop")
        self._emergency_stopped = True
        return data

    def emergency_reset(self) -> dict:
        data = self._request("POST", "/emergency/reset")
        self._emergency_stopped = bool(data.get("emergency_stopped", False))
        return data

    @property
    def emergency_stopped(self) -> bool:
        return self._emergency_stopped

    @property
    def connected(self) -> bool:
        try:
            self.health()
            return True
        except RobotApiError:
            return False
