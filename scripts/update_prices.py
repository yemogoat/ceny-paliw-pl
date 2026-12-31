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

DEFAULT_URLS = [
    os.environ.get("PRICE_SOURCE_URL", "").strip(),
    "https://www.gov.pl/",
]


def parse_price(text: str) -> float | None:
    match = re.search(r"(\d+[.,]\d{2})", text.replace("\xa0", " "))
    if not match:
        return None
    val = float(match.group(1).replace(",", "."))
    if 3.0 <= val <= 12.0:
        return round(val, 2)
    return None


def fetch_prices_from_html(html: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())

    # Szukamy wzorców typu "Pb95: 5,92", "ON 6,82", "ON+ 7,10" jeśli strona ma je wprost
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
    today_str = now_warsaw.strftime("%Y-%m-%d")

    parsed = None
    used_url = None

    for url in DEFAULT_URLS:
        if not url:
            continue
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
            print(f"[WARN] Nie udało się pobrać/sparsować {url}: {exc}")

    if not parsed:
        raise RuntimeError(
            "Nie udało się automatycznie odczytać kompletu cen (Pb95, Pb98, ON). "
            "Ustaw zmienną PRICE_SOURCE_URL w Actions lub doprecyzuj selektor parsera."
        )

    entry = {
        "date": today_str,
        "pb95": parsed["pb95"],
        "pb98": parsed["pb98"],
        "on": parsed["on"],
        "on_plus": parsed["on_plus"],
    }

    history = [r for r in state.get("history", []) if r.get("date") != today_str]
    history.append(entry)
    history.sort(key=lambda r: r.get("date", ""))

    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state["source"] = used_url or state.get("source", "Ministerstwo Energii (CPN)")
    state["current"] = entry
    state["history"] = history

    JSON_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_csv(history)
    print(f"[OK] Zapisano dane za {today_str}: {entry}")


if __name__ == "__main__":
    main()
