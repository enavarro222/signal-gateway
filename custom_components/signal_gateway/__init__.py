"""The Signal Gateway integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import logging
from typing import Any

from homeassistant.const import CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_PHONE_NUMBER,
    CONF_RECIPIENTS,
    CONF_SIGNAL_CLI_REST_API_URL,
    CONF_WEBSOCKET_ENABLED,
    DEFAULT_WEBSOCKET_ENABLED,
    DOMAIN,
    EVENT_SIGNAL_REACTION,
    EVENT_SIGNAL_RECEIVED,
    EVENT_SIGNAL_REPLY,
    ISSUE_WEBSOCKET_MODE,
    MODE_JSON_RPC,
)
from .models import SignalConfigEntry, SignalRuntimeData
from .services import async_setup_services
from .signal import SignalApiError, SignalClient, SignalConnectionError
from .signal.envelope import is_text_message, parse_reaction, parse_reply
from .util import parse_recipients

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.NOTIFY]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration actions (once, whatever the number of entries)."""
    async_setup_services(hass)
    return True


def _make_message_handler(
    hass: HomeAssistant, phone_number: str
) -> Callable[[dict[str, Any]], Awaitable[None]]:
    """Return the handler firing the events of each incoming envelope."""
    # The account's identities: its number, plus its UUID once seen.
    own_ids: set[str] = {phone_number}

    async def _handle_message(data: dict[str, Any]) -> None:
        # Text messages, quoted replies included: raw envelope, as before.
        if is_text_message(data):
            hass.bus.async_fire(EVENT_SIGNAL_RECEIVED, data)
        if (reply := parse_reply(data, own_ids)) is not None:
            hass.bus.async_fire(EVENT_SIGNAL_REPLY, reply)
        if (reaction := parse_reaction(data, own_ids)) is not None:
            hass.bus.async_fire(EVENT_SIGNAL_REACTION, reaction)

    return _handle_message


def _issue_id(entry: SignalConfigEntry) -> str:
    return f"{ISSUE_WEBSOCKET_MODE}_{entry.entry_id}"


def _can_listen(
    hass: HomeAssistant, entry: SignalConfigEntry, about: dict[str, Any]
) -> bool:
    """Tell whether to receive messages, raising a repair issue if impossible.

    Receiving over the WebSocket needs signal-cli-rest-api in json-rpc mode.
    """
    if not entry.options.get(CONF_WEBSOCKET_ENABLED, DEFAULT_WEBSOCKET_ENABLED):
        ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
        return False
    mode = about.get("mode")
    if mode is not None and mode != MODE_JSON_RPC:
        ir.async_create_issue(
            hass,
            DOMAIN,
            _issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_WEBSOCKET_MODE,
            translation_placeholders={"title": entry.title, "mode": str(mode)},
            learn_more_url="https://github.com/bbernhard/signal-cli-rest-api#execution-modes",
        )
        return False
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SignalConfigEntry) -> bool:
    """Set up Signal Gateway from a config entry."""
    api_url: str = entry.data[CONF_SIGNAL_CLI_REST_API_URL]
    phone_number: str = entry.data[CONF_PHONE_NUMBER]
    client = SignalClient(api_url, phone_number, async_get_clientsession(hass))

    try:
        about = await client.get_about()
        accounts = await client.get_accounts()
    except SignalConnectionError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"url": api_url},
        ) from err
    except SignalApiError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="api_error",
            translation_placeholders={"error": str(err)},
        ) from err
    if phone_number not in accounts:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="account_not_registered",
            translation_placeholders={"phone_number": phone_number},
        )

    listening = _can_listen(hass, entry, about)
    entry.runtime_data = SignalRuntimeData(
        client=client,
        about=about,
        default_recipients=parse_recipients(entry.options.get(CONF_RECIPIENTS, "")),
        listening=listening,
    )
    if listening:
        client.set_message_handler(_make_message_handler(hass, phone_number))
        await client.start_listening()
        entry.async_on_unload(client.stop_listening)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SignalConfigEntry) -> bool:
    """Unload a config entry (the listener stops with the unload callbacks)."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SignalConfigEntry) -> None:
    """Remove the repair issue of a removed entry."""
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))


async def async_migrate_entry(hass: HomeAssistant, entry: SignalConfigEntry) -> bool:
    """Migrate an old entry.

    Version 1 kept everything in data, with a name used for the removed
    ``notify.<name>`` action. Version 2 keeps the connection in data, the
    rest in options, and the phone number as unique id.
    """
    if entry.version > 2:
        return False
    if entry.version == 1:
        data = dict(entry.data)
        data.pop(CONF_NAME, None)
        options = {
            CONF_WEBSOCKET_ENABLED: data.pop(
                CONF_WEBSOCKET_ENABLED, DEFAULT_WEBSOCKET_ENABLED
            ),
            CONF_RECIPIENTS: data.pop(CONF_RECIPIENTS, ""),
            **entry.options,
        }
        unique_id = entry.unique_id
        phone_number = data.get(CONF_PHONE_NUMBER)
        if unique_id is None and phone_number:
            taken = {
                other.unique_id
                for other in hass.config_entries.async_entries(DOMAIN)
                if other.entry_id != entry.entry_id
            }
            if phone_number not in taken:
                unique_id = phone_number
        hass.config_entries.async_update_entry(
            entry,
            data=data,
            options=options,
            unique_id=unique_id,
            version=2,
            minor_version=1,
        )
        _LOGGER.info("Migrated Signal Gateway entry %s to version 2", entry.title)
    return True
