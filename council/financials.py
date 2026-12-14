"""Clean annual financials: EDGAR first, yfinance fallback, split-adjusted share data."""
import sys

import pandas as pd

from council.edgar import CONCEPTS, load_company
from council.market import (BALANCE_FALLBACKS, balance_fallback, get_ticker,
                            price_snapshot, split_events, split_factor)

# How a split changes each per-share concept
SPLIT_RULES = {"diluted_shares": "multiply", "eps_diluted": "divide"}


def build_financials(ticker, years=5):
    name, cik, data = load_company(ticker, years)
    yticker = get_ticker(ticker)
    splits = split_events(yticker)
    balance_sheet = yticker.balance_sheet
    ends = sorted({end for series in data.values() for end in series})[-years:]

    values, sources = {}, {}
    for concept, (_, _, kind) in CONCEPTS.items():
        series = data[concept]
        values[concept], sources[concept] = {}, {}
        for end in ends:
            if end in series:
                value, _, filed = series[end]
                factor = split_factor(splits, filed)
                rule = SPLIT_RULES.get(concept)
                if rule == "multiply":
                    value *= factor
                elif rule == "divide":
                    value /= factor
                values[concept][end] = value
                sources[concept][end] = "SEC" if factor == 1 or not rule else f"SEC, split x{factor:g}"
            elif kind == "instant" and concept in BALANCE_FALLBACKS:
                value = balance_fallback(balance_sheet, concept, end)
                if value is not None:
                    values[concept][end] = value
                    sources[concept][end] = "yfinance"

    return {"ticker": ticker.upper(), "name": name, "cik": cik, "ends": ends,
            "values": values, "sources": sources, "market": price_snapshot(yticker)}


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    fin = build_financials(ticker)
    ends = fin["ends"]
    print(f"{fin['name']} ({fin['ticker']})  CIK {fin['cik']}")

    rows = {}
    for concept, series in fin["values"].items():
        is_eps = concept == "eps_diluted"
        divisor = 1 if is_eps else 1e6
        fmt = "{:,.2f}" if is_eps else "{:,.0f}"
        rows[concept] = [fmt.format(series[end] / divisor) if end in series else "-" for end in ends]
    print("\nAnnual values (USD millions; shares in millions; EPS in USD)")
    print(pd.DataFrame(rows, index=ends).T.to_string())

    print("\nValues not taken directly from SEC filings")
    adjusted = [(c, e, s) for c, by_end in fin["sources"].items() for e, s in by_end.items() if s != "SEC"]
    for concept, end, source in adjusted or [("none", "", "")]:
        print(f"  {concept:<24} {end}  {source}")

    m = fin["market"]
    print(f"\nMarket ({m['as_of']}): price {m['price']:,.2f}  "
          f"market cap {m['market_cap'] / 1e9:,.0f} B  shares {m['shares'] / 1e6:,.0f} M")