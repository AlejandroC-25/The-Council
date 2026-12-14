"""Market data from yfinance: splits, price snapshot and balance-sheet fallbacks."""
from datetime import date

import pandas as pd
import yfinance as yf

# concept -> yfinance balance-sheet row, used only when EDGAR has a gap
BALANCE_FALLBACKS = {
    "cash": "Cash And Cash Equivalents",
    "short_term_investments": "Other Short Term Investments",
    "current_assets": "Current Assets",
    "total_assets": "Total Assets",
    "current_liabilities": "Current Liabilities",
    "short_term_debt": "Current Debt",
    "long_term_debt": "Long Term Debt",
    "equity": "Stockholders Equity",
}


def get_ticker(ticker):
    return yf.Ticker(ticker)


def split_events(yticker):
    return [(ts.date(), float(ratio)) for ts, ratio in yticker.splits.items()]


def split_factor(splits, filed):
    """Multiplier that restates a share count filed on `filed` to today's share basis."""
    filed_on = date.fromisoformat(filed)
    factor = 1.0
    for split_date, ratio in splits:
        if split_date > filed_on:
            factor *= ratio
    return factor


def balance_fallback(balance_sheet, concept, fiscal_end, tolerance_days=10):
    """yfinance value for a balance-sheet concept near the EDGAR fiscal year end."""
    row = BALANCE_FALLBACKS.get(concept)
    if row is None or row not in balance_sheet.index:
        return None
    target = date.fromisoformat(fiscal_end)
    for column in balance_sheet.columns:
        if abs((column.date() - target).days) <= tolerance_days:
            value = balance_sheet.at[row, column]
            return None if pd.isna(value) else float(value)
    return None


def price_snapshot(yticker):
    fi = yticker.fast_info
    return {
        "as_of": date.today().isoformat(),
        "price": float(fi.last_price),
        "market_cap": float(fi.market_cap),
        "shares": float(fi.shares),
    }