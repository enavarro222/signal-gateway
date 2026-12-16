"""Tests for the signal_gateway send_message, send_reaction and delete_message actions."""

from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.signal_gateway.const import DOMAIN
from custom_components.signal_gateway.services import (
    SERVICE_DELETE_MESSAGE,
    SERVICE_SEND_MESSAGE,
    SERVICE_SEND_REACTION,
    async_setup_services,
)

OWN_NUMBER = "+33600000000"
GROUP = "group.Wm1GclpXZHliM1Z3YVdSbWIzSmtiMk4xYldWdWRHRjBhVzl1TURBd01EQT0="


def _client(number: str = OWN_NUMBER) -> MagicMock:
    client = MagicMock()
    client.phone_number = number
    client.send_message = AsyncMock(return_value={"timestamp": "1795037877123"})
    client.send_reaction = AsyncMock(return_value=None)
    client.delete_message = AsyncMock(return_value=None)
    return client


@pytest.fixture
def client(hass: HomeAssistant) -> MagicMock:
    """Register the actions with a single loaded entry."""
    mock = _client()
    hass.data[DOMAIN] = {"entry_1": {"client": mock}}
    async_setup_services(hass)
    return mock


async def test_send_message_returns_timestamp(hass: HomeAssistant, client) -> None:
    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        {"target": GROUP, "message": "Hello"},
        blocking=True,
        return_response=True,
    )

    assert response == {"target": GROUP, "timestamp": 1795037877123}
    client.send_message.assert_awaited_once_with(
        target=GROUP, message="Hello", text_mode="normal"
    )


async def test_send_message_without_response(hass: HomeAssistant, client) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        {"target": "33612345678", "message": "Hi", "text_mode": "styled"},
        blocking=True,
    )

    client.send_message.assert_awaited_once_with(
        target="+33612345678", message="Hi", text_mode="styled"
    )


async def test_send_message_no_timestamp(hass: HomeAssistant, client) -> None:
    client.send_message.return_value = {"success": True, "response": "ok"}

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        {"target": GROUP, "message": "Hello"},
        blocking=True,
        return_response=True,
    )

    assert response == {"target": GROUP, "timestamp": None}


@pytest.mark.parametrize(
    "error", [RuntimeError("Signal API error: 400"), aiohttp.ClientError("down")]
)
async def test_send_message_api_error(hass: HomeAssistant, client, error) -> None:
    client.send_message.side_effect = error

    with pytest.raises(HomeAssistantError, match="Failed to send Signal message"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_MESSAGE,
            {"target": GROUP, "message": "Hello"},
            blocking=True,
        )


async def test_send_reaction_defaults_to_own_message(
    hass: HomeAssistant, client
) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_REACTION,
        {"target": GROUP, "emoji": "✅", "target_timestamp": "1795037877123"},
        blocking=True,
    )

    client.send_reaction.assert_awaited_once_with(
        recipient=GROUP,
        emoji="✅",
        target_author=OWN_NUMBER,
        target_timestamp=1795037877123,
        remove=False,
    )


async def test_send_reaction_other_author_remove(hass: HomeAssistant, client) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_REACTION,
        {
            "target": GROUP,
            "emoji": "👍",
            "target_timestamp": 42,
            "target_author": "33611111111",
            "remove": True,
        },
        blocking=True,
    )

    client.send_reaction.assert_awaited_once_with(
        recipient=GROUP,
        emoji="👍",
        target_author="+33611111111",
        target_timestamp=42,
        remove=True,
    )


async def test_send_reaction_api_error(hass: HomeAssistant, client) -> None:
    client.send_reaction.side_effect = RuntimeError("Signal API error: 400")

    with pytest.raises(HomeAssistantError, match="Failed to send Signal reaction"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_REACTION,
            {"target": GROUP, "emoji": "✅", "target_timestamp": 42},
            blocking=True,
        )


async def test_delete_message(hass: HomeAssistant, client) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_DELETE_MESSAGE,
        {"target": "33611111111", "target_timestamp": "1795037877123"},
        blocking=True,
    )

    client.delete_message.assert_awaited_once_with(
        recipient="+33611111111", target_timestamp=1795037877123
    )


@pytest.mark.parametrize(
    "error", [RuntimeError("Signal API error: 400"), aiohttp.ClientError("down")]
)
async def test_delete_message_api_error(hass: HomeAssistant, client, error) -> None:
    client.delete_message.side_effect = error

    with pytest.raises(HomeAssistantError, match="Failed to delete Signal message"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_DELETE_MESSAGE,
            {"target": GROUP, "target_timestamp": 42},
            blocking=True,
        )


async def test_entry_selection(hass: HomeAssistant) -> None:
    first, second = _client("+33600000001"), _client("+33600000002")
    hass.data[DOMAIN] = {"entry_1": {"client": first}, "entry_2": {"client": second}}
    async_setup_services(hass)

    with pytest.raises(ServiceValidationError, match="2 Signal Gateway entries"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_MESSAGE,
            {"target": GROUP, "message": "Hello"},
            blocking=True,
        )

    with pytest.raises(ServiceValidationError, match="'entry_3' is not loaded"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_MESSAGE,
            {"config_entry_id": "entry_3", "target": GROUP, "message": "Hello"},
            blocking=True,
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_REACTION,
        {
            "config_entry_id": "entry_2",
            "target": GROUP,
            "emoji": "✅",
            "target_timestamp": 42,
        },
        blocking=True,
    )
    first.send_reaction.assert_not_awaited()
    assert second.send_reaction.await_args.kwargs["target_author"] == "+33600000002"


async def test_no_entry_loaded(hass: HomeAssistant) -> None:
    async_setup_services(hass)

    with pytest.raises(ServiceValidationError, match="0 Signal Gateway entries"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_REACTION,
            {"target": GROUP, "emoji": "✅", "target_timestamp": 42},
            blocking=True,
        )


async def test_actions_with_real_client(hass: HomeAssistant) -> None:
    """Send then react through the real SignalClient, only the HTTP session mocked."""
    # pylint: disable=import-outside-toplevel
    from custom_components.signal_gateway.signal import SignalClient

    response = AsyncMock()
    response.status = 201
    response.text = AsyncMock(return_value='{"timestamp":"1795037877123"}')
    # Real json-rpc answer: a list with one object per send
    response.json = AsyncMock(return_value=[{"timestamp": "1795037877123"}])
    cm = AsyncMock()
    cm.__aenter__.return_value = response
    session = MagicMock()
    session.post = MagicMock(return_value=cm)

    hass.data[DOMAIN] = {
        "entry_1": {"client": SignalClient("http://signal:8080", OWN_NUMBER, session)}
    }
    async_setup_services(hass)

    sent = await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        {"target": GROUP, "message": "Hello"},
        blocking=True,
        return_response=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_REACTION,
        {"target": GROUP, "emoji": "✅", "target_timestamp": sent["timestamp"]},
        blocking=True,
    )

    (send_url,), _ = session.post.call_args_list[0]
    (react_url,), react_kwargs = session.post.call_args_list[1]
    assert send_url == "http://signal:8080/v2/send"
    assert react_url == f"http://signal:8080/v1/reactions/{OWN_NUMBER}"
    assert react_kwargs["json"] == {
        "recipient": GROUP,
        "reaction": "✅",
        "target_author": OWN_NUMBER,
        "timestamp": 1795037877123,
    }
