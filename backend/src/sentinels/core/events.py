"""In-process pub/sub used for Server-Sent Events, with per-subscriber RBAC filtering."""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from typing import Any

from sentinels.core.deps import Principal
from sentinels.domain import Role


@dataclass
class Subscriber:
    principal: Principal
    queue: asyncio.Queue[str]
    loop: asyncio.AbstractEventLoop


@dataclass
class EventBroker:
    _subscribers: list[Subscriber] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def subscribe(self, principal: Principal) -> Subscriber:
        sub = Subscriber(principal, asyncio.Queue(maxsize=500), asyncio.get_running_loop())
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    @staticmethod
    def _allowed(principal: Principal, departments: list[str] | None, audience: str) -> bool:
        if audience == "security":
            return principal.role == Role.ADMIN
        if principal.sees_all_departments:
            return True
        return bool(departments) and principal.department_id in (departments or [])

    def publish(
        self,
        event_type: str,
        data: dict[str, Any],
        *,
        departments: list[str] | None = None,
        audience: str = "ops",
    ) -> None:
        """Thread-safe publish callable from worker threads."""
        message = json.dumps({"type": event_type, "data": data}, default=str)
        with self._lock:
            targets = [s for s in self._subscribers if self._allowed(s.principal, departments, audience)]
        for sub in targets:
            try:
                sub.loop.call_soon_threadsafe(_put_nowait, sub.queue, message)
            except RuntimeError:
                self.unsubscribe(sub)


def _put_nowait(queue: asyncio.Queue[str], message: str) -> None:
    if not queue.full():
        queue.put_nowait(message)


broker = EventBroker()
