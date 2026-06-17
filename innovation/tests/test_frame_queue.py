"""Tests for latest-frame queue."""

from src.camera.frame_queue import LatestFrameQueue


def test_get_latest_returns_most_recent_item():
  q = LatestFrameQueue(maxsize=2)

  q.put_latest("frame-1")
  q.put_latest("frame-2")
  q.put_latest("frame-3")

  assert q.get_latest(timeout=0.1) == "frame-3"


def test_put_latest_drops_oldest_when_full():
  q = LatestFrameQueue(maxsize=1)

  q.put_latest("old")
  q.put_latest("new")

  assert q.get_latest(timeout=0.1) == "new"
