"""Connectivity of the reception of Signal messages."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import SignalEntity
from .models import SignalConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SignalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the reception sensor when messages are received."""
    if entry.runtime_data.listening:
        async_add_entities([SignalReceptionSensor(entry)])


class SignalReceptionSensor(SignalEntity, BinarySensorEntity):
    """On while the WebSocket that receives messages is connected."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: SignalConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "reception")

    @property
    def is_on(self) -> bool:
        """Return whether messages are being received."""
        return self._client.listening

    async def async_added_to_hass(self) -> None:
        """Follow the connection state of the listener."""
        await super().async_added_to_hass()
        self._client.set_state_handler(self._on_state)
        self.async_on_remove(lambda: self._client.set_state_handler(None))

    @callback
    def _on_state(self, connected: bool) -> None:
        self.async_write_ha_state()
