"""WebSocket listener: what is passed on, heartbeat, reconnection without end."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from custom_components.signal_gateway.signal import websocket_listener
from custom_components.signal_gateway.signal.websocket_listener import (
    SignalWebSocketListener,
)

from .conftest import MockSession, MockWebSocketClient


class ScriptedConnect:
    """ws_connect replacement: each call plays the next step of a script.

    A step is an Exception (the connection fails) or a list of messages (the
    connection opens, delivers them, then closes).
    """

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        step = self.steps.pop(0) if self.steps else Exception("no more steps")

        class _Ctx:
            async def __aenter__(self):
                if isinstance(step, Exception):
                    raise step

                async def messages():
                    for msg in step:
                        yield msg

                return MockWebSocketClient(messages)

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


def make_listener(connect):
    return SignalWebSocketListener(
        api_url="http://localhost:8080",
        phone_number="+15550000000",
        session=MockSession(connect),
    )


REACTION = {
    "envelope": {
        "sourceNumber": "+15551111111",
        "dataMessage": {
            "timestamp": 2,
            "message": None,
            "reaction": {"emoji": "👍", "targetSentTimestamp": 1},
        },
    }
}
RECEIPT = {"envelope": {"sourceNumber": "+15551111111", "receiptMessage": {}}}
TYPING = {"envelope": {"sourceNumber": "+15551111111", "typingMessage": {}}}


@pytest.mark.asyncio
async def test_reactions_are_passed_on_receipts_are_not():
    listener = make_listener(ScriptedConnect([]))
    handler = AsyncMock()
    listener.set_message_handler(handler)
    for msg in (RECEIPT, TYPING, REACTION):
        await listener._handle_message(json.dumps(msg))
    handler.assert_awaited_once_with(REACTION)


@pytest.mark.asyncio
async def test_connects_with_heartbeat():
    connect = ScriptedConnect([[json.dumps(REACTION)]])
    listener = make_listener(connect)
    listener.set_message_handler(AsyncMock())
    listener._running = True
    await listener._connect_and_listen("ws://x")
    assert connect.calls[0][1]["heartbeat"] == 20


def test_retry_delay_doubles_up_to_the_cap():
    listener = make_listener(ScriptedConnect([]))
    delays = []
    for count in range(0, 7):
        listener._retry_count = count
        delays.append(listener._next_delay())
    assert delays == [5, 5, 10, 20, 40, 60, 60]


@pytest.mark.asyncio
async def test_keeps_retrying_forever_by_default(monkeypatch):
    """The listener no longer gives up after 10 failed attempts."""
    connect = ScriptedConnect([Exception("refused")] * 30)
    listener = make_listener(connect)
    listener._running = True

    async def fast_sleep(_delay):
        if not connect.steps:
            listener._running = False

    monkeypatch.setattr(websocket_listener.asyncio, "sleep", fast_sleep)
    await asyncio.wait_for(listener._listen(), timeout=5)
    assert len(connect.calls) >= 30


@pytest.mark.asyncio
async def test_retry_count_resets_once_connected(monkeypatch):
    """Backoff restarts from the first delay after a successful connection."""
    connect = ScriptedConnect(
        [Exception("refused"), Exception("refused"), [], Exception("refused")]
    )
    listener = make_listener(connect)
    listener.set_message_handler(AsyncMock())
    listener._running = True
    delays = []

    async def recording_sleep(delay):
        delays.append(delay)
        if not connect.steps:
            listener._running = False

    monkeypatch.setattr(websocket_listener.asyncio, "sleep", recording_sleep)
    await asyncio.wait_for(listener._listen(), timeout=5)
    # fail, fail, connected then closed, fail
    assert delays == [5, 10, 5, 5]
