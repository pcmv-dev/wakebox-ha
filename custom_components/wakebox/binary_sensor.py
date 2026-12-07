"""Binary sensor platform for WakeBox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import build_device_info
from .const import DOMAIN
from .coordinator import WakeBoxCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coord: WakeBoxCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([WakeBoxRingingBinarySensor(coord), WakeBoxPermissionProblemSensor(coord)])


class WakeBoxRingingBinarySensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Ringing"
    _attr_icon = "mdi:bell-ring"

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        self._coord = coord
        self._attr_unique_id = f"{coord.entry.entry_id}_ringing"
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._coord.ringing


class WakeBoxPermissionProblemSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Permission problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coord: WakeBoxCoordinator) -> None:
        self._coord = coord
        self._attr_unique_id = f"{coord.entry.entry_id}_permission_health"
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return not self._coord.permissions_ok

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self._coord.permissions)
