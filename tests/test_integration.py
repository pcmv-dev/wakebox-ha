"""WakeBox behaviour inside Home Assistant."""

import pytest
import voluptuous as vol

from homeassistant.exceptions import ServiceValidationError

WORK = {
    "id": "alarm_1",
    "label": "Work",
    "hour": 5,
    "minute": 30,
    "enabled": True,
    "days": ["mon"],
    "next_trigger": "2026-12-28T05:30:00-06:00",
}
NAP = {"id": "timer_1", "label": "Nap", "status": "idle", "duration_s": 600}


async def test_entities_follow_the_phone(hass, phone):
    await phone.state({"work": WORK}, {"nap": NAP})
    assert hass.states.get("switch.w_alarm_work").state == "on"
    assert hass.states.get("sensor.w_timer_nap")

    await phone.state()
    assert hass.states.get("switch.w_alarm_work") is None
    assert hass.states.get("sensor.w_timer_nap") is None

    await phone.state({"work": WORK})
    assert hass.states.get("switch.w_alarm_work")


async def test_events_and_health(hass, phone):
    await phone.send("event", {"event_type": "ring", "event_id": "x"})
    assert hass.states.get("event.w_alarm_event").attributes["event_type"] == "ring"

    await phone.send("health", {"permissions_ok": False})
    assert hass.states.get("binary_sensor.w_permission_problem").state == "on"


async def test_queued_commands_survive_a_reload(hass, phone):
    old = {"command_id": "1", "action": "delete_alarm", "target_slug": "old"}
    await phone.send("cmd", {"commands": [old]})

    await phone.call("timer_action", action="cancel", target_slug="nap")

    assert [c["action"] for c in phone.queued] == ["delete_alarm", "timer_cancel"]


async def test_state_updates_while_commands_wait(hass, phone):
    await phone.state({"work": WORK})
    await phone.call("upsert_alarm", target_slug="work", hour=6)

    await phone.state({"work": {**WORK, "enabled": False}}, {"nap": NAP})

    assert hass.states.get("time.w_alarm_time_work").state == "06:30:00"
    assert hass.states.get("switch.w_alarm_work").state == "off"
    assert hass.states.get("sensor.w_timer_nap")

    await phone.send("cmd", "")
    assert phone.coordinator.pending_commands == []


async def test_new_alarm_gets_the_requested_slug(hass, phone):
    await phone.state()
    await phone.call("upsert_alarm", target_slug="gym_day", hour=0)

    assert phone.queued[0]["label"] == "gym_day"
    assert hass.states.get("time.w_alarm_time_gym_day").state == "00:00:00"


@pytest.mark.parametrize(
    ("service", "data"),
    [
        ("upsert_alarm", {"target_slug": "work", "label": "Work Alarm", "hour": 6}),
        ("timer_action", {"target_slug": "tea", "label": "Green tea", "duration_s": 120}),
    ],
)
async def test_label_that_changes_the_slug_is_refused(phone, service, data):
    with pytest.raises(ServiceValidationError):
        await phone.call(service, **data)
    assert phone.coordinator.pending_commands == []


async def test_no_phantom_alarm(phone):
    await phone.state()
    await phone.call("upsert_alarm", target_slug="later", enabled=False)
    assert "later" not in phone.coordinator.exposed_alarms

    await phone.state({f"a{i}": {**WORK, "id": f"alarm_{i}"} for i in range(5)})
    await phone.send("cmd", "")
    await phone.call("upsert_alarm", target_slug="sixth", hour=6)
    assert "sixth" not in phone.coordinator.exposed_alarms


async def test_skip_next_sends_the_wanted_value(hass, phone):
    await phone.state({"work": WORK})
    press = {"entity_id": "button.w_skip_next_work"}

    await hass.services.async_call("button", "press", press, blocking=True)
    await hass.services.async_call("button", "press", press, blocking=True)

    assert [c["skip_next"] for c in phone.queued] == [True, False]


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": "maybe"},
        {"hour": 24},
        {"days": ["someday"]},
        {"audio_mode": "loud"},
    ],
)
async def test_bad_values_are_refused(phone, bad):
    with pytest.raises(vol.Invalid):
        await phone.call("upsert_alarm", target_slug="work", **bad)
    assert phone.coordinator.pending_commands == []


async def test_values_are_normalised(phone):
    await phone.call(
        "upsert_alarm", target_slug="work", hour="6", enabled="false", days="Monday"
    )
    sent = phone.queued[0]
    assert (sent["hour"], sent["enabled"], sent["days"]) == (6, False, ["mon"])


async def test_unknown_entry_id_sends_nothing(phone):
    with pytest.raises(ServiceValidationError):
        await phone.call("delete_alarm", entry_id="typo", target_slug="work")
    assert phone.coordinator.pending_commands == []


async def test_timer_start_shows_the_new_end_time(hass, phone):
    await phone.state(timers={"nap": NAP})
    await phone.call("timer_action", target_slug="nap")
    ends = hass.states.get("sensor.w_timer_nap").state
    assert ends != "unknown"

    await phone.state(timers={"nap": NAP})
    assert hass.states.get("sensor.w_timer_nap").state == ends
