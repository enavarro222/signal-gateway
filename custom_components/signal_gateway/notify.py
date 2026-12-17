"""Notify entity: send to the default recipients of the entry."""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity
from homeassistant.components.notify.const import NotifyEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import SignalEntity
from .models import SignalConfigEntry
from .services import async_send

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SignalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the notify entity when default recipients are configured."""
    if entry.runtime_data.default_recipients:
        async_add_entities([SignalNotifyEntity(entry)])


class SignalNotifyEntity(SignalEntity, NotifyEntity):
    """Send a message to the default recipients (``notify.send_message``)."""

    _attr_supported_features = NotifyEntityFeature.TITLE
    # The main feature of the device: the entity takes the device's name.
    _attr_name = None

    def __init__(self, entry: SignalConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "default_recipients")

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Send a message to the default recipients."""
        if title:
            message = f"{title}\n{message}"
        await async_send(
            self._entry, self._entry.runtime_data.default_recipients, message
        )
