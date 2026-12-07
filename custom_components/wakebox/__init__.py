"""WakeBox Home Assistant integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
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


def _resolve_coordinator(hass: HomeAssistant, entry_id: str | None) -> WakeBoxCoordinator | None:
    entries: dict[str, WakeBoxCoordinator] = hass.data.get(DOMAIN, {})
    if entry_id and entry_id in entries:
        return entries[entry_id]
    return next(iter(entries.values()), None)


async def _async_register_services(hass: HomeAssistant) -> None:
    if hass.data.get(_SERVICES_REGISTERED_KEY):
        return

    async def handle_upsert_alarm(call: ServiceCall) -> None:
        coord = _resolve_coordinator(hass, call.data.get("entry_id"))
        if not coord:
            return
        cmd: dict[str, Any] = {"action": "upsert_alarm"}
        for key in (
            "target_slug",
            "target_alarm_id",
            "label",
            "hour",
            "minute",
            "enabled",
            "days",
            "skip_next",
            "snooze_minutes",
            "escalation_minutes",
            "ha_enabled",
            "audio_mode",
        ):
            if key in call.data:
                cmd[key] = call.data[key]
        await coord.async_queue_command(cmd)

    async def handle_delete_alarm(call: ServiceCall) -> None:
        coord = _resolve_coordinator(hass, call.data.get("entry_id"))
        if not coord:
            return
        cmd: dict[str, Any] = {"action": "delete_alarm"}
        for key in ("target_slug", "target_alarm_id"):
            if key in call.data:
                cmd[key] = call.data[key]
        await coord.async_queue_command(cmd)

    async def handle_skip_next(call: ServiceCall) -> None:
        coord = _resolve_coordinator(hass, call.data.get("entry_id"))
        if not coord:
            return
        cmd: dict[str, Any] = {"action": "skip_next"}
        for key in ("target_slug", "target_alarm_id", "skip_next"):
            if key in call.data:
                cmd[key] = call.data[key]
        await coord.async_queue_command(cmd)

    async def handle_timer_action(call: ServiceCall) -> None:
        coord = _resolve_coordinator(hass, call.data.get("entry_id"))
        if not coord:
            return
        action = str(call.data.get("action") or "start").lower()
        cmd: dict[str, Any] = {"action": f"timer_{action}"}
        for key in ("target_slug", "target_timer_id", "label", "duration_s"):
            if key in call.data:
                cmd[key] = call.data[key]
        await coord.async_queue_command(cmd)

    hass.services.async_register(DOMAIN, "upsert_alarm", handle_upsert_alarm)
    hass.services.async_register(DOMAIN, "delete_alarm", handle_delete_alarm)
    hass.services.async_register(DOMAIN, "skip_next", handle_skip_next)
    hass.services.async_register(DOMAIN, "timer_action", handle_timer_action)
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
