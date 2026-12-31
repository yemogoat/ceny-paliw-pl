import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JSON_PATH = DATA_DIR / "ceny.json"
CSV_PATH = DATA_DIR / "log.csv"

URLS = [
    "https://cenycpn.pl/",
    "https://cenycpn.pl/historia",
]

EMBEDDED_HISTORY = [
    {"date": "2026-12-25", "pb95": 5.93, "pb98": 6.57, "on": 6.97, "on_plus": None},
    {"date": "2026-12-26", "pb95": 5.93, "pb98": 6.57, "on": 6.97, "on_plus": None},
    {"date": "2026-12-27", "pb95": 5.93, "pb98": 6.57, "on": 6.97, "on_plus": None},
    {"date": "2026-12-28", "pb95": 5.93, "pb98": 6.57, "on": 6.97, "on_plus": None},
    {"date": "2026-12-29", "pb95": 5.92, "pb98": 6.55, "on": 6.91, "on_plus": None},
    {"date": "2026-12-30", "pb95": 5.92, "pb98": 6.55, "on": 6.91, "on_plus": None},
    {"date": "2026-12-31", "pb95": 5.92, "pb98": 6.55, "on": 6.82, "on_plus": None},
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) "
        "Gecko/20100101 Firefox/133.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}


def parse_price(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"(\d+[.,]\d{2})", str(text).replace("\xa0", " "))
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    return round(val, 2) if 3.0 <= val <= 12.0 else None


def extract_cenycpn_cards(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    results: dict[str, dict] = {}

    for link in soup.find_all("a", href=True):
        m_date = re.search(r"/ceny-paliw/(\d{4}-\d{2}-\d{2})", link["href"])
        if not m_date:
            continue
        date = m_date.group(1)
        text = " ".join(link.get_text(" ", strip=True).split())

        m_95 = re.search(r"Pb95\s+(\d+[.,]\d{2})", text, re.I)
        m_on = re.search(r"\bON\b\s+(\d+[.,]\d{2})", text)
        m_98 = re.search(r"Pb98\s+(\d+[.,]\d{2})", text, re.I)

        pb95 = parse_price(m_95.group(1)) if m_95 else None
        on = parse_price(m_on.group(1)) if m_on else None
        pb98 = parse_price(m_98.group(1)) if m_98 else None

        if pb95 is not None and on is not None and pb98 is not None:
            results[date] = {
                "date": date,
                "pb95": pb95,
                "pb98": pb98,
                "on": on,
                "on_plus": None,
            }

    return [results[d] for d in sorted(results)]


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state = (
        json.loads(JSON_PATH.read_text(encoding="utf-8"))
        if JSON_PATH.exists()
        else {"updated_at": None, "source": "https://cenycpn.pl/", "current": None, "history": []}
    )

    by_date = {r["date"]: r for r in state.get("history", []) if r.get("date")}
    added = 0
    fetched_any = False

    for url in URLS:
        try:
            resp = requests.get(url, timeout=20, headers=HEADERS)
            resp.raise_for_status()
            rows = extract_cenycpn_cards(resp.text)
            print(f"[INFO] {url}: status={resp.status_code}, cards={len(rows)}")
            for row in rows:
                if row["date"] not in by_date:
                    added += 1
                by_date[row["date"]] = row
                fetched_any = True
        except Exception as exc:
            print(f"[WARN] {url}: {exc}")

    seed_enabled = (os.environ.get("SEED_EMBEDDED", "1").strip().lower() in ("1", "true", "yes"))
    if seed_enabled and (not fetched_any or len(by_date) < len(EMBEDDED_HISTORY)):
        seeded = 0
        for row in EMBEDDED_HISTORY:
            if row["date"] not in by_date:
                by_date[row["date"]] = row
                seeded += 1
        print(f"[INFO] Zasiano z EMBEDDED_HISTORY: +{seeded} nowych dni.")
        added += seeded

    if not by_date:
        print("[WARN] Brak danych do zapisania.")
        return

    history = sorted(by_date.values(), key=lambda r: r["date"])[-35:]
    state["history"] = history
    state["current"] = history[-1]
    state["updated_at"] = datetime.now(timezone.utc).isoformat()

    JSON_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["date", "pb95", "pb98", "on", "on_plus"])
        for r in history:
            w.writerow([r["date"], r["pb95"], r["pb98"], r["on"], r.get("on_plus", "")])

    print(f"[OK] Dodano {added} nowych dni. Łącznie w historii: {len(history)}.")


if __name__ == "__main__":
    main()
