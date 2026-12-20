"""SEC EDGAR client: ticker -> CIK, company facts, annual series and latest values."""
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

# concept -> (primary XBRL tags in priority order, unit, kind)
# kind "duration": full-year flow; kind "instant": value at period end.
# Liquidity and debt are split into components that are ADDED, never alternatives.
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
    # Balance sheet: liquidity components
    "cash": (["CashAndCashEquivalentsAtCarryingValue"], "USD", "instant"),
    "short_term_investments": (["OtherShortTermInvestments", "ShortTermInvestments"], "USD", "instant"),
    "marketable_securities": (["MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                               "DebtSecuritiesCurrent"], "USD", "instant"),
    # Balance sheet: totals
    "current_assets": (["AssetsCurrent"], "USD", "instant"),
    "total_assets": (["Assets"], "USD", "instant"),
    "current_liabilities": (["LiabilitiesCurrent"], "USD", "instant"),
    # Balance sheet: debt components
    "current_debt": (["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"], "USD", "instant"),
    "short_term_borrowings": (["ShortTermBorrowings", "CommercialPaper"], "USD", "instant"),
    "long_term_debt": (["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"], "USD", "instant"),
    "equity": (["StockholdersEquity"], "USD", "instant"),
}

# Last-resort tags with a slightly different definition; used only where primary tags have no value
FALLBACK_TAGS = {
    "depreciation_amortization": ["Depreciation"],  # excludes amortization
    "marketable_securities": ["MarketableSecurities"],  # may include non-current holdings
    "equity": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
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

def company_list():
    """[(ticker, name)] for every company in the SEC list, for search boxes."""
    data = _get_json(TICKERS_URL, "company_tickers.json", max_age_hours=24 * 7)
    return sorted({(row["ticker"].upper(), row["title"]) for row in data.values()})


def company_facts(cik):
    return _get_json(FACTS_URL.format(cik=cik), f"facts_{cik}.json")


def _days_between(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _entries(facts, tag, unit):
    return facts["facts"].get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit, [])


def _annual_entries(facts, tag, unit, kind):
    """Annual values reported in 10-K filings, latest filing wins."""
    annual = {}
    for e in _entries(facts, tag, unit):
        if e.get("form") != "10-K":
            continue
        if kind == "duration":
            if "start" not in e or not 350 <= _days_between(e["start"], e["end"]) <= 380:
                continue
        elif "start" in e:
            continue
        previous = annual.get(e["end"])
        if previous is None or e["filed"] > previous["filed"]:
            annual[e["end"]] = e
    return annual


def annual_series(facts, tags, unit="USD", kind="duration", years=5, fallback=()):
    """Primary tags: the one with the most recent data wins, the others fill gaps.
    Fallback tags only fill years the primary tags leave empty.
    Returns {fiscal_year_end: (value, tag, filed)}."""
    def ranked(tag_list):
        per_tag = [(tag, _annual_entries(facts, tag, unit, kind)) for tag in tag_list]
        per_tag = [(tag, entries) for tag, entries in per_tag if entries]
        per_tag.sort(key=lambda item: max(item[1]), reverse=True)  # stable: ties keep priority
        return per_tag

    merged = {}
    for tag, entries in ranked(tags) + ranked(fallback):
        for end, entry in entries.items():
            merged.setdefault(end, (entry["val"], tag, entry["filed"]))
    return {end: merged[end] for end in sorted(merged)[-years:]}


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


def latest_for_concept(facts, concept, fy_end):
    """Latest value from primary tags; fallback tags win only if they reach a more recent period."""
    tags, unit, kind = CONCEPTS[concept]
    candidates = [latest_value(facts, tags, unit, kind, fy_end)]
    if concept in FALLBACK_TAGS:
        candidates.append(latest_value(facts, FALLBACK_TAGS[concept], unit, kind, fy_end))
    candidates = [c for c in candidates if c]
    return max(candidates, key=lambda c: c[2]) if candidates else None  # ties keep primary


def load_company(ticker, years=5):
    cik, name = ticker_to_cik(ticker)
    facts = company_facts(cik)
    data = {concept: annual_series(facts, tags, unit, kind, years, FALLBACK_TAGS.get(concept, ()))
            for concept, (tags, unit, kind) in CONCEPTS.items()}
    return name, cik, data


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    name, cik, data = load_company(ticker)
    print(f"{name} ({ticker})  CIK {cik}\n\nTags used (most recent year)")
    for concept, series in data.items():
        tag = series[max(series)][1] if series else "MISSING"
        print(f"  {concept:<26} {tag}")