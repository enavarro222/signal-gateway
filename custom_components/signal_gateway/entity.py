"""Base entity of the Signal Gateway integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .models import SignalConfigEntry


class SignalEntity(Entity):
    """An entity of a Signal account; each account is a service device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SignalConfigEntry, key: str) -> None:
        """Initialize."""
        self._entry = entry
        self._client = entry.runtime_data.client
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Signal",
            model="signal-cli-rest-api",
            sw_version=entry.runtime_data.about.get("version"),
            configuration_url=self._client.api_url,
            entry_type=DeviceEntryType.SERVICE,
        )
