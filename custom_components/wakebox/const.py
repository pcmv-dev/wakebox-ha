"""Constants for the WakeBox Home Assistant integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "wakebox"
VERSION = "0.1.0"

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.BUTTON,
    Platform.EVENT,
]

CONF_DEVICE_ID = "device_id"
CONF_DEVICE_NAME = "device_name"
CONF_TOPIC_PREFIX = "topic_prefix"

DEFAULT_TOPIC_PREFIX = "wakebox"

EVENT_WAKEBOX_ALARM = "wakebox_event"
