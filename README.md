# WakeBox for Home Assistant

HACS custom integration for **[WakeBox](https://github.com/pcmv-dev/wakebox)** — providing native Home Assistant entities (`switch`, `time`, `button`, `sensor`, `binary_sensor`), optimistic 2-way MQTT command queueing, and services.

## Features (v0.1.0)

- **Native editable entities per exposed alarm:**
  - `switch.*` to enable/disable the alarm
  - `time.*` to edit the alarm time
  - `button.*` to skip/unskip the next occurrence
  - `sensor.*` (`timestamp`) for the next trigger
- **Timer controls:** `sensor.*` (`timestamp`) + `button.*` (`Start`, `Pause`, `Cancel`) per exposed timer
- **Optimistic command queue:** Multiple edits from HA are batched onto `wakebox/<device_id>/cmd` (`retain=true`, `qos=1`) and reconciled automatically when the phone polls and clears `cmd`
- **Core sensors & event bus:** `state`, `next_alarm`, `snooze_until`, `audio_source`, `snooze_count`, `active_alarm`, `ringing`, `permission_problem`, `last_heartbeat`, `pending_commands`, plus `wakebox_event` on the HA event bus
- **Services:** `wakebox.upsert_alarm`, `wakebox.delete_alarm`, `wakebox.skip_next`, `wakebox.timer_action`

## Installation (HACS)

1. In HACS → **Integrations** → **Custom repositories**, add this repository with category **Integration**.
2. Install **WakeBox** and restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → WakeBox** and enter the `device_id` configured in WakeBox Settings.
