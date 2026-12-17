"""Config flow for the Signal Gateway integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio as vol

from .const import (
    CONF_PHONE_NUMBER,
    CONF_RECIPIENTS,
    CONF_SIGNAL_CLI_REST_API_URL,
    CONF_WEBSOCKET_ENABLED,
    DEFAULT_WEBSOCKET_ENABLED,
    DOMAIN,
)
from .models import SignalConfigEntry
from .signal import SignalApiError, SignalClient, SignalConnectionError
from .util import normalize_target

_LOGGER = logging.getLogger(__name__)

DOCS_URL = "https://github.com/bbernhard/signal-cli-rest-api"


def _connection_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SIGNAL_CLI_REST_API_URL,
                default=defaults.get(CONF_SIGNAL_CLI_REST_API_URL, vol.UNDEFINED),
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            vol.Required(
                CONF_PHONE_NUMBER,
                default=defaults.get(CONF_PHONE_NUMBER, vol.UNDEFINED),
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEL)),
        }
    )


async def _validate_connection(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Check the API and the account; return the cleaned data and the errors."""
    data = {
        CONF_SIGNAL_CLI_REST_API_URL: user_input[CONF_SIGNAL_CLI_REST_API_URL]
        .strip()
        .rstrip("/"),
        CONF_PHONE_NUMBER: normalize_target(user_input[CONF_PHONE_NUMBER]),
    }
    if not data[CONF_SIGNAL_CLI_REST_API_URL].startswith(("http://", "https://")):
        return data, {CONF_SIGNAL_CLI_REST_API_URL: "invalid_url"}
    client = SignalClient(
        data[CONF_SIGNAL_CLI_REST_API_URL],
        data[CONF_PHONE_NUMBER],
        async_get_clientsession(hass),
    )
    try:
        await client.get_about()
        accounts = await client.get_accounts()
    except SignalConnectionError:
        return data, {"base": "cannot_connect"}
    except SignalApiError:
        return data, {"base": "invalid_api"}
    except Exception:
        _LOGGER.exception("Unexpected error while checking the Signal API")
        return data, {"base": "unknown"}
    if data[CONF_PHONE_NUMBER] not in accounts:
        return data, {CONF_PHONE_NUMBER: "account_not_registered"}
    return data, {}


class SignalGatewayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Signal Gateway."""

    VERSION = 2
    MINOR_VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: SignalConfigEntry,
    ) -> SignalGatewayOptionsFlow:
        """Return the options flow."""
        return SignalGatewayOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the API and the account, and check them."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _validate_connection(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(data[CONF_PHONE_NUMBER])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Signal {data[CONF_PHONE_NUMBER]}",
                    data=data,
                    options={
                        CONF_WEBSOCKET_ENABLED: DEFAULT_WEBSOCKET_ENABLED,
                        CONF_RECIPIENTS: "",
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_connection_schema(user_input or {}),
            errors=errors,
            description_placeholders={"docs_url": DOCS_URL},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the API URL (the account stays the same)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _validate_connection(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(data[CONF_PHONE_NUMBER])
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(user_input or dict(entry.data)),
            errors=errors,
        )


class SignalGatewayOptionsFlow(OptionsFlowWithReload):
    """Options: reception of messages and default recipients."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_WEBSOCKET_ENABLED,
                        default=options.get(
                            CONF_WEBSOCKET_ENABLED, DEFAULT_WEBSOCKET_ENABLED
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_RECIPIENTS,
                        description={
                            "suggested_value": options.get(CONF_RECIPIENTS, "")
                        },
                    ): TextSelector(TextSelectorConfig(multiline=True)),
                }
            ),
        )
