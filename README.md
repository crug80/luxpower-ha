# LuxPower Inverters for Home Assistant

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=crug80&repository=luxpower-ha&category=integration)

Local-first Home Assistant custom integration for **LuxPower** inverters, powered by [`pyluxpower`](https://github.com/crug80/pyluxpower) over direct TCP without relying on the manufacturer cloud or an external MQTT broker.

## Supported Models

- **LXP 6K Hybrid** (`lxp_6k_hybrid`): single-phase, 2 PV strings, EPS backup, battery BMS telemetry.
- **Generic LuxPower** (`generic`): superset profile for 3-phase, 3 PV strings, split-phase EPS, and generator inputs.

## Prerequisites

- Your LuxPower Wi-Fi/LAN datalogger must be reachable on the local network (default TCP port `8000`).
- **Heartbeats (`heartbeats`)**:
  - Enable (`true`) when the inverter is **disconnected from the manufacturer cloud** (otherwise the inverter stops sending telemetry).
  - Disable (`false`) when the inverter **remains connected to the LuxPower cloud** to avoid duplicate commands.

## Installation

### Home Assistant Marketplace / HACS (Recommended)

1. Click the badge above (or add `https://github.com/crug80/luxpower-ha` as a custom integration repository).
2. Install **LuxPower Inverters** and restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → LuxPower Inverters**.

### Manual Installation

1. Download `lxp_inverters.zip` from the latest [GitHub Release](https://github.com/crug80/luxpower-ha/releases).
2. Extract its contents into `<config>/custom_components/lxp_inverters/`.
3. Restart Home Assistant and add the integration from **Settings → Devices & Services**.

## Configuration & Reconfiguration

During setup you configure:
- **Host / IP address** and **TCP Port** (default `8000`)
- **Datalogger serial** (10 characters) and **Inverter serial** (10 characters)
- **Inverter model** (`LXP 6K Hybrid` or `Generic LuxPower`)
- **Reply to inverter heartbeats** (`true` if offline from cloud)
- **Polling interval** (`5`–`3600` seconds, default `30`)

Use **Reconfigure** on the integration card to update connection details without losing entity IDs or history, and **Configure** (Options) to adjust `heartbeats` and the polling interval at any time.

## Polling & Push Updates

The integration uses two independent coordinators sharing a single TCP connection:
- **Real-time local push**: incoming telemetry packets and holding register updates refresh Home Assistant immediately.
- **Fallback telemetry polling**: actively polls input register banks after `scan_interval` (default `30` seconds) without incoming telemetry pushes.
- **Periodic holding register sync**: refreshes all holding register banks every 15 minutes independently of telemetry pushes (partial pushes and write commands never delay the next full sync), plus an immediate full refresh of both coordinators after TCP reconnection.
- **Progressive reconnect backoff**: after an unexpected TCP disconnect, the first reconnect attempt is scheduled after `10` seconds and backs off exponentially up to `5` minutes (`10 → 20 → 40 → 80 → 160 → 300 s`) until communication recovers.

## Supported Platforms & Entities

- **Sensor**: PV string & total power/voltage/energy, battery SoC/SoH/voltage/current/power/energy/BMS limits, single-phase (or 3-phase) grid & inverter power/energy, EPS backup metrics, temperatures, status, fault/warning codes, runtime.
- **Binary Sensor**: read-only diagnostic flags from holding registers 21 and 110 (disabled by default).
- **Switch**: AC Charge, Charge Priority, Forced Discharge, EPS / Off-grid, Feed-in Grid, Fast Zero Export.
- **Number**: charge/discharge power percentages, SoC limits, feed-in power limit, AC charge start/end voltages.
- **Text**: 12 schedule time slots (`HH:MM-HH:MM`) across AC Charge, AC First, Charge Priority, and Forced Discharge.
- **Button**: Sync Inverter Clock.

## Diagnostics & Troubleshooting

- Download diagnostics from **Settings → Devices & Services → LuxPower Inverters → Download diagnostics** (host and serial numbers are automatically redacted).
- Enable debug logging for `custom_components.lxp_inverters` and `pyluxpower` if troubleshooting connection or register issues.

## Removal

1. Remove the **LuxPower Inverters** entry from **Settings → Devices & Services**.
2. Uninstall the integration via Marketplace/HACS (or delete `custom_components/lxp_inverters/`) and restart Home Assistant.
