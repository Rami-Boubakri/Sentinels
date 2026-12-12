from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from sse_starlette.sse import EventSourceResponse

from sentinels.core.deps import Principal, get_current_user
from sentinels.core.events import broker

router = APIRouter()


@router.get("/events")
async def events(request: Request, user: Principal = Depends(get_current_user)) -> EventSourceResponse:
    """Authenticated SSE stream; each subscriber only receives events for departments it may see."""
    sub = broker.subscribe(user)

    async def generator() -> AsyncIterator[dict[str, str]]:
        try:
            while not await request.is_disconnected():
                try:
                    message = await asyncio.wait_for(sub.queue.get(), timeout=15.0)
                    yield {"event": "message", "data": message}
                except TimeoutError:
                    yield {"event": "heartbeat", "data": "ping"}
        finally:
            broker.unsubscribe(sub)

    return EventSourceResponse(generator())
