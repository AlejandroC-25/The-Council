import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("FINNHUB_API_KEY")
BASE_URL = "https://finnhub.io/api/v1"


def _get(path, **params):
    if not API_KEY:
        sys.exit("Set FINNHUB_API_KEY in .env")
    headers = {"X-Finnhub-Token": API_KEY}  # key in a header, never in the URL
    for attempt in range(3):
        response = requests.get(f"{BASE_URL}/{path}", params=params, headers=headers, timeout=30)
        if response.status_code != 429:
            break
        time.sleep(2 * (attempt + 1))  # free plan: 60 calls/minute
    response.raise_for_status()
    return response.json()


def company_news(ticker, name=None, days=90, windows=10):
    """One news item per time window, so coverage spans the whole period even when the
    free plan caps results per request. In each window, items naming the company win.
    Returns (items, unique_items_seen); the count is a lower bound because of the cap."""
    keywords = {ticker.lower()}
    if name:
        keywords.add(name.split()[0].lower().strip(",."))  # e.g. "NVIDIA CORP" -> "nvidia"

    def score(item):
        headline = (item.get("headline") or "").lower()
        summary = (item.get("summary") or "").lower()
        return 2 * any(k in headline for k in keywords) + any(k in summary for k in keywords)

    end = date.today()
    span = days / windows
    picked, seen = [], set()
    for i in range(windows):
        window_end = end - timedelta(days=round(i * span))
        window_start = end - timedelta(days=round((i + 1) * span) - 1)
        raw = _get("company-news", symbol=ticker.upper(),
                   **{"from": window_start.isoformat(), "to": window_end.isoformat()})
        candidates = []
        for item in raw:
            headline = (item.get("headline") or "").strip()
            key = headline.lower()[:60]
            if not key or key in seen:
                continue
            seen.add(key)
            candidates.append(item)
        if not candidates:
            continue
        best = max(candidates, key=lambda it: (score(it), it.get("datetime", 0)))
        picked.append({
            "date": datetime.fromtimestamp(best["datetime"], tz=timezone.utc).date().isoformat(),
            "source": best.get("source", ""),
            "headline": best["headline"].strip(),
            "summary": (best.get("summary") or "").strip()[:300],
            "url": best.get("url", ""),
        })
    return picked, len(seen)

def peers(ticker):
    """Finnhub's peer list (same sub-industry), without the company itself."""
    return [p for p in _get("stock/peers", symbol=ticker.upper()) if p.upper() != ticker.upper()]


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    from council.edgar import ticker_to_cik
    _, name = ticker_to_cik(ticker)
    items, total = company_news(ticker, name)
    print(f"{ticker.upper()} ({name}): at least {total} unique news items in the last 90 days, "
          f"showing {len(items)}\n")
    for n in items:
        print(f"{n['date']}  [{n['source']}]  {n['headline']}")
        if n["summary"]:
            print(f"    {n['summary'][:160]}")
    print(f"\nFinnhub peers: {', '.join(peers(ticker))}")