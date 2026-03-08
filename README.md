# 📦 PackageRadar CLI

[![Python](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A fast, headless CLI tool to track packages from **packageradar.com**. Supports USPS, UPS, FedEx, DHL, Amazon, and 600+ other couriers globally.

> Uses Playwright (headless Chromium) to bypass bot-protection — no API key required.

---

## Setup

First, clone the repository and navigate into it:

```bash
git clone https://github.com/yourusername/packageradar-cli.git
cd packageradar-cli
```

Then, install the dependencies and the required browser binaries:

```bash
pip install -r requirements.txt
playwright install chromium
```

---

## Usage

```
python track.py <tracking_number> [options]
```

### Options

| Flag        | Short | Default | Description                       |
| ----------- | ----- | ------- | --------------------------------- |
| `--courier` | `-c`  | `usps`  | Courier slug (see below)          |
| `--updates` | `-u`  | `5`     | Max recent updates to show (1–20) |
| `--json`    | `-j`  | off     | Output raw JSON                   |
| `--headful` |       | off     | Show browser window (debug mode)  |

---

## Examples

```bash
# Quick USPS track (default courier)
python track.py 9334610597205137906167

# Specify a different courier
python track.py 1Z999AA10123456784 --courier ups
python track.py 772889357994 --courier fedex
python track.py 1234567890 --courier dhl

# Limit to 3 most recent updates
python track.py 9334610597205137906167 --updates 3

# Machine-readable JSON output (great for piping to jq)
python track.py 9334610597205137906167 --json | jq .

# Debug: watch the browser
python track.py 9334610597205137906167 --headful
```

---

## Sample Output

```
══════════════════════════════════════════════════════════════
  📮  Package Tracker
══════════════════════════════════════════════════════════════
  Tracking #: 9334610597205137906167
  Courier   : USPS
  URL       : https://packageradar.com/courier/usps/tracking/...
──────────────────────────────────────────────────────────────

  ✅  Current Status
     The package was delivered on February 5.

──────────────────────────────────────────────────────────────

  🕐  Last 5 Updates

  ▶  [Feb 05, 2025  03:28 PM]
       Package delivered
       📍 Rockville, MD

  ·  [Feb 05, 2025  09:14 AM]
       Package has left the office for delivery
       📍 Gaithersburg, MD

  ...
══════════════════════════════════════════════════════════════
```

---

## Common Courier Slugs

| Courier   | Slug        |
| --------- | ----------- |
| USPS      | `usps`      |
| UPS       | `ups`       |
| FedEx     | `fedex`     |
| DHL       | `dhl`       |
| Amazon    | `amazon`    |
| LaserShip | `lasership` |

For the full list, visit [packageradar.com](https://packageradar.com) and look at the URL for any tracking page.

---

## JSON Output Schema

```json
{
  "tracking_number": "9334610597205137906167",
  "courier": "usps",
  "url": "https://packageradar.com/courier/usps/tracking/...",
  "status": "The package was delivered on February 5.",
  "status_class": "delivered",
  "updates": [
    {
      "datetime": "2025-02-05T15:28:00",
      "status": "Package delivered",
      "location": "Rockville, MD"
    }
  ],
  "error": null
}
```

`status_class` values: `delivered` | `out_for_delivery` | `in_transit` | `exception` | `unknown`

---

## Exit Codes

- `0` — Success
- `1` — Error (tracking number not found, timeout, network issue)
