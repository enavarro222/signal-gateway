"""Signal Gateway actions: send a message (returning its timestamp) and react to one.

The legacy ``notify.<name>`` service cannot return data, so these actions live
in the integration's own domain:

- ``signal_gateway.send_message`` sends a text message and returns the Signal
  timestamp of the sent message, which identifies it later (reactions, quotes).
- ``signal_gateway.send_reaction`` adds or removes an emoji reaction on a
  message identified by its timestamp.
- ``signal_gateway.delete_message`` deletes for everyone a message the
  integration's account sent, identified by its timestamp.
"""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .notify import SignalGatewayNotificationService
from .signal import SignalClient

_LOGGER = logging.getLogger(__name__)

SERVICE_SEND_MESSAGE = "send_message"
SERVICE_SEND_REACTION = "send_reaction"
SERVICE_DELETE_MESSAGE = "delete_message"

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_TARGET = "target"
ATTR_MESSAGE = "message"
ATTR_TEXT_MODE = "text_mode"
ATTR_EMOJI = "emoji"
ATTR_TARGET_TIMESTAMP = "target_timestamp"
ATTR_TARGET_AUTHOR = "target_author"
ATTR_REMOVE = "remove"

SEND_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET): cv.string,
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_TEXT_MODE, default="normal"): vol.In(["normal", "styled"]),
    }
)

SEND_REACTION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET): cv.string,
        vol.Required(ATTR_EMOJI): cv.string,
        vol.Required(ATTR_TARGET_TIMESTAMP): cv.positive_int,
        vol.Optional(ATTR_TARGET_AUTHOR): cv.string,
        vol.Optional(ATTR_REMOVE, default=False): cv.boolean,
    }
)

DELETE_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET): cv.string,
        vol.Required(ATTR_TARGET_TIMESTAMP): cv.positive_int,
    }
)


def _get_client(hass: HomeAssistant, call: ServiceCall) -> SignalClient:
    """Return the client of the config entry targeted by the call.

    ``config_entry_id`` may be omitted when a single entry is loaded.
    """
    entries: dict[str, dict[str, Any]] = hass.data.get(DOMAIN, {})
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)

    if entry_id:
        if entry_id not in entries:
            raise ServiceValidationError(
                f"Signal Gateway entry '{entry_id}' is not loaded"
            )
        return entries[entry_id]["client"]

    if len(entries) != 1:
        raise ServiceValidationError(
            f"{len(entries)} Signal Gateway entries are loaded: "
            f"set {ATTR_CONFIG_ENTRY_ID} to choose one"
        )
    return next(iter(entries.values()))["client"]


def _normalize_target(target: str) -> str:
    """Restore the '+' of a phone number Home Assistant turned into digits."""
    # pylint: disable-next=protected-access
    return SignalGatewayNotificationService._fix_phone_number(target)


def parse_timestamp(result: Any) -> int | None:
    """Extract the sent message timestamp from a /v2/send response.

    Depending on the signal-cli-rest-api mode and version, the response is one
    object or a list with one object per send.

    Examples:
        >>> parse_timestamp({"timestamp": "1795037877123"})
        1795037877123
        >>> parse_timestamp([{"timestamp": "1795040193839"}])
        1795040193839
        >>> parse_timestamp({"timestamp": 1795037877123})
        1795037877123
        >>> parse_timestamp({"success": True, "response": "ok"}) is None
        True
        >>> parse_timestamp({"timestamp": "not a number"}) is None
        True
        >>> parse_timestamp([]) is None
        True
    """
    if isinstance(result, list):
        result = result[0] if result else {}
    try:
        return int(result["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None


async def async_handle_send_message(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Send a message and return its Signal timestamp."""
    client = _get_client(hass, call)
    target = _normalize_target(call.data[ATTR_TARGET])

    try:
        result = await client.send_message(
            target=target,
            message=call.data[ATTR_MESSAGE],
            text_mode=call.data[ATTR_TEXT_MODE],
        )
    except (RuntimeError, aiohttp.ClientError) as err:
        raise HomeAssistantError(
            f"Failed to send Signal message to {target}: {err}"
        ) from err

    timestamp = parse_timestamp(result)
    if timestamp is None:
        _LOGGER.warning("Signal API did not return a message timestamp: %s", result)

    return {"target": target, "timestamp": timestamp}


async def async_handle_send_reaction(hass: HomeAssistant, call: ServiceCall) -> None:
    """Add or remove a reaction on a message identified by its timestamp."""
    client = _get_client(hass, call)
    target = _normalize_target(call.data[ATTR_TARGET])
    # Default author: our own account, i.e. reacting to a message we sent
    author = _normalize_target(call.data.get(ATTR_TARGET_AUTHOR) or client.phone_number)

    try:
        await client.send_reaction(
            recipient=target,
            emoji=call.data[ATTR_EMOJI],
            target_author=author,
            target_timestamp=call.data[ATTR_TARGET_TIMESTAMP],
            remove=call.data[ATTR_REMOVE],
        )
    except (RuntimeError, aiohttp.ClientError) as err:
        raise HomeAssistantError(
            f"Failed to send Signal reaction in {target}: {err}"
        ) from err


async def async_handle_delete_message(hass: HomeAssistant, call: ServiceCall) -> None:
    """Delete for everyone a message we sent, identified by its timestamp."""
    client = _get_client(hass, call)
    target = _normalize_target(call.data[ATTR_TARGET])

    try:
        await client.delete_message(
            recipient=target,
            target_timestamp=call.data[ATTR_TARGET_TIMESTAMP],
        )
    except (RuntimeError, aiohttp.ClientError) as err:
        raise HomeAssistantError(
            f"Failed to delete Signal message in {target}: {err}"
        ) from err


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the Signal Gateway actions."""

    async def _send_message(call: ServiceCall) -> ServiceResponse:
        return await async_handle_send_message(hass, call)

    async def _send_reaction(call: ServiceCall) -> None:
        await async_handle_send_reaction(hass, call)

    async def _delete_message(call: ServiceCall) -> None:
        await async_handle_delete_message(hass, call)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        _send_message,
        schema=SEND_MESSAGE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_REACTION,
        _send_reaction,
        schema=SEND_REACTION_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_MESSAGE,
        _delete_message,
        schema=DELETE_MESSAGE_SCHEMA,
    )
