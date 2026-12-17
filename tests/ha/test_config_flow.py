"""Tests of the config, reconfigure and options flows."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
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

from .conftest import FRIEND, NUMBER, URL, make_entry

USER_INPUT = {CONF_SIGNAL_CLI_REST_API_URL: f"{URL}/", CONF_PHONE_NUMBER: "33612345678"}


async def test_user_flow(hass: HomeAssistant, api: AiohttpClientMocker) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"] == {
        "docs_url": "https://github.com/bbernhard/signal-cli-rest-api"
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Signal {NUMBER}"
    # Trailing slash and lost "+" are fixed.
    assert result["data"] == {
        CONF_SIGNAL_CLI_REST_API_URL: URL,
        CONF_PHONE_NUMBER: NUMBER,
    }
    assert result["options"] == {CONF_WEBSOCKET_ENABLED: True, CONF_RECIPIENTS: ""}
    assert result["result"].unique_id == NUMBER


@pytest.mark.parametrize(
    ("mock", "user_input", "errors"),
    [
        (
            {},
            {**USER_INPUT, CONF_SIGNAL_CLI_REST_API_URL: "signal:8080"},
            {CONF_SIGNAL_CLI_REST_API_URL: "invalid_url"},
        ),
        ({"exc": TimeoutError()}, USER_INPUT, {"base": "cannot_connect"}),
        ({"status": 404, "text": "nope"}, USER_INPUT, {"base": "invalid_api"}),
        (
            {"accounts": [FRIEND]},
            USER_INPUT,
            {CONF_PHONE_NUMBER: "account_not_registered"},
        ),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock: dict[str, object],
    user_input: dict[str, str],
    errors: dict[str, str],
) -> None:
    accounts = mock.pop("accounts", [NUMBER])
    aioclient_mock.get(f"{URL}/v1/about", **(mock or {"json": {}}))  # type: ignore[arg-type]
    aioclient_mock.get(f"{URL}/v1/accounts", json=accounts)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors

    # The user can fix it and go on.
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/about", json={"mode": "json-rpc"})
    aioclient_mock.get(f"{URL}/v1/accounts", json=[NUMBER])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_unexpected_error(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(
        "custom_components.signal_gateway.config_flow.SignalClient.get_about",
        side_effect=ValueError("boom"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
    assert result["errors"] == {"base": "unknown"}


async def test_already_configured(
    hass: HomeAssistant, api: AiohttpClientMocker
) -> None:
    make_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(
    hass: HomeAssistant, loaded: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    new_url = "http://new-signal:8080"
    aioclient_mock.get(f"{new_url}/v1/about", json={"mode": "json-rpc"})
    aioclient_mock.get(f"{new_url}/v1/accounts", json=[NUMBER, FRIEND])
    result = await loaded.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"

    # Errors are shown on the form.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SIGNAL_CLI_REST_API_URL: "nope", CONF_PHONE_NUMBER: NUMBER},
    )
    assert result["errors"] == {CONF_SIGNAL_CLI_REST_API_URL: "invalid_url"}

    # Another account is refused.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SIGNAL_CLI_REST_API_URL: new_url, CONF_PHONE_NUMBER: FRIEND},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"

    result = await loaded.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SIGNAL_CLI_REST_API_URL: new_url, CONF_PHONE_NUMBER: NUMBER},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded.data[CONF_SIGNAL_CLI_REST_API_URL] == new_url


async def test_options(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_WEBSOCKET_ENABLED: False, CONF_RECIPIENTS: f"{FRIEND}\n{NUMBER}"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    # The entry was reloaded with the new options.
    assert loaded.runtime_data.default_recipients == [FRIEND, NUMBER]
    assert loaded.runtime_data.listening is False
