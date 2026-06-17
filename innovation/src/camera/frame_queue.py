"""Thread-safe latest-frame queue."""

from __future__ import annotations

import queue
import threading
from typing import Any, Optional


class LatestFrameQueue:
    def __init__(self, maxsize: int = 2) -> None:
        self._maxsize = max(1, maxsize)
        self._queue: queue.Queue = queue.Queue(maxsize=self._maxsize)
        self._lock = threading.Lock()

    def put_latest(self, item: Any) -> None:
        with self._lock:
            while self._queue.full():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
            try:
                self._queue.put_nowait(item)
            except queue.Full:
                pass

    def get_latest(self, timeout: float = 0.05) -> Optional[Any]:
        item = None
        try:
            item = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
        return item

    def clear(self) -> None:
        with self._lock:
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
