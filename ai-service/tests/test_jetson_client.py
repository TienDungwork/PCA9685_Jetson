import json
from unittest.mock import patch

from src.jetson_client import EmergencyStopActiveError, JetsonApiError, JetsonClient


class DummyResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def test_jetson_client_raises_on_404() -> None:
    client = JetsonClient("http://127.0.0.1:8000")
    with patch("src.jetson_client.requests.request", return_value=DummyResponse(404, {"detail": "not found"})):
        try:
            client.joints_state()
        except JetsonApiError as exc:
            assert "404" in str(exc)
        else:
            raise AssertionError("expected JetsonApiError")


def test_jetson_client_raises_on_423() -> None:
    client = JetsonClient("http://127.0.0.1:8000")
    with patch(
        "src.jetson_client.requests.request",
        return_value=DummyResponse(423, {"detail": "emergency stop is active"}),
    ):
        try:
            client.move_many({"CH_0": 90})
        except EmergencyStopActiveError as exc:
            assert "emergency stop" in str(exc)
        else:
            raise AssertionError("expected EmergencyStopActiveError")
