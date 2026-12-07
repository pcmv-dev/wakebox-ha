"""Sensor platform for WakeBox."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import build_device_info, prune_removed_entities
from .const import DOMAIN
from .coordinator import WakeBoxCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coord: WakeBoxCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            WakeBoxStateSensor(coord),
            WakeBoxNextAlarmSensor(coord),
            WakeBoxSnoozeUntilSensor(coord),
            WakeBoxAudioSourceSensor(coord),
            WakeBoxSnoozeCountSensor(coord),
            WakeBoxActiveAlarmSensor(coord),
            WakeBoxLastHeartbeatSensor(coord),
            WakeBoxPendingCommandsSensor(coord),
        ]
    )

    active_alarms: dict[str, WakeBoxExposedAlarmSensor] = {}
    active_timers: dict[str, WakeBoxExposedTimerSensor] = {}

    @callback
    def _sync_dynamic_sensors() -> None:
        if coord.has_state:
            prune_removed_entities(
                hass,
                entry.entry_id,
                "sensor",
                (f"{entry.entry_id}_alarm_next_",),
                set(coord.exposed_alarms.keys()),
                active_alarms,
            )
            prune_removed_entities(
                hass,
                entry.entry_id,
                "sensor",
                (f"{entry.entry_id}_timer_",),
                set(coord.exposed_timers.keys()),
                active_timers,
            )
        new_entities: list[SensorEntity] = []
        for slug in list(coord.exposed_alarms.keys()):
            if slug not in active_alarms:
                ent = WakeBoxExposedAlarmSensor(coord, slug)
                active_alarms[slug] = ent
                new_entities.append(ent)
        for slug in list(coord.exposed_timers.keys()):
            if slug not in active_timers:
                ent = WakeBoxExposedTimerSensor(coord, slug)
                active_timers[slug] = ent
                new_entities.append(ent)
        if new_entities:
            async_add_entities(new_entities)

    _sync_dynamic_sensors()
    entry.async_on_unload(coord.add_entity_list_listener(_sync_dynamic_sensors))


class _BaseWakeBoxSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        self._coord = coord
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class WakeBoxStateSensor(_BaseWakeBoxSensor):
    _attr_name = "State"
    _attr_icon = "mdi:state-machine"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["idle", "ringing", "snoozed", "escalating", "fallback_ringing"]

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_state"

    @property
    def native_value(self) -> str:
        return self._coord.state


class WakeBoxNextAlarmSensor(_BaseWakeBoxSensor):
    _attr_name = "Next alarm"
    _attr_icon = "mdi:alarm"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_next_alarm"

    @property
    def native_value(self) -> datetime | None:
        return self._coord.next_alarm

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "alarm_id": self._coord.next_alarm_id,
            "label": self._coord.next_alarm_label,
            "ha_enabled": self._coord.next_alarm_ha_enabled,
        }


class WakeBoxSnoozeUntilSensor(_BaseWakeBoxSensor):
    _attr_name = "Snooze until"
    _attr_icon = "mdi:alarm-snooze"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_snooze_until"

    @property
    def native_value(self) -> datetime | None:
        return self._coord.snooze_until


class WakeBoxAudioSourceSensor(_BaseWakeBoxSensor):
    _attr_name = "Audio source"
    _attr_icon = "mdi:speaker-wireless"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["none", "ha_remote", "phone_local", "both"]

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_audio_source"

    @property
    def native_value(self) -> str:
        return self._coord.audio_source


class WakeBoxSnoozeCountSensor(_BaseWakeBoxSensor):
    _attr_name = "Snooze count"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_snooze_count"

    @property
    def native_value(self) -> int:
        return self._coord.snooze_count


class WakeBoxActiveAlarmSensor(_BaseWakeBoxSensor):
    _attr_name = "Active alarm"
    _attr_icon = "mdi:label-outline"

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_active_alarm"

    @property
    def native_value(self) -> str:
        return self._coord.active_alarm_label or "none"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "active_alarm_id": self._coord.active_alarm_id,
            "active_event_id": self._coord.active_event_id,
            "active_kind": self._coord.active_kind,
        }


class WakeBoxLastHeartbeatSensor(_BaseWakeBoxSensor):
    _attr_name = "Last heartbeat"
    _attr_icon = "mdi:heart-pulse"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_last_heartbeat"

    @property
    def native_value(self) -> datetime | None:
        return self._coord.last_heartbeat

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "battery_pct": self._coord.battery_pct,
            "is_charging": self._coord.is_charging,
            "network_type": self._coord.network_type,
            "app_version": self._coord.app_version,
            "scheduled_count": self._coord.scheduled_count,
        }


class WakeBoxPendingCommandsSensor(_BaseWakeBoxSensor):
    _attr_name = "Pending commands"
    _attr_icon = "mdi:tray-arrow-down"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.entry.entry_id}_pending_commands"

    @property
    def native_value(self) -> int:
        return len(self._coord.pending_commands)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"commands": list(self._coord.pending_commands)}


class WakeBoxExposedAlarmSensor(_BaseWakeBoxSensor):
    _attr_icon = "mdi:alarm-check"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coord: WakeBoxCoordinator, slug: str) -> None:
        super().__init__(coord)
        self._slug = slug
        self._attr_unique_id = f"{coord.entry.entry_id}_alarm_next_{slug}"

    @property
    def available(self) -> bool:
        return self._slug in self._coord.exposed_alarms

    @property
    def name(self) -> str:
        rec = self._coord.exposed_alarms.get(self._slug)
        return f"Next alarm ({rec.label or self._slug})" if rec else f"Next alarm ({self._slug})"

    @property
    def native_value(self) -> datetime | None:
        rec = self._coord.exposed_alarms.get(self._slug)
        return rec.next_trigger if rec else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._coord.exposed_alarms.get(self._slug)
        if not rec:
            return {}
        return {
            "alarm_id": rec.alarm_id,
            "label": rec.label,
            "hour": rec.hour,
            "minute": rec.minute,
            "enabled": rec.enabled,
            "skipped": rec.skipped,
            "ha_enabled": rec.ha_enabled,
            "audio_mode": rec.audio_mode,
            "days": rec.days,
            "snooze_minutes": rec.snooze_minutes,
            "escalation_minutes": rec.escalation_minutes,
        }


class WakeBoxExposedTimerSensor(_BaseWakeBoxSensor):
    _attr_icon = "mdi:timer-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coord: WakeBoxCoordinator, slug: str) -> None:
        super().__init__(coord)
        self._slug = slug
        self._attr_unique_id = f"{coord.entry.entry_id}_timer_{slug}"

    @property
    def available(self) -> bool:
        return self._slug in self._coord.exposed_timers

    @property
    def name(self) -> str:
        rec = self._coord.exposed_timers.get(self._slug)
        return f"Timer ({rec.label or self._slug})" if rec else f"Timer ({self._slug})"

    @property
    def native_value(self) -> datetime | None:
        rec = self._coord.exposed_timers.get(self._slug)
        return rec.ends_at if rec else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._coord.exposed_timers.get(self._slug)
        if not rec:
            return {}
        return {
            "timer_id": rec.timer_id,
            "label": rec.label,
            "status": rec.status,
            "duration_s": rec.duration_s,
            "remaining_s": rec.remaining_s,
            "ha_enabled": rec.ha_enabled,
            "audio_mode": rec.audio_mode,
        }
