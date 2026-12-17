"""Tests of the setup, entities, events, migration and diagnostics."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.signal_gateway import _make_message_handler
from custom_components.signal_gateway.const import (
    CONF_PHONE_NUMBER,
    CONF_RECIPIENTS,
    CONF_SIGNAL_CLI_REST_API_URL,
    CONF_WEBSOCKET_ENABLED,
    DOMAIN,
    EVENT_SIGNAL_REACTION,
    EVENT_SIGNAL_RECEIVED,
    EVENT_SIGNAL_REPLY,
)
from custom_components.signal_gateway.diagnostics import (
    async_get_config_entry_diagnostics,
)
from tests.signal.test_envelope import reaction, reply

from .conftest import FRIEND, NUMBER, URL, make_entry

RECEPTION = "binary_sensor.signal_message_reception"


async def test_setup(
    hass: HomeAssistant, loaded: MockConfigEntry, listener: dict[str, AsyncMock]
) -> None:
    assert loaded.state is ConfigEntryState.LOADED
    listener["connect"].assert_awaited_once()

    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), loaded.entry_id)
    assert device.identifiers == {(DOMAIN, loaded.entry_id)}
    assert device.sw_version == "0.102"
    assert device.entry_type is dr.DeviceEntryType.SERVICE

    entities = er.async_entries_for_config_entry(er.async_get(hass), loaded.entry_id)
    assert sorted(e.entity_id for e in entities) == [RECEPTION, "notify.signal"]
    assert hass.states.get(RECEPTION).state == STATE_OFF

    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED
    listener["disconnect"].assert_awaited_once()


async def test_reception_follows_the_websocket(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    ws = loaded.runtime_data.client._ws_listener
    ws._set_connected(1.0)
    await hass.async_block_till_done()
    assert hass.states.get(RECEPTION).state == STATE_ON
    ws._set_connected(None)
    await hass.async_block_till_done()
    assert hass.states.get(RECEPTION).state == STATE_OFF

    # Once the entity is removed, the listener no longer calls it.
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert ws._state_handler is None


async def test_without_reception_or_recipients(
    hass: HomeAssistant, api: AiohttpClientMocker, listener: dict[str, AsyncMock]
) -> None:
    entry = make_entry(hass, recipients="", websocket=False)
    assert await hass.config_entries.async_setup(entry.entry_id)
    listener["connect"].assert_not_called()
    assert er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id) == []


@pytest.mark.parametrize(
    ("about", "state"),
    [
        ({"exc": TimeoutError()}, ConfigEntryState.SETUP_RETRY),
        ({"status": 500, "text": "boom"}, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_retry(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    about: dict[str, object],
    state: ConfigEntryState,
) -> None:
    aioclient_mock.get(f"{URL}/v1/about", **about)  # type: ignore[arg-type]
    entry = make_entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is state


async def test_account_not_registered(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{URL}/v1/about", json={"mode": "json-rpc"})
    aioclient_mock.get(f"{URL}/v1/accounts", json=[{"number": FRIEND}])
    entry = make_entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.reason is not None
    assert NUMBER in entry.reason


async def test_websocket_needs_json_rpc(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    issue_registry: ir.IssueRegistry,
    listener: dict[str, AsyncMock],
) -> None:
    aioclient_mock.get(f"{URL}/v1/about", json={"mode": "normal"})
    aioclient_mock.get(f"{URL}/v1/accounts", json=[NUMBER])
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    issue_id = f"websocket_needs_json_rpc_{entry.entry_id}"
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders == {"title": "Signal", "mode": "normal"}
    listener["connect"].assert_not_called()
    assert hass.states.get(RECEPTION) is None

    # Turning reception off clears the issue.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_WEBSOCKET_ENABLED: False}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None

    # So does removing the entry.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_WEBSOCKET_ENABLED: True}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None
    await hass.config_entries.async_remove(entry.entry_id)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_migration_from_version_1(
    hass: HomeAssistant, api: AiohttpClientMocker
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Signal",
        version=1,
        data={
            "name": "Signal",
            CONF_SIGNAL_CLI_REST_API_URL: URL,
            CONF_PHONE_NUMBER: NUMBER,
            CONF_WEBSOCKET_ENABLED: False,
            CONF_RECIPIENTS: FRIEND,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.version == 2
    assert entry.unique_id == NUMBER
    assert dict(entry.data) == {
        CONF_SIGNAL_CLI_REST_API_URL: URL,
        CONF_PHONE_NUMBER: NUMBER,
    }
    assert dict(entry.options) == {
        CONF_WEBSOCKET_ENABLED: False,
        CONF_RECIPIENTS: FRIEND,
    }


async def test_migration_keeps_unique_ids_unique(hass: HomeAssistant) -> None:
    """A second entry of the same number does not get it as unique id."""
    make_entry(hass)
    old = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        data={CONF_SIGNAL_CLI_REST_API_URL: URL, CONF_PHONE_NUMBER: NUMBER},
    )
    old.add_to_hass(hass)
    from custom_components.signal_gateway import async_migrate_entry

    assert await async_migrate_entry(hass, old)
    assert old.version == 2
    assert old.unique_id is None
    assert old.options == {CONF_WEBSOCKET_ENABLED: True, CONF_RECIPIENTS: ""}


async def test_migration_from_the_future(hass: HomeAssistant) -> None:
    entry = make_entry(hass, version=3)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_events(hass: HomeAssistant) -> None:
    own = "+15550000000"
    fired: dict[str, list[Event]] = {
        name: []
        for name in (EVENT_SIGNAL_RECEIVED, EVENT_SIGNAL_REPLY, EVENT_SIGNAL_REACTION)
    }
    for name, events in fired.items():
        hass.bus.async_listen(name, events.append)
    handle = _make_message_handler(hass, own)

    await handle(reaction())
    await handle(reply())
    await hass.async_block_till_done()

    (received,) = fired[EVENT_SIGNAL_RECEIVED]
    assert received.data["envelope"]["dataMessage"]["message"] == "c'est fait"
    (replied,) = fired[EVENT_SIGNAL_REPLY]
    assert replied.data["message"] == "c'est fait"
    assert replied.data["target_is_own"] is True
    (reacted,) = fired[EVENT_SIGNAL_REACTION]
    assert reacted.data["emoji"] == "👍"
    assert reacted.data["target_timestamp"] == 1797404400214


async def test_diagnostics(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded)
    text = str(diagnostics)
    assert NUMBER not in text
    assert FRIEND not in text
    assert diagnostics["api"] == {"mode": "json-rpc", "version": "0.102"}
    assert diagnostics["default_recipients"] == 1
    assert diagnostics["listening"] is True
    assert diagnostics["websocket_connected"] is False
