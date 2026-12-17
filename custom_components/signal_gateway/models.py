"""Runtime data of a Signal Gateway config entry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry

from .signal import SignalClient


@dataclass(slots=True)
class SignalRuntimeData:
    """What a loaded entry keeps: its client and what setup learnt."""

    client: SignalClient
    # Answer of /v1/about at setup: API version and mode.
    about: dict[str, Any]
    default_recipients: list[str]
    # Whether incoming messages are received (WebSocket enabled and possible).
    listening: bool


type SignalConfigEntry = ConfigEntry[SignalRuntimeData]
