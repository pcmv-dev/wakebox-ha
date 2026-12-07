"""Standalone unit tests for WakeBoxCoordinator optimistic sync and command batching."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock


def _install_ha_stubs() -> list[dict[str, Any]]:
    published: list[dict[str, Any]] = []

    ha = types.ModuleType("homeassistant")
    ha_const = types.ModuleType("homeassistant.const")
    ha_const.Platform = types.SimpleNamespace(
        SENSOR="sensor",
        BINARY_SENSOR="binary_sensor",
        SWITCH="switch",
        TIME="time",
        BUTTON="button",
        EVENT="event",
    )

    ha_core = types.ModuleType("homeassistant.core")
    ha_core.CALLBACK_TYPE = object
    ha_core.HomeAssistant = object
    ha_core.ServiceCall = object
    ha_core.callback = lambda fn: fn

    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_dev_reg = types.ModuleType("homeassistant.helpers.device_registry")
    ha_dev_reg.DeviceInfo = dict
    ha_ent_reg = types.ModuleType("homeassistant.helpers.entity_registry")
    ha_ent_reg.async_get = lambda hass: types.SimpleNamespace(async_remove=lambda eid: None)
    ha_ent_reg.async_entries_for_config_entry = lambda reg, entry_id: []

    ha_config_entries = types.ModuleType("homeassistant.config_entries")
    ha_config_entries.ConfigEntry = object

    ha_components = types.ModuleType("homeassistant.components")
    ha_mqtt = types.ModuleType("homeassistant.components.mqtt")

    async def _async_publish(hass, topic, payload, qos=0, retain=False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})

    ha_mqtt.async_publish = _async_publish
    ha_mqtt.async_subscribe = AsyncMock(return_value=lambda: None)

    ha_util = types.ModuleType("homeassistant.util")
    ha_dt = types.ModuleType("homeassistant.util.dt")
    ha_dt.parse_datetime = lambda s: datetime.fromisoformat(s)

    sys.modules["homeassistant"] = ha
    sys.modules["homeassistant.const"] = ha_const
    sys.modules["homeassistant.core"] = ha_core
    sys.modules["homeassistant.helpers"] = ha_helpers
    sys.modules["homeassistant.helpers.device_registry"] = ha_dev_reg
    sys.modules["homeassistant.helpers.entity_registry"] = ha_ent_reg
    sys.modules["homeassistant.config_entries"] = ha_config_entries
    sys.modules["homeassistant.components"] = ha_components
    sys.modules["homeassistant.components.mqtt"] = ha_mqtt
    sys.modules["homeassistant.util"] = ha_util
    sys.modules["homeassistant.util.dt"] = ha_dt
    return published


_PUBLISHED = _install_ha_stubs()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from wakebox.coordinator import WakeBoxCoordinator  # noqa: E402


class _FakeEntry:
    entry_id = "entry_1"
    data = {"device_id": "joel_phone", "device_name": "Joel Phone", "topic_prefix": "wakebox"}


class _FakeHass:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self.bus = types.SimpleNamespace(
            async_fire=lambda ev, data: self.events.append((ev, data))
        )


class WakeBoxCoordinatorTests(unittest.TestCase):
    def setUp(self) -> None:
        _PUBLISHED.clear()
        self.hass = _FakeHass()
        self.coord = WakeBoxCoordinator(self.hass, _FakeEntry())  # type: ignore[arg-type]

    def test_state_ingest_populates_alarms_and_timers(self) -> None:
        self.coord.apply_state_payload(
            {
                "state": "idle",
                "ringing": False,
                "next_alarm": "2026-12-08T05:30:00-06:00",
                "exposed_alarms": {
                    "work": {
                        "id": "alarm_work",
                        "label": "Work",
                        "hour": 5,
                        "minute": 30,
                        "enabled": True,
                        "skipped": False,
                        "days": ["mon", "tue"],
                        "next_trigger": "2026-12-08T05:30:00-06:00",
                    }
                },
                "exposed_timers": {
                    "nap_time": {
                        "id": "timer_nap",
                        "label": "Nap Time",
                        "status": "idle",
                        "duration_s": 1800,
                    }
                },
            }
        )
        self.assertIn("work", self.coord.exposed_alarms)
        self.assertEqual(self.coord.exposed_alarms["work"].hour, 5)
        self.assertEqual(self.coord.exposed_alarms["work"].minute, 30)
        self.assertIn("nap_time", self.coord.exposed_timers)

    def test_optimistic_queue_batches_commands_and_clears_on_empty_cmd(self) -> None:
        self.coord.apply_state_payload(
            {
                "state": "idle",
                "exposed_alarms": {
                    "work": {
                        "id": "alarm_work",
                        "label": "Work",
                        "hour": 5,
                        "minute": 30,
                        "enabled": True,
                    }
                },
            }
        )

        asyncio.run(
            self.coord.async_queue_command(
                {"action": "toggle_alarm", "target_slug": "work", "enabled": False}
            )
        )
        asyncio.run(
            self.coord.async_queue_command(
                {"action": "upsert_alarm", "target_slug": "work", "hour": 6, "minute": 45}
            )
        )

        self.assertFalse(self.coord.exposed_alarms["work"].enabled)
        self.assertEqual(self.coord.exposed_alarms["work"].hour, 6)
        self.assertEqual(self.coord.exposed_alarms["work"].minute, 45)
        self.assertEqual(len(self.coord.pending_commands), 2)

        last_pub = _PUBLISHED[-1]
        self.assertEqual(last_pub["topic"], "wakebox/joel_phone/cmd")
        self.assertTrue(last_pub["retain"])
        decoded = json.loads(last_pub["payload"])
        self.assertEqual(len(decoded["commands"]), 2)

        # Stale state arrival while pending_commands is non-empty must NOT clobber optimistic state
        self.coord.apply_state_payload(
            {
                "state": "idle",
                "exposed_alarms": {
                    "work": {"id": "alarm_work", "label": "Work", "hour": 5, "minute": 30, "enabled": True}
                },
            }
        )
        self.assertEqual(self.coord.exposed_alarms["work"].hour, 6)

        # Clearing cmd topic clears pending_commands
        self.coord._on_cmd_msg(types.SimpleNamespace(payload=""))
        self.assertEqual(len(self.coord.pending_commands), 0)

    def test_removing_alarm_notifies_entity_list_listeners(self) -> None:
        changes: list[bool] = []
        self.coord.add_entity_list_listener(lambda: changes.append(True))
        self.coord.apply_state_payload(
            {
                "state": "idle",
                "exposed_alarms": {
                    "work": {"id": "alarm_work", "label": "Work", "hour": 5, "minute": 30, "enabled": True},
                    "nap": {"id": "alarm_nap", "label": "Nap", "hour": 14, "minute": 0, "enabled": True},
                },
            }
        )
        self.assertEqual(len(changes), 1)

        # Delete "nap" on phone
        self.coord.apply_state_payload(
            {
                "state": "idle",
                "exposed_alarms": {
                    "work": {"id": "alarm_work", "label": "Work", "hour": 5, "minute": 30, "enabled": True},
                },
            }
        )
        self.assertEqual(len(changes), 2)
        self.assertNotIn("nap", self.coord.exposed_alarms)


if __name__ == "__main__":
    unittest.main()
