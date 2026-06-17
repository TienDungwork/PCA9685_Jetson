"""Emergency stop state — software layer."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EmergencyState:
    active: bool = False
    message: str = ""

    def trigger(self, message: str = "Emergency stop active") -> None:
        self.active = True
        self.message = message

    def reset(self) -> None:
        self.active = False
        self.message = ""
