"""
Downloads the full ACN-Data session dataset (Caltech + JPL sites) from the
Caltech Adaptive Charging Network API and saves it as JSON.

API docs: https://acnportal.readthedocs.io/en/latest/acndata/data_client.html
Auth: HTTP Basic Auth using the token as username, blank password.

Deep offset pagination (page 60+) reliably 502s on Caltech's server, so
instead of one long paginated pull per site, this fetches month-by-month
using the connectionTime range filter ("where" query). Each month is a
small, shallow query that starts at page 1 - this avoids the deep-offset
instability entirely. Progress is saved after every completed month, so
reruns resume from the first incomplete month per site.
"""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests

TOKEN = "isGClh3zJZ8csDX3U4Oec8_C6joIzP_RgSTH2-fKaAM"
BASE_URL = "https://ev.caltech.edu/api/v1/"
SITES = ["caltech", "jpl"]
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
RETRYABLE_STATUS = {502, 503, 504}

# ACN-Data sessions run from 2018 through the present.
START_YEAR, START_MONTH = 2018, 1

session = requests.Session()
session.auth = (TOKEN, "")


def http_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")


def month_range(year: int, month: int):
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + 1, 1, 1, tzinfo=timezone.utc) if month == 12 \
        else datetime(year, month + 1, 1, tzinfo=timezone.utc)
    return start, end


def all_months(from_year: int, from_month: int):
    now = datetime.now(timezone.utc)
    y, m = from_year, from_month
    while (y, m) <= (now.year, now.month):
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1


def fetch_url(url: str, params=None):
    for attempt in range(1, 7):
        try:
            resp = session.get(url, params=params, timeout=60)
            if resp.status_code in RETRYABLE_STATUS:
                raise requests.exceptions.HTTPError(f"{resp.status_code} retryable")
            return resp
        except requests.exceptions.RequestException as e:
            wait = min(2 ** attempt, 30)
            print(f"    attempt {attempt} failed ({e}); retrying in {wait}s")
            time.sleep(wait)
    return None  # gave up


def fetch_month(site: str, year: int, month: int) -> list[dict]:
    start, end = month_range(year, month)
    cond = f'connectionTime >= "{http_date(start)}" and connectionTime <= "{http_date(end)}"'
    url = BASE_URL + "sessions/" + site
    params = {"where": cond, "max_results": 100, "sort": "connectionTime"}

    items = []
    while url:
        resp = fetch_url(url, params)
        params = None
        if resp is None:
            print(f"  [{site}] {year}-{month:02d} gave up after retries "
                  f"({len(items)} collected so far this month)")
            break
        if resp.status_code == 401:
            raise SystemExit("401 Unauthorized — token was rejected.")
        if resp.status_code == 404:
            break
        resp.raise_for_status()

        payload = resp.json()
        batch = payload.get("_items", [])
        items.extend(batch)

        next_link = payload.get("_links", {}).get("next")
        url = urljoin(BASE_URL, next_link["href"]) if next_link else None
        time.sleep(0.1)

    return items


def load_progress(site: str):
    path = OUT_DIR / f"{site}_sessions.json"
    meta_path = OUT_DIR / f"{site}_progress.json"
    items = []
    done_months = set()
    if path.exists():
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
    if meta_path.exists():
        with open(meta_path, encoding="utf-8") as f:
            done_months = set(tuple(x) for x in json.load(f))
    return items, done_months


def save_progress(site: str, items: list, done_months: set):
    with open(OUT_DIR / f"{site}_sessions.json", "w", encoding="utf-8") as f:
        json.dump(items, f, default=str)
    with open(OUT_DIR / f"{site}_progress.json", "w", encoding="utf-8") as f:
        json.dump(sorted(list(done_months)), f)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for site in SITES:
        print(f"\nFetching site: {site}")
        items, done_months = load_progress(site)
        if done_months:
            print(f"  resuming: {len(items)} sessions already saved, "
                  f"{len(done_months)} months already done")

        seen_ids = {it.get("_id") for it in items if it.get("_id")}

        for year, month in all_months(START_YEAR, START_MONTH):
            if (year, month) in done_months:
                continue
            month_items = fetch_month(site, year, month)
            new_items = [it for it in month_items if it.get("_id") not in seen_ids]
            for it in new_items:
                seen_ids.add(it.get("_id"))
            items.extend(new_items)
            done_months.add((year, month))
            save_progress(site, items, done_months)
            print(f"  [{site}] {year}-{month:02d}: +{len(new_items)} new "
                  f"of {len(month_items)} fetched (total {len(items)})")

        print(f"  DONE [{site}]: {len(items)} sessions total")


if __name__ == "__main__":
    main()
