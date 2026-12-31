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

URLS = [
    "https://monitorpaliw.pl/",
    "https://cenycpn.pl/",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) "
        "Gecko/20100101 Firefox/133.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}


def parse_price(val) -> float | None:
    if isinstance(val, (int, float)):
        num = float(val)
        return round(num, 2) if 3.0 <= num <= 12.0 else None
    if not val:
        return None
    m = re.search(r"(\d+[.,]\d{2})", str(val).replace("\xa0", " "))
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    return round(num, 2) if 3.0 <= num <= 12.0 else None


def parse_date(val) -> str | None:
    if not val:
        return None
    s = str(val).strip()
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m_iso:
        return m_iso.group(0)
    m_pl = re.search(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", s)
    if m_pl:
        d, m, y = m_pl.groups()
        return f"{y}-{m}-{d}"
    return None


def extract_from_tables(soup: BeautifulSoup) -> list[dict]:
    rows = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 4:
            continue
        date = next((parse_date(c) for c in cells if parse_date(c)), None)
        prices = [parse_price(c) for c in cells if parse_price(c) is not None]
        if date and len(prices) >= 3:
            rows.append({
                "date": date,
                "pb95": prices[0],
                "pb98": prices[1],
                "on": prices[2],
                "on_plus": prices[3] if len(prices) >= 4 else None,
            })
    return rows


def extract_from_json_blobs(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    candidates = [s.string or s.get_text() or "" for s in soup.find_all("script")]
    candidates.append(html)

    found = []
    # Szukamy obiektów/krotek z datą i cenami paliw w osadzonych strukturach
    pattern = re.compile(
        r'"date"\s*:\s*"(\d{4}-\d{2}-\d{2})"[^}]{0,250}?'
        r'"pb95"\s*:\s*([0-9.]+|null)[^}]{0,120}?'
        r'"pb98"\s*:\s*([0-9.]+|null)[^}]{0,120}?'
        r'"on"\s*:\s*([0-9.]+|null)',
        re.IGNORECASE | re.DOTALL,
    )
    for blob in candidates:
        if "pb95" not in blob.lower():
            continue
        for m in pattern.finditer(blob):
            d, p95, p98, on = m.groups()
            prices = [parse_price(p95), parse_price(p98), parse_price(on)]
            if all(p is not None for p in prices):
                found.append({
                    "date": d,
                    "pb95": prices[0],
                    "pb98": prices[1],
                    "on": prices[2],
                    "on_plus": None,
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
            resp = requests.get(url, timeout=20, headers=HEADERS)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            rows = extract_from_tables(soup)
            if not rows:
                rows = extract_from_json_blobs(resp.text)

            print(
                f"[INFO] {url}: status={resp.status_code}, len={len(resp.text)}, "
                f"tables={len(soup.find_all('table'))}, rows={len(rows)}"
            )
            for row in rows:
                if row["date"] not in by_date:
                    by_date[row["date"]] = row
                    added += 1
            if rows:
                break
        except Exception as exc:
            print(f"[WARN] {url}: {exc}")

    if added == 0:
        print("[WARN] Brak nowych wierszy historycznych — źródło prawdopodobnie ładuje je przez XHR/API lub inny selektor.")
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

    print(f"[OK] Dopisano {added} nowych dni. Łącznie w historii: {len(history)}.")


if __name__ == "__main__":
    main()
