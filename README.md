<p align="center">
  <img src="docs/images/header.png" alt="WakeBox for Home Assistant" width="840" />
</p>

<p align="center">
  <a href="https://github.com/pcmv-dev/wakebox-ha/releases/latest"><img src="https://img.shields.io/github/v/release/pcmv-dev/wakebox-ha?color=7AA2F7&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/HACS%20%2F%20Marketplace-Custom-41BDF5" alt="HACS / Marketplace" />
  <a href="https://github.com/pcmv-dev/wakebox"><img src="https://img.shields.io/badge/Android%20App-WakeBox-3DDC84" alt="WakeBox Android App" /></a>
  <img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT License" />
</p>

Official Home Assistant custom integration for **[WakeBox](https://github.com/pcmv-dev/wakebox)** — providing native 2-way MQTT entities (`switch`, `time`, `button`, `sensor`, `binary_sensor`, `event`), optimistic command batching, automatic entity cleanup, and services.

---

## Features

- **Native editable entities per exposed alarm:**
  - `switch.*` to enable/disable the alarm
  - `time.*` to edit the alarm time (stays accurate even when disabled or skipped)
  - `button.*` to skip/unskip the next occurrence
  - `sensor.*` (`timestamp`) for the next scheduled trigger
- **Timer controls:** `sensor.*` (`timestamp`) + `button.*` (`Start`, `Pause`, `Cancel`) per exposed timer
- **Automatic entity cleanup (`v0.1.1+`):** Deleted or unexposed alarms and timers are automatically removed from Home Assistant's Entity Registry instead of lingering as `unknown`/`unavailable`
- **Optimistic command queue:** Multiple edits from HA are batched onto `wakebox/<device_id>/cmd` (`retain=true`, `qos=1`) and reconciled automatically when the phone polls and clears `cmd`
- **Core sensors & events:** `state`, `next_alarm`, `snooze_until`, `audio_source`, `snooze_count`, `active_alarm`, `last_heartbeat`, `pending_commands`, `ringing`, `permission_problem`, `event.wakebox_alarm_event`, plus `wakebox_event` on the HA event bus
- **Services:** `wakebox.upsert_alarm`, `wakebox.delete_alarm`, `wakebox.skip_next`, `wakebox.timer_action`

---

## Installation (HACS / HA Marketplace)

1. In Home Assistant **Marketplace** (or **HACS**) → **Custom repositories**, add `https://github.com/pcmv-dev/wakebox-ha` with category **Integration**.
2. Install **WakeBox** and restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → WakeBox** and enter the **Device ID** shown in WakeBox **Settings → Device** on your phone (e.g. `sm_s938u1`).
4. In WakeBox on Android (`v0.5.1+`), open **Settings → Device** and select **WakeBox HA Integration (Recommended)** so the phone doesn't publish a duplicate MQTT Discovery device.

---

## Services

| Service | Description |
| :--- | :--- |
| `wakebox.upsert_alarm` | Create or update an alarm (`target_slug`, `hour`, `minute`, `enabled`, `days`, `skip_next`, `snooze_minutes`, `escalation_minutes`, `ha_enabled`, `audio_mode`). |
| `wakebox.delete_alarm` | Delete an alarm (`target_slug` or `target_alarm_id`). |
| `wakebox.skip_next` | Skip or unskip the next scheduled occurrence of a repeating alarm. |
| `wakebox.timer_action` | `start`, `pause`, `cancel`, or `delete` a WakeBox timer. |

Values the phone could not read are refused with an error. `entry_id` picks the phone; leave it out to use the first one. When `upsert_alarm` or `timer_action` creates something new, its slug comes from its label, so `label` must match `target_slug` (or be left out, which uses the slug as the label).

---

## Tests

With Python 3.14:

```bash
pip install -r requirements_test.txt
pytest
```

---

## License

MIT — see [LICENSE](LICENSE).
