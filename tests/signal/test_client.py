from unittest.mock import AsyncMock

import pytest

from custom_components.signal_gateway.signal.client import SignalClient


@pytest.mark.asyncio
async def test_signal_client_send_message():
    session = AsyncMock()
    client = SignalClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )
    # Patch the HTTP client's send_message method
    client._http_client.send_message = AsyncMock(return_value={"success": True})
    result = await client.send_message("+33698765432", "Hello", base64_attachments=None)
    assert result == {"success": True}


def test_signal_client_set_message_handler():
    session = AsyncMock()
    client = SignalClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    def handler(msg):
        return None

    client.set_message_handler(handler)
    assert client._ws_listener._message_handler == handler


def test_signal_client_phone_number():
    client = SignalClient(
        api_url="http://localhost:8080",
        phone_number="+33612345678",
        session=AsyncMock(),
    )
    assert client.phone_number == "+33612345678"


@pytest.mark.asyncio
async def test_signal_client_send_reaction():
    client = SignalClient(
        api_url="http://localhost:8080",
        phone_number="+33612345678",
        session=AsyncMock(),
    )
    client._http_client.send_reaction = AsyncMock(return_value=None)
    await client.send_reaction("group.abc=", "✅", "+33612345678", 42, remove=True)
    client._http_client.send_reaction.assert_awaited_once_with(
        "group.abc=", "✅", "+33612345678", 42, True
    )


@pytest.mark.asyncio
async def test_signal_client_delete_message():
    client = SignalClient(
        api_url="http://localhost:8080",
        phone_number="+33612345678",
        session=AsyncMock(),
    )
    client._http_client.remote_delete = AsyncMock(return_value=None)
    await client.delete_message("group.abc=", 42)
    client._http_client.remote_delete.assert_awaited_once_with("group.abc=", 42)


@pytest.mark.asyncio
async def test_signal_client_start_stop_listening():
    client = SignalClient(
        api_url="http://localhost:8080",
        phone_number="+33612345678",
        session=AsyncMock(),
    )
    client._ws_listener.connect = AsyncMock()
    client._ws_listener.disconnect = AsyncMock()
    await client.start_listening()
    await client.stop_listening()
    client._ws_listener.connect.assert_awaited_once()
    client._ws_listener.disconnect.assert_awaited_once()
