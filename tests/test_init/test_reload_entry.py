"""Tests for async_reload_entry function."""

import pytest
from unittest.mock import AsyncMock, MagicMock
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.signal_gateway import async_reload_entry


@pytest.mark.asyncio
async def test_reload_entry():
    """Reload goes through HA, which runs the unload callbacks (update listener)."""
    mock_hass = MagicMock(spec=HomeAssistant)
    mock_hass.config_entries = MagicMock()
    mock_hass.config_entries.async_reload = AsyncMock(return_value=True)
    mock_entry = MagicMock(spec=ConfigEntry)
    mock_entry.entry_id = "test_entry_id"

    await async_reload_entry(mock_hass, mock_entry)

    mock_hass.config_entries.async_reload.assert_awaited_once_with("test_entry_id")
