"""Config flow for WakeBox."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_DEVICE_ID, CONF_DEVICE_NAME, CONF_TOPIC_PREFIX, DEFAULT_TOPIC_PREFIX, DOMAIN


def normalize_device_id(raw: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", raw.strip().lower()).strip("_")


class WakeBoxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for WakeBox."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            device_id = normalize_device_id(str(user_input.get(CONF_DEVICE_ID, "")))
            if not device_id:
                errors[CONF_DEVICE_ID] = "invalid_device_id"
            else:
                device_name = str(user_input.get(CONF_DEVICE_NAME, "")).strip() or f"WakeBox ({device_id})"
                topic_prefix = str(user_input.get(CONF_TOPIC_PREFIX, DEFAULT_TOPIC_PREFIX)).strip().strip("/") or DEFAULT_TOPIC_PREFIX
                await self.async_set_unique_id(f"{topic_prefix}_{device_id}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=device_name,
                    data={
                        CONF_DEVICE_ID: device_id,
                        CONF_DEVICE_NAME: device_name,
                        CONF_TOPIC_PREFIX: topic_prefix,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID, default="phone"): str,
                vol.Optional(CONF_DEVICE_NAME, default="WakeBox"): str,
                vol.Optional(CONF_TOPIC_PREFIX, default=DEFAULT_TOPIC_PREFIX): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
