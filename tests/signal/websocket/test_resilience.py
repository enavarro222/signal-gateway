"""WebSocket listener: what is passed on, heartbeat, reconnection without end."""

import asyncio
import json
from unittest.mock import AsyncMock

import aiohttp
import pytest

from custom_components.signal_gateway.signal import websocket_listener
from custom_components.signal_gateway.signal.websocket_listener import (
    SignalWebSocketListener,
)

from .conftest import MockSession, MockWebSocketClient, MockWSMessage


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
                if isinstance(step, BaseException):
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
    # Each clock reading is 100 s after the previous one: the connection that
    # opened stayed up long enough to count as a success.
    ticks = iter(range(0, 10_000, 100))
    listener._clock = lambda: next(ticks)
    await asyncio.wait_for(listener._listen(), timeout=5)
    # fail, fail, connected (stable) then closed: back to the first delay;
    # the failure that follows is the second in a row again
    assert delays == [5, 10, 5, 10]


@pytest.mark.asyncio
async def test_connection_closed_right_away_backs_off(monkeypatch):
    """Opened then closed at once by the server: counts as a failed attempt."""
    connect = ScriptedConnect([[], [], [], []])
    listener = make_listener(connect)
    listener.set_message_handler(AsyncMock())
    listener._running = True
    listener._clock = lambda: 0.0  # no time passes: never stable
    delays = []

    async def recording_sleep(delay):
        delays.append(delay)
        if not connect.steps:
            listener._running = False

    monkeypatch.setattr(websocket_listener.asyncio, "sleep", recording_sleep)
    await asyncio.wait_for(listener._listen(), timeout=5)
    assert delays == [5, 10, 20, 40]


def test_retry_delay_does_not_overflow_with_a_float_delay():
    listener = make_listener(ScriptedConnect([]))
    listener.retry_delay = 5.0
    listener._retry_count = 5000
    assert listener._next_delay() == 60


@pytest.mark.asyncio
async def test_photo_reply_is_passed_on():
    listener = make_listener(ScriptedConnect([]))
    handler = AsyncMock()
    listener.set_message_handler(handler)
    photo_reply = {
        "envelope": {
            "sourceNumber": "+15551111111",
            "dataMessage": {
                "timestamp": 3,
                "message": None,
                "attachments": [{"contentType": "image/jpeg"}],
                "quote": {"id": 1, "authorNumber": "+15550000000"},
            },
        }
    }
    await listener._handle_message(json.dumps(photo_reply))
    handler.assert_awaited_once_with(photo_reply)


@pytest.mark.asyncio
async def test_cancel_while_connecting_stops_the_listener():
    """A cancellation during a connection attempt ends _listen (no reconnect)."""
    connect = ScriptedConnect([asyncio.CancelledError()])
    listener = make_listener(connect)
    listener._running = True

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(listener._listen(), timeout=5)
    assert len(connect.calls) == 1


@pytest.mark.asyncio
async def test_websocket_error_and_unknown_frames():
    """ERROR frames stop the connection; other frame types are skipped."""
    listener = make_listener(ScriptedConnect([]))
    websocket = MockWebSocketClient(lambda: None)
    websocket._exception = RuntimeError("boom")
    error = MockWSMessage(None, aiohttp.WSMsgType.ERROR)
    ping = MockWSMessage(None, aiohttp.WSMsgType.PING)
    assert await listener._process_ws_message(error, websocket) is False
    assert await listener._process_ws_message(ping, websocket) is True


@pytest.mark.asyncio
async def test_error_while_reading_is_raised_for_a_reconnect():
    """An error while reading the stream is re-raised, so _listen reconnects."""

    class BrokenClient(MockWebSocketClient):
        async def __anext__(self):
            raise ValueError("broken stream")

    class Ctx:
        async def __aenter__(self):
            return BrokenClient(lambda: None)

        async def __aexit__(self, *exc):
            return False

    listener = make_listener(lambda *a, **k: Ctx())
    listener._running = True
    with pytest.raises(ValueError, match="broken stream"):
        await listener._connect_and_listen("ws://x")


@pytest.mark.asyncio
async def test_disconnect_logs_task_errors(caplog):
    """disconnect() survives a listener task that ended with an error."""
    listener = make_listener(ScriptedConnect([]))

    async def failing():
        raise RuntimeError("task failed")

    listener._task = asyncio.ensure_future(failing())
    await asyncio.sleep(0)
    caplog.set_level("ERROR")
    await listener.disconnect()
    assert "Error while disconnecting WebSocket" in caplog.text
    assert listener._task is None
