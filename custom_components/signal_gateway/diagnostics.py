"""Diagnostics of a Signal Gateway entry."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_PHONE_NUMBER, CONF_RECIPIENTS
from .models import SignalConfigEntry

TO_REDACT = {CONF_PHONE_NUMBER, CONF_RECIPIENTS, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SignalConfigEntry
) -> dict[str, Any]:
    """Return the diagnostics of an entry, without phone numbers."""
    runtime = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "api": runtime.about,
        "default_recipients": len(runtime.default_recipients),
        "listening": runtime.listening,
        "websocket_connected": runtime.client.listening,
        "websocket_failed_attempts": runtime.client.listener_retry_count,
    }
