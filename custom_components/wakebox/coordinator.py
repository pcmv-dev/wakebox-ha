"""MQTT-backed coordinator for WakeBox with optimistic updates and command batching."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import logging
import re
from typing import Any
import uuid

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_TOPIC_PREFIX,
    DEFAULT_TOPIC_PREFIX,
    EVENT_WAKEBOX_ALARM,
)

_LOGGER = logging.getLogger(__name__)

# The app publishes at most this many alarms and timers in its state snapshot.
MAX_EXPOSED = 5


def sensor_slug(label: str) -> str:
    """Return the slug WakeBox derives from a label (Alarm.sensorSlugFor)."""
    slug = re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")
    return slug[:32].strip("_")


def parse_commands(payload: str) -> list[dict[str, Any]]:
    """Parse a cmd payload: one command, a list, or {"commands": [...]}."""
    try:
        data = json.loads(payload)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = data["commands"] if isinstance(data.get("commands"), list) else [data]
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict) and item.get("action")]


@dataclass
class WakeBoxAlarmRecord:
    """Represents an exposed WakeBox alarm."""

    slug: str
    alarm_id: str = ""
    label: str = ""
    hour: int = 7
    minute: int = 0
    enabled: bool = True
    skipped: bool = False
    ha_enabled: bool = True
    audio_mode: str = "ha_remote_fallback"
    days: list[str] = field(default_factory=list)
    next_trigger: datetime | None = None
    snooze_minutes: int = 9
    escalation_minutes: int = 3

    @classmethod
    def from_dict(cls, slug: str, data: dict[str, Any]) -> WakeBoxAlarmRecord:
        next_raw = data.get("next_trigger")
        next_dt = dt_util.parse_datetime(str(next_raw)) if next_raw else None
        hour = data.get("hour")
        minute = data.get("minute")
        if hour is None and next_dt is not None:
            hour = next_dt.hour
        if minute is None and next_dt is not None:
            minute = next_dt.minute
        return cls(
            slug=slug,
            alarm_id=str(data.get("id") or ""),
            label=str(data.get("label") or slug),
            hour=max(0, min(23, int(hour if hour is not None else 7))),
            minute=max(0, min(59, int(minute if minute is not None else 0))),
            enabled=bool(data.get("enabled", True)),
            skipped=bool(data.get("skipped", False)),
            ha_enabled=bool(data.get("ha_enabled", True)),
            audio_mode=str(data.get("audio_mode") or "ha_remote_fallback"),
            days=[str(d) for d in (data.get("days") or [])],
            next_trigger=next_dt,
            snooze_minutes=int(data.get("snooze_minutes", 9)),
            escalation_minutes=int(data.get("escalation_minutes", 3)),
        )


@dataclass
class WakeBoxTimerRecord:
    """Represents an exposed WakeBox timer."""

    slug: str
    timer_id: str = ""
    label: str = ""
    status: str = "idle"
    duration_s: int = 1800
    remaining_s: int | None = None
    ha_enabled: bool = True
    audio_mode: str = "ha_remote_fallback"
    ends_at: datetime | None = None

    @classmethod
    def from_dict(cls, slug: str, data: dict[str, Any]) -> WakeBoxTimerRecord:
        ends_raw = data.get("ends_at")
        ends_dt = dt_util.parse_datetime(str(ends_raw)) if ends_raw else None
        rem_raw = data.get("remaining_s")
        return cls(
            slug=slug,
            timer_id=str(data.get("id") or ""),
            label=str(data.get("label") or slug),
            status=str(data.get("status") or "idle"),
            duration_s=int(data.get("duration_s", 1800)),
            remaining_s=int(rem_raw) if rem_raw is not None else None,
            ha_enabled=bool(data.get("ha_enabled", True)),
            audio_mode=str(data.get("audio_mode") or "ha_remote_fallback"),
            ends_at=ends_dt,
        )


class WakeBoxCoordinator:
    """Manages MQTT subscriptions, optimistic entity state, and queued commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self.device_name: str = entry.data.get(CONF_DEVICE_NAME, f"WakeBox ({self.device_id})")
        self.topic_prefix: str = entry.data.get(CONF_TOPIC_PREFIX, DEFAULT_TOPIC_PREFIX)

        # Top-level state
        self.has_state: bool = False
        self.state: str = "idle"
        self.ringing: bool = False
        self.next_alarm: datetime | None = None
        self.next_alarm_id: str | None = None
        self.next_alarm_label: str | None = None
        self.next_alarm_ha_enabled: bool | None = None
        self.snooze_until: datetime | None = None
        self.snooze_count: int = 0
        self.active_alarm_id: str | None = None
        self.active_alarm_label: str | None = None
        self.active_event_id: str | None = None
        self.active_kind: str | None = None
        self.audio_source: str = "none"
        self.updated_at: datetime | None = None

        # Health state
        self.last_heartbeat: datetime | None = None
        self.app_version: str = ""
        self.battery_pct: int | None = None
        self.is_charging: bool | None = None
        self.network_type: str = "unknown"
        self.permissions_ok: bool = True
        self.permissions: dict[str, bool] = {}
        self.scheduled_count: int = 0

        # Dynamic collections
        self.exposed_alarms: dict[str, WakeBoxAlarmRecord] = {}
        self.exposed_timers: dict[str, WakeBoxTimerRecord] = {}
        self.pending_commands: list[dict[str, Any]] = []

        self._listeners: list[Callable[[], None]] = []
        self._entity_list_listeners: list[Callable[[], None]] = []
        self._event_listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []

    @property
    def base_topic(self) -> str:
        return f"{self.topic_prefix}/{self.device_id}"

    def add_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(cb)

        def _remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return _remove

    def add_entity_list_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        self._entity_list_listeners.append(cb)

        def _remove() -> None:
            if cb in self._entity_list_listeners:
                self._entity_list_listeners.remove(cb)

        return _remove

    def add_event_listener(self, cb: Callable[[str, dict[str, Any]], None]) -> CALLBACK_TYPE:
        self._event_listeners.append(cb)

        def _remove() -> None:
            if cb in self._event_listeners:
                self._event_listeners.remove(cb)

        return _remove

    @callback
    def _notify(self, entities_changed: bool = False) -> None:
        for cb in list(self._listeners):
            cb()
        if entities_changed:
            for cb in list(self._entity_list_listeners):
                cb()

    async def async_start(self) -> None:
        """Subscribe to WakeBox MQTT topics."""
        self._unsubs.append(
            await mqtt.async_subscribe(self.hass, f"{self.base_topic}/state", self._on_state_msg, qos=1)
        )
        self._unsubs.append(
            await mqtt.async_subscribe(self.hass, f"{self.base_topic}/health", self._on_health_msg, qos=1)
        )
        self._unsubs.append(
            await mqtt.async_subscribe(self.hass, f"{self.base_topic}/event", self._on_event_msg, qos=1)
        )
        self._unsubs.append(
            await mqtt.async_subscribe(self.hass, f"{self.base_topic}/cmd", self._on_cmd_msg, qos=1)
        )

    async def async_stop(self) -> None:
        """Unsubscribe from all MQTT topics."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    @callback
    def _on_state_msg(self, msg: Any) -> None:
        if not msg.payload:
            return
        try:
            data = json.loads(msg.payload)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Invalid JSON on %s/state", self.base_topic)
            return
        if isinstance(data, dict):
            self.apply_state_payload(data)

    @callback
    def _on_health_msg(self, msg: Any) -> None:
        if not msg.payload:
            return
        try:
            data = json.loads(msg.payload)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Invalid JSON on %s/health", self.base_topic)
            return
        if isinstance(data, dict):
            self.apply_health_payload(data)

    @callback
    def _on_event_msg(self, msg: Any) -> None:
        if not msg.payload:
            return
        try:
            data = json.loads(msg.payload)
        except Exception:  # noqa: BLE001
            return
        if isinstance(data, dict):
            ev_type = str(data.get("event_type") or "")
            if ev_type:
                for cb in list(self._event_listeners):
                    cb(ev_type, data)
            self.hass.bus.async_fire(
                EVENT_WAKEBOX_ALARM,
                {
                    "entry_id": self.entry.entry_id,
                    "device_id": self.device_id,
                    "device_name": self.device_name,
                    **data,
                },
            )

    @callback
    def _on_cmd_msg(self, msg: Any) -> None:
        """Mirror the retained cmd topic, which holds the commands the phone has not taken.

        A blank payload means the phone applied them. Anything else includes the batch
        retained on the broker from before a restart or reload, which the next publish
        would otherwise overwrite.
        """
        payload = msg.payload.strip() if isinstance(msg.payload, str) else ""
        if not payload:
            if self.pending_commands:
                self.pending_commands.clear()
                self._notify()
            return

        known = {cmd.get("command_id") for cmd in self.pending_commands}
        restored = [
            cmd for cmd in parse_commands(payload) if cmd.get("command_id") not in known
        ]
        if not restored:
            return
        # What the broker holds is older than anything queued since.
        self.pending_commands[:0] = restored
        self._notify(entities_changed=self._apply_pending(restored))

    def _apply_pending(self, commands: list[dict[str, Any]]) -> bool:
        """Lay queued commands over the current records."""
        entities_changed = False
        for cmd in commands:
            try:
                entities_changed |= self._apply_optimistic_command(cmd)
            except (TypeError, ValueError):
                _LOGGER.warning("Ignoring malformed WakeBox command: %s", cmd)
        return entities_changed

    @callback
    def apply_state_payload(self, data: dict[str, Any]) -> None:
        """Apply an incoming state snapshot from WakeBox Android."""
        first_state = not self.has_state
        self.has_state = True
        self.state = str(data.get("state") or "idle")
        self.ringing = bool(data.get("ringing", False))
        self.next_alarm = dt_util.parse_datetime(str(data["next_alarm"])) if data.get("next_alarm") else None
        self.next_alarm_id = data.get("next_alarm_id")
        self.next_alarm_label = data.get("next_alarm_label")
        self.next_alarm_ha_enabled = data.get("next_alarm_ha_enabled")
        self.snooze_until = dt_util.parse_datetime(str(data["snooze_until"])) if data.get("snooze_until") else None
        self.snooze_count = int(data.get("snooze_count", 0))
        self.active_alarm_id = data.get("active_alarm_id")
        self.active_alarm_label = data.get("active_alarm_label")
        self.active_event_id = data.get("active_event_id")
        self.active_kind = data.get("active_kind")
        self.audio_source = str(data.get("audio_source") or "none")
        self.updated_at = dt_util.parse_datetime(str(data["updated_at"])) if data.get("updated_at") else None

        old_slugs = (set(self.exposed_alarms), set(self.exposed_timers))
        raw_alarms = data.get("exposed_alarms")
        if isinstance(raw_alarms, dict):
            self.exposed_alarms = {
                str(slug): WakeBoxAlarmRecord.from_dict(str(slug), item)
                for slug, item in raw_alarms.items()
                if isinstance(item, dict)
            }
        raw_timers = data.get("exposed_timers")
        if isinstance(raw_timers, dict):
            self.exposed_timers = {
                str(slug): WakeBoxTimerRecord.from_dict(str(slug), item)
                for slug, item in raw_timers.items()
                if isinstance(item, dict)
            }
        # The phone has not taken these yet, so keep showing them on top of its state.
        self._apply_pending(self.pending_commands)
        entities_changed = old_slugs != (set(self.exposed_alarms), set(self.exposed_timers))

        self._notify(entities_changed=entities_changed or first_state)

    @callback
    def apply_health_payload(self, data: dict[str, Any]) -> None:
        """Apply an incoming health snapshot from WakeBox Android."""
        self.last_heartbeat = dt_util.parse_datetime(str(data["timestamp"])) if data.get("timestamp") else None
        self.app_version = str(data.get("app_version") or "")
        self.battery_pct = data.get("battery_pct")
        self.is_charging = data.get("is_charging")
        self.network_type = str(data.get("network_type") or "unknown")
        self.permissions_ok = bool(data.get("permissions_ok", True))
        if isinstance(data.get("permissions"), dict):
            self.permissions = {str(k): bool(v) for k, v in data["permissions"].items()}
        self.scheduled_count = int(data.get("scheduled_count", 0))
        self._notify()

    async def async_queue_command(self, cmd: dict[str, Any]) -> None:
        """Queue a command, apply optimistic local update, and publish batch to MQTT cmd topic."""
        cmd_with_id = {
            "command_id": uuid.uuid4().hex[:8],
            "queued_at": dt_util.utcnow().isoformat(),
            **self._prepare_command(cmd),
        }
        entities_changed = self._apply_optimistic_command(cmd_with_id)
        self.pending_commands.append(cmd_with_id)
        self._notify(entities_changed=entities_changed)

        payload = json.dumps({"commands": self.pending_commands})
        await mqtt.async_publish(
            self.hass,
            f"{self.base_topic}/cmd",
            payload,
            qos=1,
            retain=True,
        )

    def _prepare_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """Fill in what the phone would otherwise decide differently from HA."""
        cmd = dict(cmd)
        action = cmd.get("action")
        slug = cmd.get("target_slug")

        if action == "skip_next" and "skip_next" not in cmd:
            # Send the wanted value: a toggle applied twice would undo itself.
            alarm = self._find_alarm(slug, cmd.get("target_alarm_id"))
            cmd["skip_next"] = not alarm.skipped if alarm else True

        if slug:
            creates = (
                action == "upsert_alarm"
                and "hour" in cmd
                and self._find_alarm(slug, cmd.get("target_alarm_id")) is None
            ) or (
                action == "timer_start"
                and "duration_s" in cmd
                and self._find_timer(slug, cmd.get("target_timer_id")) is None
            )
            if creates:
                # The phone derives a new item's slug from its label.
                label = str(cmd.setdefault("label", slug))
                if sensor_slug(label) != slug:
                    raise ServiceValidationError(
                        f"A new item labelled '{label}' gets the slug "
                        f"'{sensor_slug(label)}', not '{slug}'. Make target_slug and label match."
                    )
        return cmd

    def _apply_optimistic_command(self, cmd: dict[str, Any]) -> bool:
        """Update local state optimistically so HA UI responds immediately."""
        action = str(cmd.get("action") or "")
        slug = cmd.get("target_slug")
        alarm_id = cmd.get("target_alarm_id")
        timer_id = cmd.get("target_timer_id")
        entities_changed = False

        target_alarm = self._find_alarm(slug=slug, alarm_id=alarm_id)
        target_timer = self._find_timer(slug=slug, timer_id=timer_id)

        if action == "toggle_alarm" and target_alarm is not None and "enabled" in cmd:
            target_alarm.enabled = bool(cmd["enabled"])
        elif action == "skip_next" and target_alarm is not None and "skip_next" in cmd:
            target_alarm.skipped = bool(cmd["skip_next"])
        elif action == "upsert_alarm":
            if target_alarm is not None:
                if cmd.get("hour") is not None:
                    target_alarm.hour = max(0, min(23, int(cmd["hour"])))
                if cmd.get("minute") is not None:
                    target_alarm.minute = max(0, min(59, int(cmd["minute"])))
                if cmd.get("enabled") is not None:
                    target_alarm.enabled = bool(cmd["enabled"])
                if cmd.get("label") is not None:
                    target_alarm.label = str(cmd["label"])
                if isinstance(cmd.get("days"), list):
                    target_alarm.days = [str(d) for d in cmd["days"]]
                if cmd.get("skip_next") is not None:
                    target_alarm.skipped = bool(cmd["skip_next"])
            elif (
                slug
                # Without an hour the phone creates nothing.
                and cmd.get("hour") is not None
                and cmd.get("ha_enabled", True)
                # With a full list the slug may be an alarm the phone does not report.
                and len(self.exposed_alarms) < MAX_EXPOSED
            ):
                data = {key: value for key, value in cmd.items() if key != "skip_next"}
                data["id"] = alarm_id
                self.exposed_alarms[str(slug)] = WakeBoxAlarmRecord.from_dict(
                    str(slug), {"minute": 0, **data}
                )
                entities_changed = True
        elif action == "delete_alarm" and target_alarm is not None:
            self.exposed_alarms.pop(target_alarm.slug, None)
            entities_changed = True
        elif action == "timer_start" and target_timer is not None:
            if cmd.get("duration_s") is not None:
                target_timer.duration_s = int(cmd["duration_s"])
                seconds = target_timer.duration_s
            elif target_timer.status == "paused" and target_timer.remaining_s:
                seconds = target_timer.remaining_s
            else:
                seconds = target_timer.duration_s
            # Counted from when it was queued, so re-applying does not push it back.
            queued = dt_util.parse_datetime(str(cmd.get("queued_at") or "")) or dt_util.utcnow()
            target_timer.status = "running"
            target_timer.ends_at = queued + timedelta(seconds=seconds)
        elif action == "timer_pause" and target_timer is not None:
            if target_timer.status == "running":
                if target_timer.ends_at is not None:
                    left = (target_timer.ends_at - dt_util.utcnow()).total_seconds()
                    target_timer.remaining_s = max(1, int(left))
                target_timer.status = "paused"
                target_timer.ends_at = None
        elif action == "timer_cancel" and target_timer is not None:
            target_timer.status = "idle"
            target_timer.ends_at = None
            target_timer.remaining_s = None
        elif action == "timer_delete" and target_timer is not None:
            self.exposed_timers.pop(target_timer.slug, None)
            entities_changed = True

        return entities_changed

    def _find_alarm(self, slug: str | None, alarm_id: str | None) -> WakeBoxAlarmRecord | None:
        # Same order as the app: id first, then slug.
        if alarm_id:
            for rec in self.exposed_alarms.values():
                if rec.alarm_id == alarm_id:
                    return rec
        if slug and slug in self.exposed_alarms:
            return self.exposed_alarms[slug]
        return None

    def _find_timer(self, slug: str | None, timer_id: str | None) -> WakeBoxTimerRecord | None:
        if timer_id:
            for rec in self.exposed_timers.values():
                if rec.timer_id == timer_id:
                    return rec
        if slug and slug in self.exposed_timers:
            return self.exposed_timers[slug]
        return None
