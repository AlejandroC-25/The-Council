"""Market data from yfinance: splits, price snapshot and balance-sheet fallbacks."""
from datetime import date

import pandas as pd
import yfinance as yf

# yfinance row -> SEC concepts it aggregates. Used only when EVERY listed concept is
# missing for that date: the total goes into the first concept, the rest are set to 0.
BALANCE_FALLBACKS = {
    "Cash And Cash Equivalents": ["cash"],
    "Other Short Term Investments": ["short_term_investments", "marketable_securities"],
    "Current Assets": ["current_assets"],
    "Total Assets": ["total_assets"],
    "Current Liabilities": ["current_liabilities"],
    "Current Debt": ["current_debt", "short_term_borrowings"],
    "Long Term Debt": ["long_term_debt"],
    "Stockholders Equity": ["equity"],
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


def balance_fallback(balance_sheet, row, period_end, tolerance_days=10):
    """yfinance value of a balance-sheet row near the SEC period end."""
    if row not in balance_sheet.index:
        return None
    target = date.fromisoformat(period_end)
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