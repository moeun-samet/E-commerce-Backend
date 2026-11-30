import asyncio
import logging
import threading
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RealtimeHub:
    def __init__(self) -> None:
        self._queues: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    async def subscribe(self, topic: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        with self._lock:
            self._loop = asyncio.get_running_loop()
            self._queues[topic].add(queue)
        return queue

    def unsubscribe(self, topic: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._queues[topic].discard(queue)
            if not self._queues[topic]:
                del self._queues[topic]

    def publish(self, topic: str, event: dict[str, Any]) -> None:
        with self._lock:
            loop = self._loop
        if loop is None or loop.is_closed():
            return

        future = asyncio.run_coroutine_threadsafe(self._broadcast(topic, event), loop)
        future.add_done_callback(self._log_publish_error)

    async def _broadcast(self, topic: str, event: dict[str, Any]) -> None:
        with self._lock:
            queues = tuple(self._queues.get(topic, ()))
        for queue in queues:
            await queue.put(event)

    @staticmethod
    def _log_publish_error(future: Any) -> None:
        try:
            future.result()
        except Exception:
            logger.exception("Failed to publish real-time event")

    @staticmethod
    async def send_events(
        websocket: WebSocket,
        queue: asyncio.Queue[dict[str, Any]],
    ) -> None:
        while True:
            await websocket.send_json(await queue.get())


realtime_hub = RealtimeHub()
