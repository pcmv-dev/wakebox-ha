"""Button platform for WakeBox (skip-next and timer controls)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    known_alarms: set[str] = set()
    known_timers: set[str] = set()

    @callback
    def _sync_buttons() -> None:
        new_entities: list[ButtonEntity] = []
        for slug in list(coord.exposed_alarms.keys()):
            if slug not in known_alarms:
                known_alarms.add(slug)
                new_entities.append(WakeBoxSkipNextButton(coord, slug))
        for slug in list(coord.exposed_timers.keys()):
            if slug not in known_timers:
                known_timers.add(slug)
                new_entities.extend(
                    [
                        WakeBoxTimerButton(coord, slug, "start", "Start", "mdi:play"),
                        WakeBoxTimerButton(coord, slug, "pause", "Pause", "mdi:pause"),
                        WakeBoxTimerButton(coord, slug, "cancel", "Cancel", "mdi:stop"),
                    ]
                )
        if new_entities:
            async_add_entities(new_entities)

    _sync_buttons()
    entry.async_on_unload(coord.add_entity_list_listener(_sync_buttons))


class WakeBoxSkipNextButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_icon = "mdi:debug-step-over"

    def __init__(self, coord: WakeBoxCoordinator, slug: str) -> None:
        self._coord = coord
        self._slug = slug
        self._attr_unique_id = f"{coord.entry.entry_id}_alarm_skip_{slug}"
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
        return f"Skip next ({rec.label or self._slug})" if rec else f"Skip next ({self._slug})"

    async def async_press(self) -> None:
        await self._coord.async_queue_command(
            {"action": "skip_next", "target_slug": self._slug}
        )


class WakeBoxTimerButton(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(
        self,
        coord: WakeBoxCoordinator,
        slug: str,
        action: str,
        action_label: str,
        icon: str,
    ) -> None:
        self._coord = coord
        self._slug = slug
        self._action = action
        self._action_label = action_label
        self._attr_icon = icon
        self._attr_unique_id = f"{coord.entry.entry_id}_timer_{action}_{slug}"
        self._attr_device_info = build_device_info(coord)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coord.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._slug in self._coord.exposed_timers

    @property
    def name(self) -> str:
        rec = self._coord.exposed_timers.get(self._slug)
        return f"{self._action_label} timer ({rec.label or self._slug})" if rec else f"{self._action_label} timer ({self._slug})"

    async def async_press(self) -> None:
        await self._coord.async_queue_command(
            {"action": f"timer_{self._action}", "target_slug": self._slug}
        )
