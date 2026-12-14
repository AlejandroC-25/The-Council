"""Clean financials: EDGAR first, yfinance fallback, split-adjusted share data.
Annual series for growth, plus trailing twelve months and latest balance sheet."""
import sys

import pandas as pd

from council.edgar import CONCEPTS, company_facts, latest_value, load_company
from council.market import (BALANCE_FALLBACKS, balance_fallback, get_ticker,
                            price_snapshot, split_events, split_factor)

# How a split changes each per-share concept
SPLIT_RULES = {"diluted_shares": "multiply", "eps_diluted": "divide"}
# Weighted averages and per-share figures cannot be rolled forward; they stay annual
FY_ONLY = {"eps_diluted", "diluted_shares"}


def _annual(data, ends, splits, balance_sheet):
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
    return values, sources


def _latest(facts, fy_end, quarterly_balance):
    found = {concept: latest_value(facts, tags, unit, kind, fy_end=fy_end)
             for concept, (tags, unit, kind) in CONCEPTS.items() if concept not in FY_ONLY}
    period_end = max(item[2] for item in found.values() if item)
    values, sources = {}, {}
    for concept, item in found.items():
        kind = CONCEPTS[concept][2]
        if item and item[2] == period_end:
            values[concept], sources[concept] = item[0], "SEC"
            continue
        if kind == "instant":
            value = balance_fallback(quarterly_balance, concept, period_end)
            if value is not None:
                values[concept], sources[concept] = value, "yfinance"
                continue
        if item and kind == "duration":
            values[concept], sources[concept] = item[0], f"SEC, stale ({item[2]})"
        else:
            sources[concept] = "missing" + (f" (last SEC value {item[2]})" if item else "")
    return {"period_end": period_end, "values": values, "sources": sources}


def build_financials(ticker, years=5):
    name, cik, data = load_company(ticker, years)
    yticker = get_ticker(ticker)
    splits = split_events(yticker)
    ends = sorted({end for series in data.values() for end in series})[-years:]
    values, sources = _annual(data, ends, splits, yticker.balance_sheet)
    ttm = _latest(company_facts(cik), ends[-1], yticker.quarterly_balance_sheet)
    return {"ticker": ticker.upper(), "name": name, "cik": cik, "ends": ends,
            "values": values, "sources": sources, "ttm": ttm,
            "market": price_snapshot(yticker)}


def _fmt(concept, value):
    if value is None:
        return "-"
    return f"{value:,.2f}" if concept == "eps_diluted" else f"{value / 1e6:,.0f}"


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    fin = build_financials(ticker)
    ends = fin["ends"]
    print(f"{fin['name']} ({fin['ticker']})  CIK {fin['cik']}")

    rows = {c: [_fmt(c, s.get(e)) for e in ends] for c, s in fin["values"].items()}
    print("\nAnnual values (USD millions; shares in millions; EPS in USD)")
    print(pd.DataFrame(rows, index=ends).T.to_string())

    print("\nAnnual values not taken directly from SEC filings")
    adjusted = [(c, e, s) for c, by_end in fin["sources"].items() for e, s in by_end.items() if s != "SEC"]
    for concept, end, source in adjusted or [("none", "", "")]:
        print(f"  {concept:<24} {end}  {source}")

    ttm = fin["ttm"]
    print(f"\nLatest twelve months / latest balance, period ending {ttm['period_end']} (USD millions)")
    for concept, source in ttm["sources"].items():
        print(f"  {concept:<26} {_fmt(concept, ttm['values'].get(concept)):>10}  {source}")

    m = fin["market"]
    print(f"\nMarket ({m['as_of']}): price {m['price']:,.2f}  "
          f"market cap {m['market_cap'] / 1e9:,.0f} B  shares {m['shares'] / 1e6:,.0f} M")