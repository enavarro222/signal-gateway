"""Tests of the HTTP client."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import aiohttp
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.signal_gateway.signal import (
    SignalApiError,
    SignalConnectionError,
    SignalHTTPClient,
)

URL = "http://signal:8080"
NUMBER = "+33612345678"


@pytest.fixture
def mocker() -> AiohttpClientMocker:
    return AiohttpClientMocker()


@pytest.fixture
async def client(mocker: AiohttpClientMocker) -> AsyncIterator[SignalHTTPClient]:
    session = mocker.create_session(asyncio.get_running_loop())
    yield SignalHTTPClient(f"{URL}/", NUMBER, session)
    await session.close()


async def test_about_and_accounts(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.get(f"{URL}/v1/about", json={"mode": "json-rpc", "version": "0.102"})
    mocker.get(f"{URL}/v1/accounts", json=[{"number": NUMBER, "aci": "x"}, {}])
    assert await client.get_about() == {"mode": "json-rpc", "version": "0.102"}
    assert await client.get_accounts() == [NUMBER]


async def test_old_accounts_format(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    """Older API versions list the numbers themselves."""
    mocker.get(f"{URL}/v1/accounts", json=[NUMBER])
    mocker.get(f"{URL}/v1/about", json=["unexpected"])
    assert await client.get_accounts() == [NUMBER]
    assert await client.get_about() == {}


async def test_send_message(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.post(f"{URL}/v2/send", json={"timestamp": "1795037877123"})
    result = await client.send_message("+33698765432", "Hello", ["YWJj"], "styled")
    assert result == {"timestamp": "1795037877123"}
    method, url, payload, _ = mocker.mock_calls[-1]
    assert (method, str(url)) == ("POST", f"{URL}/v2/send")
    assert payload == {
        "recipients": ["+33698765432"],
        "message": "Hello",
        "number": NUMBER,
        "text_mode": "styled",
        "base64_attachments": ["YWJj"],
    }


async def test_send_message_without_attachments(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.post(f"{URL}/v2/send", text="")
    assert await client.send_message("+33698765432", "Hello") is None
    assert "base64_attachments" not in mocker.mock_calls[-1][2]


async def test_answer_that_is_not_json(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.post(f"{URL}/v2/send", text="sent")
    assert await client.send_message("+33698765432", "Hello") == {"response": "sent"}


async def test_reaction_add_and_remove(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.post(f"{URL}/v1/reactions/{NUMBER}", status=204)
    mocker.delete(f"{URL}/v1/reactions/{NUMBER}", status=204)
    await client.send_reaction("group.abc", "👍", NUMBER, 1795037877123)
    await client.send_reaction("group.abc", "👍", NUMBER, 1795037877123, remove=True)
    (add_method, _, add_payload, _), (remove_method, _, _, _) = mocker.mock_calls
    assert (add_method, remove_method) == ("POST", "DELETE")
    assert add_payload == {
        "recipient": "group.abc",
        "reaction": "👍",
        "target_author": NUMBER,
        "timestamp": 1795037877123,
    }


async def test_remote_delete(
    mocker: AiohttpClientMocker, client: SignalHTTPClient
) -> None:
    mocker.delete(f"{URL}/v1/remote-delete/{NUMBER}", status=201)
    await client.remote_delete("+33698765432", 1795037877123)
    assert mocker.mock_calls[-1][2] == {
        "recipient": "+33698765432",
        "timestamp": 1795037877123,
    }


async def test_api_error(mocker: AiohttpClientMocker, client: SignalHTTPClient) -> None:
    mocker.post(f"{URL}/v2/send", status=400, text='{"error":"Invalid group"}')
    with pytest.raises(SignalApiError) as err:
        await client.send_message("group.abc", "Hello")
    assert err.value.status == 400
    assert "Invalid group" in str(err.value)


@pytest.mark.parametrize("exc", [aiohttp.ClientError("down"), TimeoutError()])
async def test_connection_error(
    mocker: AiohttpClientMocker, client: SignalHTTPClient, exc: Exception
) -> None:
    mocker.get(f"{URL}/v1/about", exc=exc)
    with pytest.raises(SignalConnectionError):
        await client.get_about()
