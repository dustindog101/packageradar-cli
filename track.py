#!/usr/bin/env python3
"""
PackageRadar CLI
Scrape real-time package tracking data from packageradar.com.

MIT License
Copyright (c) 2026

Usage:
    python track.py <tracking_number> [--courier <courier>] [--json] [--updates <n>]

Examples:
    python track.py 9334610597205137906167
    python track.py 9334610597205137906167 --courier usps
    python track.py 9334610597205137906167 --json
    python track.py 9334610597205137906167 --updates 3
"""

import argparse
import json
import sys
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except ImportError:
    print("❌  Playwright is not installed. Run: pip install playwright && playwright install chromium")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
BASE_URL = "https://packageradar.com/courier/{courier}/tracking/{number}"
DEFAULT_COURIER = "usps"
DEFAULT_UPDATES = 5
PAGE_TIMEOUT_MS = 30_000   # 30 s overall page timeout
SELECTOR_TIMEOUT = 15_000  # 15 s wait for key selectors

# Selectors (discovered by introspection)
SEL_STATUS_TITLE   = ".status .alert p.title"
SEL_STATUS_ALERT   = ".status .alert"
SEL_CHECKPOINTS    = "ul.checkpoints li"
SEL_TIME           = "time.datetime2"
SEL_CP_STATUS      = "strong.checkpoint-status"
SEL_CP_LOCATION    = "em.text-muted"
SEL_NOT_FOUND      = ".alert-danger"        # shown when tracking number not found
SEL_PACKAGE_TITLE  = "h1"                  # package / tracking title on page


# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------
def scrape_tracking(tracking_number: str, courier: str, max_updates: int, headful: bool = False) -> dict:
    """
    Launch a headless Chromium browser, load the tracking page, and
    extract the current status + recent updates.

    Returns a dict:
    {
        "tracking_number": str,
        "courier":         str,
        "url":             str,
        "status":          str | None,
        "status_class":    str | None,   # e.g. "delivered", "in_transit", "unknown"
        "updates":         [ {datetime, status, location} ],
        "error":           str | None
    }
    """
    url = BASE_URL.format(courier=courier.lower(), number=tracking_number.strip())

    result = {
        "tracking_number": tracking_number.strip(),
        "courier":         courier.lower(),
        "url":             url,
        "status":          None,
        "status_class":    None,
        "updates":         [],
        "error":           None,
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headful)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        page = context.new_page()

        try:
            # ---- Navigate ------------------------------------------------
            response = page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)

            if response and response.status == 404:
                result["error"] = f"Page not found (HTTP 404) for tracking number '{tracking_number}' with courier '{courier}'."
                return result

            # ---- Wait for meaningful content (status or error block) -----
            try:
                page.wait_for_selector(
                    f"{SEL_STATUS_ALERT}, {SEL_NOT_FOUND}",
                    timeout=SELECTOR_TIMEOUT,
                )
            except PlaywrightTimeoutError:
                result["error"] = "Timed out waiting for tracking content. The site may be blocking automated requests."
                return result

            # ---- Check for "not found" error on the page -----------------
            not_found = page.query_selector(SEL_NOT_FOUND)
            if not_found:
                msg = (not_found.inner_text() or "").strip()
                result["error"] = msg or f"Tracking number '{tracking_number}' not found on packageradar.com."
                return result

            # ---- Current status ------------------------------------------
            status_el = page.query_selector(SEL_STATUS_TITLE)
            if status_el:
                result["status"] = status_el.inner_text().strip()

            # Derive a machine-friendly status class from alert CSS class
            alert_el = page.query_selector(SEL_STATUS_ALERT)
            if alert_el:
                classes = (alert_el.get_attribute("class") or "").lower()
                if "success" in classes:
                    result["status_class"] = "delivered"
                elif "warning" in classes:
                    result["status_class"] = "out_for_delivery"
                elif "info" in classes:
                    result["status_class"] = "in_transit"
                elif "danger" in classes:
                    result["status_class"] = "exception"
                else:
                    result["status_class"] = "unknown"

            # ---- Tracking history checkpoints ----------------------------
            checkpoint_els = page.query_selector_all(SEL_CHECKPOINTS)
            updates = []

            for cp in checkpoint_els:
                # Datetime
                time_el = cp.query_selector(SEL_TIME)
                raw_datetime = ""
                if time_el:
                    # The `datetime` attribute holds an ISO-ish value
                    dt_attr = time_el.get_attribute("datetime") or ""
                    if dt_attr:
                        raw_datetime = dt_attr.strip()
                    else:
                        # Fall back to visible text
                        raw_datetime = (time_el.inner_text() or "").strip()

                # Status / description
                status_text_el = cp.query_selector(SEL_CP_STATUS)
                cp_status = (status_text_el.inner_text() or "").strip() if status_text_el else ""

                # Location
                loc_el = cp.query_selector(SEL_CP_LOCATION)
                cp_location = (loc_el.inner_text() or "").strip() if loc_el else ""

                if cp_status:  # only add if we have something meaningful
                    updates.append({
                        "datetime": raw_datetime,
                        "status":   cp_status,
                        "location": cp_location,
                    })

            # Apply the max_updates cap
            result["updates"] = updates[:max_updates]

        except PlaywrightTimeoutError:
            result["error"] = "Navigation timed out. Check your internet connection and try again."
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"Unexpected error: {exc}"
        finally:
            try:
                browser.close()
            except Exception:
                pass

    return result


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
STATUS_CLASS_EMOJI = {
    "delivered":       "✅",
    "out_for_delivery": "🚚",
    "in_transit":      "📦",
    "exception":       "⚠️",
    "unknown":         "❓",
}


def format_datetime(raw: str) -> str:
    """Return a human-friendly datetime string from various raw formats."""
    if not raw:
        return "Unknown time"

    # 1) Try Python 3.7+ fromisoformat (handles +HH:MM offsets, e.g. 2026-02-05T15:28:00+03:00)
    #    Python <3.11 doesn't handle the trailing 'Z', so replace it first.
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        # Convert to local-naive for display (strip tz info)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.strftime("%b %d, %Y  %I:%M %p").replace(" 0", " ").lstrip()
    except (ValueError, AttributeError):
        pass

    # 2) Fall back to manual strptime for unusual formats
    for fmt in (
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.strftime("%b %d, %Y  %I:%M %p").replace(" 0", " ").lstrip()
        except ValueError:
            continue

    # If nothing parsed, return as-is
    return raw


def print_result(result: dict, max_updates: int) -> None:
    """Pretty-print the tracking result to stdout."""
    sep_thick = "═" * 60
    sep_thin  = "─" * 60

    print()
    print(sep_thick)
    print(f"  📮  PackageRadar CLI")
    print(sep_thick)
    print(f"  Tracking #: {result['tracking_number']}")
    print(f"  Courier   : {result['courier'].upper()}")
    print(f"  URL       : {result['url']}")
    print(sep_thin)

    if result.get("error"):
        print(f"\n  ❌  Error: {result['error']}\n")
        print(sep_thick)
        return

    # --- Current status ---
    sc    = result.get("status_class", "unknown")
    emoji = STATUS_CLASS_EMOJI.get(sc, "❓")
    status_text = result.get("status") or "Status unavailable"
    print(f"\n  {emoji}  Current Status")
    print(f"     {status_text}\n")
    print(sep_thin)

    # --- Updates ---
    updates = result.get("updates", [])
    if not updates:
        print("\n  No tracking updates available.\n")
    else:
        n = len(updates)
        label = f"Last {n} Update{'s' if n != 1 else ''}"
        print(f"\n  🕐  {label}\n")

        for i, upd in enumerate(updates, 1):
            dt       = format_datetime(upd.get("datetime", ""))
            status   = upd.get("status", "")
            location = upd.get("location", "")

            bullet = "▶" if i == 1 else "·"
            print(f"  {bullet}  [{dt}]")
            print(f"       {status}")
            if location:
                print(f"       📍 {location}")
            if i < n:
                print()

    print()
    print(sep_thick)
    print()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="track",
        description=(
            "Track a package on packageradar.com.\n"
            "Supports USPS, UPS, FedEx, DHL, and many more couriers."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s 9334610597205137906167
  %(prog)s 9334610597205137906167 --courier usps
  %(prog)s 1Z999AA10123456784 --courier ups
  %(prog)s 9334610597205137906167 --updates 3
  %(prog)s 9334610597205137906167 --json
        """,
    )
    parser.add_argument(
        "tracking_number",
        help="The package tracking number.",
    )
    parser.add_argument(
        "--courier", "-c",
        default=DEFAULT_COURIER,
        metavar="COURIER",
        help=f"Courier slug as used on packageradar.com (default: {DEFAULT_COURIER}). "
             "Examples: usps, ups, fedex, dhl, amazon.",
    )
    parser.add_argument(
        "--updates", "-u",
        type=int,
        default=DEFAULT_UPDATES,
        metavar="N",
        help=f"Maximum number of recent updates to display (default: {DEFAULT_UPDATES}, max: 20).",
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        help="Output raw JSON instead of formatted text.",
    )
    parser.add_argument(
        "--headful",
        action="store_true",
        help="Run browser in visible (non-headless) mode. Useful for debugging.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # Validate inputs
    tracking_number = args.tracking_number.strip()
    if not tracking_number:
        parser.error("Tracking number cannot be empty.")

    max_updates = max(1, min(args.updates, 20))  # clamp between 1 and 20

    # --- Run scraper ---
    if not args.json:
        print(f"\n  ⏳  Fetching tracking info for {tracking_number}...")

    result = scrape_tracking(tracking_number, args.courier, max_updates, headful=args.headful)

    # --- Output ---
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_result(result, max_updates)

    # Exit with non-zero code on error
    if result.get("error"):
        sys.exit(1)


if __name__ == "__main__":
    main()
