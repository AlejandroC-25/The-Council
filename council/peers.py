"""Peer selection and median multiples, computed with the same pipeline as the target."""
import math
import statistics
import sys

import pandas as pd

from council.edgar import ticker_to_cik
from council.financials import build_financials
from council.market import get_ticker
from council.news import peers as finnhub_peers
from council.ratios import compute_ratios, format_metric

COMPARED = ["revenue_cagr", "operating_margin", "pe", "ev_to_ebitda", "ev_to_sales", "fcf_yield"]
MIN_MARKET_CAP = 2e9


def select_peers(ticker, target_market_cap, count=5):
    """Finnhub peers that file with the SEC and exceed the size floor, closest in size first."""
    candidates, skipped = [], []
    for symbol in dict.fromkeys(finnhub_peers(ticker)):  # removes repeats, keeps order
        try:
            ticker_to_cik(symbol)
        except ValueError:
            skipped.append((symbol, "not in SEC list"))
            continue
        try:
            market_cap = float(get_ticker(symbol).fast_info.market_cap)
        except Exception:
            skipped.append((symbol, "no market cap"))
            continue
        if market_cap < MIN_MARKET_CAP:
            skipped.append((symbol, f"market cap {market_cap / 1e9:.1f} B below 2 B floor"))
            continue
        candidates.append((abs(math.log(market_cap / target_market_cap)), symbol, market_cap))
    candidates.sort()
    skipped += [(s, f"further in size ({cap / 1e9:,.0f} B)") for _, s, cap in candidates[count:]]
    return [(s, cap) for _, s, cap in candidates[:count]], skipped


def peer_comparison(ticker, target_market_cap, count=5):
    chosen, skipped = select_peers(ticker, target_market_cap, count)
    metrics = {}
    for symbol, _ in chosen:
        try:
            metrics[symbol] = compute_ratios(build_financials(symbol, with_risk=False))["metrics"]
        except Exception as error:
            skipped.append((symbol, f"data error: {error}"))
    medians, counts = {}, {}
    for name in COMPARED:
        values = [m[name] for m in metrics.values() if m.get(name) is not None]
        medians[name] = statistics.median(values) if values else None
        counts[name] = len(values)
    return {"peers": metrics, "medians": medians, "counts": counts, "skipped": skipped}


if __name__ == "__main__":
    ticker = sys.argv[1].upper() if len(sys.argv) > 1 else "NVDA"
    target = build_financials(ticker, with_risk=False)
    target_metrics = compute_ratios(target)["metrics"]
    comparison = peer_comparison(ticker, target["market"]["market_cap"])

    columns = {ticker: target_metrics, **comparison["peers"]}
    table = {col: [format_metric(n, m.get(n)) for n in COMPARED] for col, m in columns.items()}
    table["median"] = [f"{format_metric(n, comparison['medians'][n])} (n={comparison['counts'][n]})"
                       for n in COMPARED]
    print(f"{ticker} vs peers (twelve-month basis)\n")
    print(pd.DataFrame(table, index=COMPARED).to_string())
    print("\nExcluded")
    for symbol, reason in comparison["skipped"] or [("none", "")]:
        print(f"  {symbol:<6} {reason}")