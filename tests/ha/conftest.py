"""Fixtures of the Signal Gateway tests."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.signal_gateway.const import (
    CONF_PHONE_NUMBER,
    CONF_RECIPIENTS,
    CONF_SIGNAL_CLI_REST_API_URL,
    CONF_WEBSOCKET_ENABLED,
    DOMAIN,
)

URL = "http://signal:8080"
NUMBER = "+33612345678"
FRIEND = "+33698765432"
GROUP = "group.ZmFrZWdyb3VwaWQ="


@pytest.fixture(autouse=True)
def listener() -> Iterator[dict[str, AsyncMock]]:
    """Do not open real WebSockets in Home Assistant tests."""
    with (
        patch(
            "custom_components.signal_gateway.signal.SignalWebSocketListener.connect"
        ) as connect,
        patch(
            "custom_components.signal_gateway.signal.SignalWebSocketListener.disconnect"
        ) as disconnect,
    ):
        yield {"connect": connect, "disconnect": disconnect}


@pytest.fixture
def api(aioclient_mock: AiohttpClientMocker) -> AiohttpClientMocker:
    """A signal-cli-rest-api in json-rpc mode with the account registered."""
    aioclient_mock.get(f"{URL}/v1/about", json={"mode": "json-rpc", "version": "0.102"})
    aioclient_mock.get(f"{URL}/v1/accounts", json=[{"number": NUMBER}])
    aioclient_mock.post(f"{URL}/v2/send", json=[{"timestamp": "1795037877123"}])
    return aioclient_mock


def make_entry(
    hass: HomeAssistant,
    recipients: str = FRIEND,
    websocket: bool = True,
    version: int = 2,
    unique_id: str = NUMBER,
    **kwargs: Any,
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Signal",
        version=version,
        unique_id=unique_id,
        data={CONF_SIGNAL_CLI_REST_API_URL: URL, CONF_PHONE_NUMBER: NUMBER},
        options={CONF_WEBSOCKET_ENABLED: websocket, CONF_RECIPIENTS: recipients},
        **kwargs,
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded(hass: HomeAssistant, api: AiohttpClientMocker) -> MockConfigEntry:
    """A loaded entry with one default recipient."""
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
