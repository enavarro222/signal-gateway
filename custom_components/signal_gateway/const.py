"""Constants for the Signal Gateway integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "signal_gateway"

EVENT_SIGNAL_RECEIVED: Final = "signal_received"
EVENT_SIGNAL_REACTION: Final = "signal_gateway_reaction"
EVENT_SIGNAL_REPLY: Final = "signal_gateway_reply"

# Config entry data
CONF_SIGNAL_CLI_REST_API_URL: Final = "signal_cli_rest_api_url"
CONF_PHONE_NUMBER: Final = "phone_number"
# Config entry options
CONF_WEBSOCKET_ENABLED: Final = "websocket_enabled"
CONF_RECIPIENTS: Final = "recipients"

DEFAULT_WEBSOCKET_ENABLED: Final = True

# signal-cli-rest-api mode needed to receive messages over the WebSocket
MODE_JSON_RPC: Final = "json-rpc"

ISSUE_WEBSOCKET_MODE: Final = "websocket_needs_json_rpc"

MAX_ATTACHMENT_SIZE: Final = 50 * 1024 * 1024  # bytes
