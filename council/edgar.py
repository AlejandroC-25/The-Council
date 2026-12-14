"""SEC EDGAR client: ticker -> CIK, company facts and annual series."""
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()
USER_AGENT = os.getenv("SEC_USER_AGENT")
CACHE_DIR = Path("data/cache")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

# concept -> (candidate XBRL tags in priority order, unit, kind)
# kind "duration": full-year flow (income statement, cash flow)
# kind "instant": value at fiscal year end (balance sheet)
CONCEPTS = {
    # Income statement
    "revenue": (["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"], "USD", "duration"),
    "gross_profit": (["GrossProfit"], "USD", "duration"),
    "operating_income": (["OperatingIncomeLoss"], "USD", "duration"),
    "pretax_income": (["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                       "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"], "USD", "duration"),
    "income_tax": (["IncomeTaxExpenseBenefit"], "USD", "duration"),
    "net_income": (["NetIncomeLoss"], "USD", "duration"),
    "interest_expense": (["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"], "USD", "duration"),
    "eps_diluted": (["EarningsPerShareDiluted"], "USD/shares", "duration"),
    "diluted_shares": (["WeightedAverageNumberOfDilutedSharesOutstanding"], "shares", "duration"),
    # Cash flow
    "depreciation_amortization": (["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                                   "DepreciationAmortizationAndAccretionNet"], "USD", "duration"),
    "operating_cash_flow": (["NetCashProvidedByUsedInOperatingActivities"], "USD", "duration"),
    "capex": (["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"], "USD", "duration"),
    # Balance sheet
    "cash": (["CashAndCashEquivalentsAtCarryingValue"], "USD", "instant"),
    "short_term_investments": (["MarketableSecuritiesCurrent", "ShortTermInvestments",
                                "AvailableForSaleSecuritiesDebtSecuritiesCurrent"], "USD", "instant"),
    "current_assets": (["AssetsCurrent"], "USD", "instant"),
    "total_assets": (["Assets"], "USD", "instant"),
    "current_liabilities": (["LiabilitiesCurrent"], "USD", "instant"),
    "short_term_debt": (["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"], "USD", "instant"),
    "long_term_debt": (["LongTermDebtNoncurrent", "LongTermDebt"], "USD", "instant"),
    "equity": (["StockholdersEquity"], "USD", "instant"),
    "short_term_investments": (["MarketableSecuritiesCurrent", "ShortTermInvestments",
                                "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                                "DebtSecuritiesCurrent"], "USD", "instant"),
}


def _get_json(url, cache_name, max_age_hours=24):
    """Download JSON from the SEC, reusing a local copy if it is recent."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / cache_name
    if path.exists() and time.time() - path.stat().st_mtime < max_age_hours * 3600:
        return json.loads(path.read_text())
    if not USER_AGENT:
        sys.exit("Set SEC_USER_AGENT in .env, e.g. 'Your Name you@email.com'")
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    path.write_text(response.text)
    time.sleep(0.2)  # stay well under the SEC's fair-access limit
    return response.json()


def ticker_to_cik(ticker):
    data = _get_json(TICKERS_URL, "company_tickers.json", max_age_hours=24 * 7)
    for row in data.values():
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10), row["title"]
    raise ValueError(f"Ticker {ticker} not found in the SEC list")


def company_facts(cik):
    return _get_json(FACTS_URL.format(cik=cik), f"facts_{cik}.json")


def _annual_entries(facts, tag, unit, kind):
    """Annual values reported in 10-K filings, latest filing wins."""
    entries = facts["facts"].get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit, [])
    annual = {}
    for e in entries:
        if e.get("form") != "10-K":
            continue
        if kind == "duration":
            if "start" not in e:
                continue
            days = (date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])).days
            if not 350 <= days <= 380:
                continue
        elif "start" in e:
            continue
        previous = annual.get(e["end"])
        if previous is None or e["filed"] > previous["filed"]:
            annual[e["end"]] = e
    return annual


def annual_series(facts, tags, unit="USD", kind="duration", years=5):
    """Tag with the most recent data wins; other tags only fill gaps.
    Returns {fiscal_year_end: (value, tag)}."""
    per_tag = [(tag, _annual_entries(facts, tag, unit, kind)) for tag in tags]
    per_tag = [(tag, entries) for tag, entries in per_tag if entries]
    per_tag.sort(key=lambda item: max(item[1]), reverse=True)  # stable: ties keep priority order
    merged = {}
    for tag, entries in per_tag:
        for end, entry in entries.items():
                merged.setdefault(end, (entry["val"], tag, entry["filed"]))
    return {end: merged[end] for end in sorted(merged)[-years:]}

def _days_between(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _entries(facts, tag, unit):
    return facts["facts"].get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit, [])


def latest_value(facts, tags, unit="USD", kind="duration", fy_end=None):
    """Most recent figure: trailing twelve months for flows, latest balance for instants.
    TTM = last fiscal year + current year-to-date - prior year-to-date.
    Returns (value, tag, period_end, filed) or None."""
    if kind == "instant":
        best = None
        for tag in tags:
            for e in _entries(facts, tag, unit):
                if e.get("form") in ("10-K", "10-Q") and "start" not in e:
                    key = (e["end"], e["filed"])
                    if best is None or key > best[0]:
                        best = (key, (e["val"], tag, e["end"], e["filed"]))
        return best[1] if best else None

    for tag in tags:
        annual = _annual_entries(facts, tag, unit, "duration").get(fy_end)
        if annual is None:
            continue
        entries = _entries(facts, tag, unit)
        year_to_date = [e for e in entries
                        if e.get("form") == "10-Q" and "start" in e
                        and 1 <= _days_between(fy_end, e["start"]) <= 10]
        if not year_to_date:
            return annual["val"], tag, fy_end, annual["filed"]
        ytd = max(year_to_date, key=lambda e: (e["end"], e["filed"]))
        length = _days_between(ytd["start"], ytd["end"])
        prior = [e for e in entries
                 if "start" in e
                 and abs(_days_between(e["end"], ytd["end"]) - 364) <= 10
                 and abs(_days_between(e["start"], e["end"]) - length) <= 10]
        if not prior:
            continue
        prior_ytd = max(prior, key=lambda e: e["filed"])
        return annual["val"] + ytd["val"] - prior_ytd["val"], tag, ytd["end"], ytd["filed"]
    return None



def load_company(ticker, years=5):
    cik, name = ticker_to_cik(ticker)
    facts = company_facts(cik)
    data = {concept: annual_series(facts, tags, unit, kind, years)
            for concept, (tags, unit, kind) in CONCEPTS.items()}
    return name, cik, data


if __name__ == "__main__":
    import pandas as pd

    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    years = 5
    name, cik, data = load_company(ticker, years)
    print(f"{name} ({ticker})  CIK {cik}")

    columns = sorted({end for series in data.values() for end in series})[-years:]
    rows = {}
    for concept, series in data.items():
        is_eps = concept == "eps_diluted"
        divisor = 1 if is_eps else 1e6
        fmt = "{:,.2f}" if is_eps else "{:,.0f}"
        rows[concept] = [fmt.format(series[end][0] / divisor) if end in series else "-" for end in columns]

    print("\nAnnual values (USD millions; shares in millions; EPS in USD)")
    print(pd.DataFrame(rows, index=columns).T.to_string())

    print("\nTags used (most recent year)")
    for concept, series in data.items():
        tag = series[max(series)][1] if series else "MISSING"
        print(f"  {concept:<26} {tag}")