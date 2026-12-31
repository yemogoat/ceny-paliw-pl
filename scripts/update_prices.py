import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JSON_PATH = DATA_DIR / "ceny.json"
CSV_PATH = DATA_DIR / "log.csv"

# Najpierw ewentualny URL z env/inputs, potem źródła zapasowe
SOURCE_URLS = [
    url
    for url in [
        os.environ.get("PRICE_SOURCE_URL", "").strip(),
        "https://monitorpaliw.pl/",
        "https://cenycpn.pl/",
    ]
    if url
]


def parse_price(text: str | None) -> float | None:
    if not text:
        return None
    match = re.search(r"(\d+[.,]\d{2})", str(text).replace("\xa0", " ").strip())
    if not match:
        return None
    val = float(match.group(1).replace(",", "."))
    if 3.0 <= val <= 12.0:
        return round(val, 2)
    return None


def parse_date_or_today(raw_date: str | None, now_warsaw: datetime) -> str:
    candidate = (raw_date or "").strip()
    if not candidate:
        return now_warsaw.strftime("%Y-%m-%d")
    datetime.strptime(candidate, "%Y-%m-%d")
    return candidate


def manual_prices_from_env() -> dict | None:
    pb95 = parse_price(os.environ.get("MANUAL_PB95"))
    pb98 = parse_price(os.environ.get("MANUAL_PB98"))
    on = parse_price(os.environ.get("MANUAL_ON"))
    on_plus_raw = (os.environ.get("MANUAL_ON_PLUS") or "").strip()
    on_plus = parse_price(on_plus_raw) if on_plus_raw else None

    if pb95 is not None and pb98 is not None and on is not None:
        return {
            "pb95": pb95,
            "pb98": pb98,
            "on": on,
            "on_plus": on_plus,
        }
    return None


def fetch_prices_from_html(html: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())

    patterns = {
        "pb95": r"(?:pb\s*95|95)\D{0,15}(\d+[.,]\d{2})",
        "pb98": r"(?:pb\s*98|98)\D{0,15}(\d+[.,]\d{2})",
        "on": r"(?<!\w)on(?!\s*\+)\D{0,15}(\d+[.,]\d{2})",
        "on_plus": r"on\s*\+\D{0,15}(\d+[.,]\d{2})",
    }

    found = {}
    for key, pat in patterns.items():
        m = re.search(pat, text, flags=re.IGNORECASE)
        found[key] = parse_price(m.group(1)) if m else None

    if found["pb95"] is None or found["pb98"] is None or found["on"] is None:
        return None
    return found


def load_existing_json() -> dict:
    if JSON_PATH.exists():
        return json.loads(JSON_PATH.read_text(encoding="utf-8"))
    return {
        "updated_at": None,
        "source": "Ministerstwo Energii (CPN)",
        "current": {"date": None, "pb95": None, "pb98": None, "on": None, "on_plus": None},
        "history": [],
    }


def save_csv(history: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["date", "pb95", "pb98", "on", "on_plus"])
        for row in history:
            writer.writerow([
                row.get("date", ""),
                row.get("pb95", ""),
                row.get("pb98", ""),
                row.get("on", ""),
                row.get("on_plus", ""),
            ])


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state = load_existing_json()
    now_warsaw = datetime.now(ZoneInfo("Europe/Warsaw"))
    target_date = parse_date_or_today(os.environ.get("MANUAL_DATE"), now_warsaw)

    manual = manual_prices_from_env()
    if manual is not None:
        parsed = manual
        used_url = "manual_workflow_dispatch"
    else:
        parsed = None
        used_url = None
        seen_urls = set()
        for url in SOURCE_URLS:
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            try:
                resp = requests.get(
                    url,
                    timeout=20,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; ceny-paliw-pl/1.0)"},
                )
                resp.raise_for_status()
                candidate = fetch_prices_from_html(resp.text)
                if candidate:
                    parsed = candidate
                    used_url = url
                    break
            except Exception as exc:
                print(f"[WARN] Nie udalo sie pobrac/sparsowac {url}: {exc}")

    if not parsed:
        raise RuntimeError(
            "Nie udalo sie odczytac kompletu cen (Pb95, Pb98, ON). "
            "Ustaw zmienna PRICE_SOURCE_URL albo podaj reczne ceny w workflow_dispatch."
        )

    entry = {
        "date": target_date,
        "pb95": parsed["pb95"],
        "pb98": parsed["pb98"],
        "on": parsed["on"],
        "on_plus": parsed["on_plus"],
    }

    history = [r for r in state.get("history", []) if r.get("date") != target_date]
    history.append(entry)
    history.sort(key=lambda r: r.get("date", ""))

    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state["source"] = used_url or state.get("source", "Ministerstwo Energii (CPN)")
    state["current"] = entry
    state["history"] = history

    JSON_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_csv(history)
    print(f"[OK] Zapisano dane za {target_date} ({used_url}): {entry}")


if __name__ == "__main__":
    main()
