"""Switch platform for WakeBox (per-alarm enable/disable switches)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import build_device_info, prune_removed_entities
from .const import DOMAIN
from .coordinator import WakeBoxCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coord: WakeBoxCoordinator = hass.data[DOMAIN][entry.entry_id]
    active_entities: dict[str, WakeBoxAlarmSwitch] = {}

    @callback
    def _sync_switches() -> None:
        if coord.has_state:
            prune_removed_entities(
                hass,
                entry.entry_id,
                "switch",
                (f"{entry.entry_id}_alarm_sw_",),
                set(coord.exposed_alarms.keys()),
                active_entities,
            )
        new_entities: list[SwitchEntity] = []
        for slug in list(coord.exposed_alarms.keys()):
            if slug not in active_entities:
                ent = WakeBoxAlarmSwitch(coord, slug)
                active_entities[slug] = ent
                new_entities.append(ent)
        if new_entities:
            async_add_entities(new_entities)

    _sync_switches()
    entry.async_on_unload(coord.add_entity_list_listener(_sync_switches))


class WakeBoxAlarmSwitch(SwitchEntity):
    """Bidirectional switch synced to an exposed WakeBox alarm."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:alarm"

    def __init__(self, coord: WakeBoxCoordinator, slug: str) -> None:
        self._coord = coord
        self._slug = slug
        self._attr_unique_id = f"{coord.entry.entry_id}_alarm_sw_{slug}"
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
        return f"Alarm ({rec.label or self._slug})" if rec else f"Alarm ({self._slug})"

    @property
    def is_on(self) -> bool:
        rec = self._coord.exposed_alarms.get(self._slug)
        return bool(rec and rec.enabled)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._coord.async_queue_command(
            {"action": "toggle_alarm", "target_slug": self._slug, "enabled": True}
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._coord.async_queue_command(
            {"action": "toggle_alarm", "target_slug": self._slug, "enabled": False}
        )
