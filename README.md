# Alula for Home Assistant

A [Home Assistant](https://www.home-assistant.io/) custom integration for [Alula](https://www.alula.com/) security alarm panels (Connect+, Helix, etc.).

## Why this fork

This fork of [pschorf/ha-alula](https://github.com/pschorf/ha-alula) was created for an [Alula Connect-FLX](https://alula.com/products/connect-flx/) security panel. The Alula API identifies the device as `CONNECT-FLX-Z` (program ID `45`). Home Assistant controls partition 1.

- **Arm and disarm.** The panel rejected the upstream `writeMfd` arming request with “Unknown panel data code.” The fork uses Alula Connect’s `partitionArmingLevelChange` command for Stay, Away, Night, and PIN-based Disarm.
- **Alarm state.** The panel rejected the upstream virtual keypad command. The fork listens for `partitionStatus` changes and reads the alarm state separately from zone discovery. Home Assistant also waits one second after sending an arm or disarm command before reading the alarm state.
- **Zone sensors.** The panel rejects the legacy `zoneConfiguration` request. The fork combines Alula Connect's `partitionZoneConfiguration` and `zoneStatus` responses. It imports enrolled, active zones and keeps their bypass state visible.

## Features

- **Alarm control panel** entity with arm away, arm home, arm night, and disarm
- **Binary sensor** entities for each zone (doors, motion, glass break, smoke, CO)
- Alarm-state updates triggered by WebSocket events, with REST polling as a fallback
- PIN code support for disarming

## Installation

### HACS (recommended)

1. Open HACS in your Home Assistant instance
2. Go to **Integrations** > three-dot menu > **Custom repositories**
3. Add `awinograd/ha-alula` as an **Integration**
4. Click **Install**
5. Restart Home Assistant

### Manual

Copy the `custom_components/alula` directory into your Home Assistant `custom_components/` folder and restart.

## Setup

After installation, go to **Settings > Devices & Services > Add Integration > Alula** and enter:

- **Email** -- your Alula account email
- **Password** -- your Alula account password
- **Panel ID** -- leave blank unless you have multiple panels on one account

## pyalula

The integration is powered by [pyalula](https://pypi.org/project/pyalula/), a standalone async Python client for the Alula API. It can also be used independently:

```python
from pyalula import AlulaClient

async with AlulaClient() as client:
    await client.login("user@example.com", "password")
    panel = await client.get_panel_status()
    print(panel.arm_state)
    await client.arm("away")
```

## Development

```bash
pip install -e ".[dev]"

# Library smoke test (requires real credentials):
ALULA_USER=you@example.com ALULA_PASS=secret python -m pyalula.smoke_test

# With debug logging:
DEBUG=1 ALULA_USER=you@example.com ALULA_PASS=secret python -m pyalula.smoke_test
```

## Disclaimer

This project is not affiliated with or endorsed by Alula. It uses the same API as the official Alula mobile app. Use at your own risk.

## License

MIT
