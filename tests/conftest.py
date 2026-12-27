"""Run the integration inside a real Home Assistant with a mocked MQTT client."""

import json
from pathlib import Path
import sys

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_mqtt_message,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Claim the package name before the test harness's own testing_config can.
import custom_components  # noqa: E402, F401

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def expected_lingering_timers():
    # The mocked MQTT client leaves its own periodic timer running.
    return True


class Phone:
    """The phone's side of the MQTT topics."""

    def __init__(self, hass, mqtt_mock, entry):
        self.hass, self.mqtt, self.entry = hass, mqtt_mock, entry

    async def send(self, topic, payload, device="p"):
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        async_fire_mqtt_message(self.hass, f"wakebox/{device}/{topic}", payload)
        await self.hass.async_block_till_done()

    async def state(self, alarms=None, timers=None):
        await self.send(
            "state",
            {"state": "idle", "exposed_alarms": alarms or {}, "exposed_timers": timers or {}},
        )

    async def call(self, service, **data):
        await self.hass.services.async_call("wakebox", service, data, blocking=True)

    @property
    def queued(self):
        """The commands in the last publish to the cmd topic."""
        return json.loads(self.mqtt.async_publish.call_args.args[1])["commands"]

    @property
    def coordinator(self):
        return self.hass.data["wakebox"][self.entry.entry_id]


@pytest.fixture
async def phone(hass, mqtt_mock):
    entry = MockConfigEntry(
        domain="wakebox",
        data={"device_id": "p", "device_name": "W", "topic_prefix": "wakebox"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield Phone(hass, mqtt_mock, entry)
    await hass.config_entries.async_unload(entry.entry_id)
