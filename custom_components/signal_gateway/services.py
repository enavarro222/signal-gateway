"""Signal Gateway actions.

- ``signal_gateway.send_message`` sends a message, with a title and
  attachments if wanted, to its targets or to the default recipients, and
  returns the Signal timestamp of each sent message, which identifies it later
  (reactions, quotes, deletion).
- ``signal_gateway.send_reaction`` adds or removes an emoji reaction on a
  message identified by its timestamp.
- ``signal_gateway.delete_message`` deletes for everyone a message the
  integration's account sent, identified by its timestamp.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
import probatio as vol

from .attachments import async_load_attachments
from .const import DOMAIN
from .models import SignalConfigEntry
from .signal import SignalError
from .util import normalize_target

SERVICE_SEND_MESSAGE = "send_message"
SERVICE_SEND_REACTION = "send_reaction"
SERVICE_DELETE_MESSAGE = "delete_message"

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_TARGET = "target"
ATTR_MESSAGE = "message"
ATTR_TITLE = "title"
ATTR_ATTACHMENTS = "attachments"
ATTR_URLS = "urls"
ATTR_VERIFY_SSL = "verify_ssl"
ATTR_TEXT_MODE = "text_mode"
ATTR_EMOJI = "emoji"
ATTR_TARGET_TIMESTAMP = "target_timestamp"
ATTR_TARGET_AUTHOR = "target_author"
ATTR_REMOVE = "remove"

TEXT_MODES = ["normal", "styled"]

# Templates may render a phone number as an int: coerce, then normalize.
_TARGET = vol.All(vol.Coerce(str), vol.Length(min=1))

SEND_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_TARGET): vol.All(cv.ensure_list, [_TARGET]),
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_TITLE): cv.string,
        vol.Optional(ATTR_ATTACHMENTS, default=list): vol.All(
            cv.ensure_list, [cv.string]
        ),
        vol.Optional(ATTR_URLS, default=list): vol.All(cv.ensure_list, [cv.url]),
        vol.Optional(ATTR_VERIFY_SSL, default=True): cv.boolean,
        vol.Optional(ATTR_TEXT_MODE, default="normal"): vol.In(TEXT_MODES),
    }
)

SEND_REACTION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET): _TARGET,
        vol.Required(ATTR_EMOJI): cv.string,
        vol.Required(ATTR_TARGET_TIMESTAMP): cv.positive_int,
        vol.Optional(ATTR_TARGET_AUTHOR): _TARGET,
        vol.Optional(ATTR_REMOVE, default=False): cv.boolean,
    }
)

DELETE_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET): _TARGET,
        vol.Required(ATTR_TARGET_TIMESTAMP): cv.positive_int,
    }
)


def _validation_error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _get_entry(hass: HomeAssistant, call: ServiceCall) -> SignalConfigEntry:
    """Return the loaded entry the call targets.

    ``config_entry_id`` may be omitted when a single entry is loaded.
    """
    if entry_id := call.data.get(ATTR_CONFIG_ENTRY_ID):
        entry: SignalConfigEntry | None = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise _validation_error("entry_not_found", entry_id=entry_id)
        if entry.state is not ConfigEntryState.LOADED:
            raise _validation_error("entry_not_loaded", title=entry.title)
        return entry
    loaded: list[SignalConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if len(loaded) != 1:
        raise _validation_error("choose_entry", count=str(len(loaded)))
    return loaded[0]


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
        >>> parse_timestamp({"response": "ok"}) is None
        True
        >>> parse_timestamp({"timestamp": "not a number"}) is None
        True
        >>> parse_timestamp([]) is None
        True
        >>> parse_timestamp(None) is None
        True

    """
    if isinstance(result, list):
        result = result[0] if result else {}
    try:
        return int(result["timestamp"])
    except KeyError, TypeError, ValueError:
        return None


async def async_send(
    entry: SignalConfigEntry,
    targets: list[str],
    message: str,
    attachments: list[str] | None = None,
    text_mode: str = "normal",
) -> list[dict[str, Any]]:
    """Send a message to each target; return their targets and timestamps.

    Every target is tried, then the failures, if any, are raised together.

    Raises:
        HomeAssistantError: The message could not be sent to some targets

    """
    client = entry.runtime_data.client
    sent: list[dict[str, Any]] = []
    failed: list[tuple[str, SignalError]] = []
    for target in targets:
        try:
            result = await client.send_message(
                target=target,
                message=message,
                base64_attachments=attachments or None,
                text_mode=text_mode,
            )
        except SignalError as err:
            failed.append((target, err))
            continue
        sent.append({"target": target, "timestamp": parse_timestamp(result)})
    if failed:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="send_failed",
            translation_placeholders={
                "targets": ", ".join(target for target, _ in failed),
                "error": str(failed[0][1]),
            },
        ) from failed[0][1]
    return sent


async def _async_send_message(call: ServiceCall) -> ServiceResponse:
    """Send a message; return the Signal timestamp of each sent message."""
    entry = _get_entry(call.hass, call)
    targets = [normalize_target(target) for target in call.data.get(ATTR_TARGET, [])]
    if not targets:
        targets = entry.runtime_data.default_recipients
    if not targets:
        raise _validation_error("no_target", title=entry.title)
    message: str = call.data[ATTR_MESSAGE]
    if title := call.data.get(ATTR_TITLE):
        message = f"{title}\n{message}"
    attachments = await async_load_attachments(
        call.hass,
        call.data[ATTR_ATTACHMENTS],
        call.data[ATTR_URLS],
        call.data[ATTR_VERIFY_SSL],
    )
    sent = await async_send(
        entry, targets, message, attachments, call.data[ATTR_TEXT_MODE]
    )
    # target and timestamp of the first message: the usual single-target case.
    return {**sent[0], "messages": sent}


async def _async_send_reaction(call: ServiceCall) -> None:
    """Add or remove a reaction on a message identified by its timestamp."""
    client = _get_entry(call.hass, call).runtime_data.client
    target = normalize_target(call.data[ATTR_TARGET])
    # Default author: our own account, i.e. reacting to a message we sent
    author = normalize_target(call.data.get(ATTR_TARGET_AUTHOR) or client.phone_number)
    try:
        await client.send_reaction(
            recipient=target,
            emoji=call.data[ATTR_EMOJI],
            target_author=author,
            target_timestamp=call.data[ATTR_TARGET_TIMESTAMP],
            remove=call.data[ATTR_REMOVE],
        )
    except SignalError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="reaction_failed",
            translation_placeholders={"target": target, "error": str(err)},
        ) from err


async def _async_delete_message(call: ServiceCall) -> None:
    """Delete for everyone a message we sent, identified by its timestamp."""
    client = _get_entry(call.hass, call).runtime_data.client
    target = normalize_target(call.data[ATTR_TARGET])
    try:
        await client.delete_message(
            recipient=target, target_timestamp=call.data[ATTR_TARGET_TIMESTAMP]
        )
    except SignalError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="delete_failed",
            translation_placeholders={"target": target, "error": str(err)},
        ) from err


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the Signal Gateway actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        _async_send_message,
        schema=SEND_MESSAGE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_REACTION,
        _async_send_reaction,
        schema=SEND_REACTION_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_MESSAGE,
        _async_delete_message,
        schema=DELETE_MESSAGE_SCHEMA,
    )
