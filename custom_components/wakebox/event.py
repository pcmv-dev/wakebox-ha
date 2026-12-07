"""Event platform for WakeBox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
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
    async_add_entities([WakeBoxAlarmEventEntity(coord)])


class WakeBoxAlarmEventEntity(EventEntity):
    """Represents real-time WakeBox alarm/timer lifecycle events."""

    _attr_has_entity_name = True
    _attr_name = "Alarm event"
    _attr_icon = "mdi:alarm-light"
    _attr_event_types = ["ring", "snooze", "dismiss", "escalate", "fallback", "missed"]

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        self._coord = coord
        self._attr_unique_id = f"{coord.entry.entry_id}_alarm_event"
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_event_listener(self._handle_event))

    @callback
    def _handle_event(self, event_type: str, data: dict[str, Any]) -> None:
        if event_type in self.event_types:
            self._trigger_event(event_type, data)
            self.async_write_ha_state()
