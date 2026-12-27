"""WakeBox Home Assistant integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, PLATFORMS, VERSION
from .coordinator import WakeBoxCoordinator

_SERVICES_REGISTERED_KEY = f"{DOMAIN}_services_registered"


def build_device_info(coordinator: WakeBoxCoordinator) -> DeviceInfo:
    """Return consistent HA DeviceInfo for a WakeBox device."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"wakebox_{coordinator.device_id}")},
        name=coordinator.device_name,
        manufacturer="WakeBox",
        model="WakeBox Android",
        sw_version=coordinator.app_version or VERSION,
    )


def prune_removed_entities(
    hass: HomeAssistant,
    entry_id: str,
    domain: str,
    unique_id_prefixes: tuple[str, ...],
    active_slugs: set[str],
    active_entities: dict[str, Any],
) -> None:
    """Remove entities whose alarm/timer slug no longer exists in WakeBox."""
    for slug in list(active_entities.keys()):
        if slug not in active_slugs:
            entity = active_entities.pop(slug)
            if entity.entity_id:
                hass.async_create_task(entity.async_remove(force_remove=True))

    ent_reg = er.async_get(hass)
    for reg_entry in list(er.async_entries_for_config_entry(ent_reg, entry_id)):
        if reg_entry.domain != domain:
            continue
        for prefix in unique_id_prefixes:
            if reg_entry.unique_id.startswith(prefix):
                slug = reg_entry.unique_id[len(prefix) :]
                if slug not in active_slugs:
                    ent_reg.async_remove(reg_entry.entity_id)
                break


def _resolve_coordinator(hass: HomeAssistant, entry_id: str | None) -> WakeBoxCoordinator:
    entries: dict[str, WakeBoxCoordinator] = hass.data.get(DOMAIN, {})
    if entry_id:
        if entry_id not in entries:
            # Never fall back: the command would reach another phone.
            raise ServiceValidationError(f"No loaded WakeBox entry with ID '{entry_id}'")
        return entries[entry_id]
    if not entries:
        raise ServiceValidationError("No WakeBox device is loaded")
    return next(iter(entries.values()))


_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_AUDIO_MODES = ["ha_remote_fallback", "phone_local", "silent_vibrate"]


def _int_in(low: int, high: int) -> vol.All:
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


def _text(value: Any) -> str:
    return vol.All(cv.string, vol.Strip, vol.Length(min=1))(value)


def _weekday(value: Any) -> str:
    day = cv.string(value).strip().lower()[:3]
    return vol.In(_WEEKDAYS)(day)


_ENTRY = {vol.Optional("entry_id"): cv.string}
_ALARM_TARGET = {
    **_ENTRY,
    vol.Optional("target_slug"): _text,
    vol.Optional("target_alarm_id"): _text,
}

# A value the phone cannot read is rejected here, where the caller can see it.
_SCHEMAS: dict[str, vol.Schema] = {
    "upsert_alarm": vol.Schema(
        {
            **_ALARM_TARGET,
            vol.Optional("label"): _text,
            vol.Optional("hour"): _int_in(0, 23),
            vol.Optional("minute"): _int_in(0, 59),
            vol.Optional("enabled"): cv.boolean,
            vol.Optional("days"): vol.All(cv.ensure_list, [_weekday]),
            vol.Optional("skip_next"): cv.boolean,
            vol.Optional("snooze_minutes"): _int_in(1, 60),
            vol.Optional("escalation_minutes"): _int_in(1, 30),
            vol.Optional("ha_enabled"): cv.boolean,
            vol.Optional("audio_mode"): vol.In(_AUDIO_MODES),
        }
    ),
    "delete_alarm": vol.Schema(_ALARM_TARGET),
    "skip_next": vol.Schema({**_ALARM_TARGET, vol.Optional("skip_next"): cv.boolean}),
    "timer_action": vol.Schema(
        {
            **_ENTRY,
            vol.Optional("action", default="start"): vol.All(
                cv.string, vol.Lower, vol.In(["start", "pause", "cancel", "delete"])
            ),
            vol.Optional("target_slug"): _text,
            vol.Optional("target_timer_id"): _text,
            vol.Optional("label"): _text,
            vol.Optional("duration_s"): _int_in(60, 86340),
        }
    ),
}


async def _async_register_services(hass: HomeAssistant) -> None:
    if hass.data.get(_SERVICES_REGISTERED_KEY):
        return

    async def handle(call: ServiceCall) -> None:
        data = dict(call.data)
        coord = _resolve_coordinator(hass, data.pop("entry_id", None))
        action = call.service
        if action == "timer_action":
            action = f"timer_{data.pop('action')}"
        await coord.async_queue_command({"action": action, **data})

    for service, schema in _SCHEMAS.items():
        hass.services.async_register(DOMAIN, service, handle, schema=schema)
    hass.data[_SERVICES_REGISTERED_KEY] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up WakeBox from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    await _async_register_services(hass)

    coordinator = WakeBoxCoordinator(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = coordinator
    await coordinator.async_start()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a WakeBox config entry."""
    coordinator: WakeBoxCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator:
        await coordinator.async_stop()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
