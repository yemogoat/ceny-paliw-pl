import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JSON_PATH = DATA_DIR / "ceny.json"
CSV_PATH = DATA_DIR / "log.csv"

URLS = ["https://cenycpn.pl/", "https://monitorpaliw.pl/"]


def parse_price(text: str) -> float | None:
    m = re.search(r"(\d+[.,]\d{2})", text.replace("\xa0", " "))
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    return round(val, 2) if 3.0 <= val <= 12.0 else None


def parse_date(text: str) -> str | None:
    t = text.strip()
    m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m_iso:
        return m_iso.group(0)
    m_pl = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", t)
    if m_pl:
        d, m, y = m_pl.groups()
        return f"{y}-{m}-{d}"
    return None


def extract_rows_from_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 4:
            continue
        date = next((parse_date(c) for c in cells if parse_date(c)), None)
        prices = [parse_price(c) for c in cells if parse_price(c) is not None]
        if date and len(prices) >= 3:
            found.append({
                "date": date,
                "pb95": prices[0],
                "pb98": prices[1],
                "on": prices[2],
                "on_plus": prices[3] if len(prices) >= 4 else None,
            })
    return found


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state = (
        json.loads(JSON_PATH.read_text(encoding="utf-8"))
        if JSON_PATH.exists()
        else {"updated_at": None, "source": "backfill", "current": None, "history": []}
    )

    by_date = {r["date"]: r for r in state.get("history", []) if r.get("date")}
    added = 0

    for url in URLS:
        try:
            resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            rows = extract_rows_from_html(resp.text)
            for row in rows:
                if row["date"] not in by_date:
                    by_date[row["date"]] = row
                    added += 1
            if rows:
                print(f"[INFO] {url}: znaleziono {len(rows)} wierszy tabeli")
                break
        except Exception as exc:
            print(f"[WARN] {url}: {exc}")

    if added == 0:
        print("[WARN] Nie znaleziono nowych wierszy historycznych w tabelach HTML.")
        return

    history = sorted(by_date.values(), key=lambda r: r["date"])
    # Zachowaj ostatnie 35 dni, albo usuń to cięcie jeśli chcesz całą historię
    history = history[-35:]

    state["history"] = history
    state["current"] = history[-1]
    state["updated_at"] = datetime.now(timezone.utc).isoformat()

    JSON_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["date", "pb95", "pb98", "on", "on_plus"])
        for r in history:
            w.writerow([r["date"], r["pb95"], r["pb98"], r["on"], r.get("on_plus", "")])

    print(f"[OK] Dopisano {added} nowych dni. Łącznie w historii: {len(history)}.")


if __name__ == "__main__":
    main()
