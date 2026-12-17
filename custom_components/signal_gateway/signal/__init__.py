"""signal-cli-rest-api client."""

from __future__ import annotations

from .client import SignalClient
from .exceptions import SignalApiError, SignalConnectionError, SignalError
from .http_client import SignalHTTPClient
from .websocket_listener import SignalWebSocketListener

__all__ = [
    "SignalApiError",
    "SignalClient",
    "SignalConnectionError",
    "SignalError",
    "SignalHTTPClient",
    "SignalWebSocketListener",
]
