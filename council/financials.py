"""Clean financials: EDGAR first, yfinance fallback, split-adjusted share data.
Annual series for growth, plus trailing twelve months and latest balance sheet."""
import sys

import pandas as pd

from council.edgar import CONCEPTS, FALLBACK_TAGS, company_facts, latest_for_concept, load_company
from council.market import (BALANCE_FALLBACKS, balance_fallback, get_ticker, next_earnings_date,
                            price_risk, price_snapshot, split_events, split_factor)

# How a split changes each per-share concept
SPLIT_RULES = {"diluted_shares": "multiply", "eps_diluted": "divide"}
# Weighted averages and per-share figures cannot be rolled forward; they stay annual
FY_ONLY = {"eps_diluted", "diluted_shares"}
FALLBACK_TAG_SET = {tag for tags in FALLBACK_TAGS.values() for tag in tags}
# Components that are ADDED to form a total; equal values in one group = same line tagged twice
ADDITIVE_GROUPS = [["short_term_investments", "marketable_securities"],
                   ["current_debt", "short_term_borrowings", "long_term_debt"]]


def _drop_duplicates(row_values, row_sources):
    """Keep the first component when two components of the same total have the identical value."""
    for group in ADDITIVE_GROUPS:
        seen = {}
        for concept in group:
            value = row_values.get(concept)
            if not value:
                continue
            if value in seen:
                row_values[concept] = 0.0
                row_sources[concept] = f"duplicate of {seen[value]}, set to 0"
            else:
                seen[value] = concept


def _sec_source(tag, factor=1.0, rule=None):
    source = "SEC"
    if tag in FALLBACK_TAG_SET:
        source += f", fallback tag {tag}"
    if rule and factor != 1:
        source += f", split x{factor:g}"
    return source


def _apply_fallbacks(row_values, row_sources, period_end, balance_sheet):
    """Fill balance-sheet groups where every component is missing, using yfinance."""
    for yf_row, concepts in BALANCE_FALLBACKS.items():
        if any(c in row_values for c in concepts):
            continue
        value = balance_fallback(balance_sheet, yf_row, period_end)
        if value is None:
            continue
        row_values[concepts[0]], row_sources[concepts[0]] = value, "yfinance"
        for other in concepts[1:]:
            row_values[other], row_sources[other] = 0.0, f"included in {concepts[0]} (yfinance)"


def _annual(data, ends, splits, balance_sheet):
    values = {concept: {} for concept in CONCEPTS}
    sources = {concept: {} for concept in CONCEPTS}
    for end in ends:
        row_values, row_sources = {}, {}
        for concept, series in data.items():
            if end not in series:
                continue
            value, tag, filed = series[end]
            rule = SPLIT_RULES.get(concept)
            factor = split_factor(splits, filed)
            if rule == "multiply":
                value *= factor
            elif rule == "divide":
                value /= factor
            row_values[concept], row_sources[concept] = value, _sec_source(tag, factor, rule)
            _drop_duplicates(row_values, row_sources)
        _apply_fallbacks(row_values, row_sources, end, balance_sheet)
        for concept, value in row_values.items():
            values[concept][end], sources[concept][end] = value, row_sources[concept]
    return values, sources


def _latest(facts, fy_end, quarterly_balance):
    found = {c: latest_for_concept(facts, c, fy_end) for c in CONCEPTS if c not in FY_ONLY}
    period_end = max(item[2] for item in found.values() if item)
    values, sources, stale = {}, {}, {}
    for concept, item in found.items():
        if item and item[2] == period_end:
            values[concept], sources[concept] = item[0], _sec_source(item[1])
        elif item and CONCEPTS[concept][2] == "duration":
            values[concept], sources[concept] = item[0], f"SEC, stale ({item[2]})"
        elif item:
            stale[concept] = item[2]  # old balance: never used
            _drop_duplicates(values, sources)
    _apply_fallbacks(values, sources, period_end, quarterly_balance)
    for concept in found:
        if concept not in values:
            sources[concept] = "missing" + (f" (last SEC value {stale[concept]})" if concept in stale else "")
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
            "market": price_snapshot(yticker), "risk": price_risk(yticker),
            "next_earnings": next_earnings_date(yticker)}

def build_financials(ticker, years=5, with_risk=True):
    name, cik, data = load_company(ticker, years)
    yticker = get_ticker(ticker)
    splits = split_events(yticker)
    ends = sorted({end for series in data.values() for end in series})[-years:]
    values, sources = _annual(data, ends, splits, yticker.balance_sheet)
    ttm = _latest(company_facts(cik), ends[-1], yticker.quarterly_balance_sheet)
    result = {"ticker": ticker.upper(), "name": name, "cik": cik, "ends": ends,
              "values": values, "sources": sources, "ttm": ttm,
              "market": price_snapshot(yticker)}


def build_financials(ticker, years=5, with_risk=True):
    name, cik, data = load_company(ticker, years)
    yticker = get_ticker(ticker)
    splits = split_events(yticker)
    ends = sorted({end for series in data.values() for end in series})[-years:]
    values, sources = _annual(data, ends, splits, yticker.balance_sheet)
    ttm = _latest(company_facts(cik), ends[-1], yticker.quarterly_balance_sheet)
    result = {"ticker": ticker.upper(), "name": name, "cik": cik, "ends": ends,
              "values": values, "sources": sources, "ttm": ttm,
              "market": price_snapshot(yticker)}
    if with_risk:
        result["risk"] = price_risk(yticker)
        result["next_earnings"] = next_earnings_date(yticker)
    return result


def _fmt(concept, value):
    if value is None:
        return "-"
    return f"{value:,.2f}" if concept == "eps_diluted" else f"{value / 1e6:,.0f}"


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    fin = build_financials(ticker)
    ends = fin["ends"]
    print(f"{fin['name']} ({fin['ticker']})  CIK {fin['cik']}")

    rows = {c: [_fmt(c, fin["values"][c].get(e)) for e in ends] for c in CONCEPTS}
    print("\nAnnual values (USD millions; shares in millions; EPS in USD)")
    print(pd.DataFrame(rows, index=ends).T.to_string())

    print("\nAnnual values not taken directly from SEC primary tags")
    adjusted = [(c, e, s) for c in CONCEPTS for e, s in fin["sources"][c].items() if s != "SEC"]
    for concept, end, source in adjusted or [("none", "", "")]:
        print(f"  {concept:<24} {end}  {source}")

    ttm = fin["ttm"]
    print(f"\nLatest twelve months / latest balance, period ending {ttm['period_end']} (USD millions)")
    for concept in CONCEPTS:
        if concept in FY_ONLY:
            continue
        print(f"  {concept:<26} {_fmt(concept, ttm['values'].get(concept)):>10}  {ttm['sources'][concept]}")

    m = fin["market"]
    print(f"\nMarket ({m['as_of']}): price {m['price']:,.2f}  "
          f"market cap {m['market_cap'] / 1e9:,.0f} B  shares {m['shares'] / 1e6:,.0f} M")

    r = fin["risk"]
    print(f"Risk (1y): return {r['return_1y']:.1%}  volatility {r['volatility_1y']:.1%}  "
          f"beta {r['beta_1y']:.2f}  max drawdown {r['max_drawdown_1y']:.1%}")
    print(f"Next earnings: {fin['next_earnings'] or 'not available'}")