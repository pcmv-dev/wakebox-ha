"""Time platform for WakeBox (per-alarm time pickers)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import build_device_info
from .const import DOMAIN
from .coordinator import WakeBoxCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coord: WakeBoxCoordinator = hass.data[DOMAIN][entry.entry_id]
    known_slugs: set[str] = set()

    @callback
    def _sync_times() -> None:
        new_entities: list[TimeEntity] = []
        for slug in list(coord.exposed_alarms.keys()):
            if slug not in known_slugs:
                known_slugs.add(slug)
                new_entities.append(WakeBoxAlarmTime(coord, slug))
        if new_entities:
            async_add_entities(new_entities)

    _sync_times()
    entry.async_on_unload(coord.add_entity_list_listener(_sync_times))


class WakeBoxAlarmTime(TimeEntity):
    """Bidirectional time entity synced to an exposed WakeBox alarm."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:clock-edit-outline"

    def __init__(self, coord: WakeBoxCoordinator, slug: str) -> None:
        self._coord = coord
        self._slug = slug
        self._attr_unique_id = f"{coord.entry.entry_id}_alarm_time_{slug}"
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._slug in self._coord.exposed_alarms

    @property
    def name(self) -> str:
        rec = self._coord.exposed_alarms.get(self._slug)
        return f"Alarm time ({rec.label or self._slug})" if rec else f"Alarm time ({self._slug})"

    @property
    def native_value(self) -> time | None:
        rec = self._coord.exposed_alarms.get(self._slug)
        return time(rec.hour, rec.minute) if rec else None

    async def async_set_value(self, value: time) -> None:
        await self._coord.async_queue_command(
            {
                "action": "upsert_alarm",
                "target_slug": self._slug,
                "hour": value.hour,
                "minute": value.minute,
            }
        )
