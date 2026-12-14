"""Dossier ratios computed from clean financials. Every formula is documented in FORMULAS."""
import sys

from council.financials import build_financials

FORMULAS = {
    "revenue_cagr": "(revenue_last / revenue_first) ** (1 / periods) - 1",
    "operating_income_cagr": "same CAGR formula on operating_income",
    "eps_cagr": "same CAGR formula on split-adjusted eps_diluted",
    "gross_margin": "gross_profit / revenue",
    "operating_margin": "operating_income / revenue",
    "net_margin": "net_income / revenue",
    "roe": "net_income / average(equity this year, equity last year)",
    "roic": "operating_income * (1 - tax_rate) / average(invested capital this year, last year); "
            "invested capital = equity + total debt - cash - short-term investments; "
            "tax_rate = income_tax / pretax_income (21% if outside 0-50%)",
    "net_debt_to_ebitda": "(total debt - cash - short-term investments) / (operating_income + D&A); negative = net cash",
    "current_ratio": "current_assets / current_liabilities",
    "interest_coverage": "operating_income / interest_expense",
    "free_cash_flow": "operating_cash_flow - capex",
    "fcf_margin": "free_cash_flow / revenue",
    "pe": "market_cap / net_income (n/a if net income <= 0)",
    "ev_to_ebitda": "enterprise value / EBITDA; EV = market_cap + total debt - cash - short-term investments",
    "ev_to_sales": "enterprise value / revenue",
    "fcf_yield": "free_cash_flow / market_cap",
    "cash_runway_months": "(cash + short-term investments) / -free_cash_flow * 12, only if FCF < 0",
    "non_operating_share": "(pretax_income - operating_income) / pretax_income; high = earnings rely on non-operating items",
    "liquidity": "cash + short_term_investments + marketable_securities (components are added)",
    "total_debt": "current_debt + short_term_borrowings + long_term_debt (components are added)",
}

GROUPS = {
    "Growth": ["revenue_cagr", "operating_income_cagr", "eps_cagr"],
    "Profitability": ["gross_margin", "operating_margin", "net_margin", "roe", "roic", "non_operating_share"],
    "Financial health": ["net_debt_to_ebitda", "current_ratio", "interest_coverage",
                         "free_cash_flow", "fcf_margin", "cash_runway_months"],
    "Valuation": ["pe", "ev_to_ebitda", "ev_to_sales", "fcf_yield"],
}
PERCENT = {"revenue_cagr", "operating_income_cagr", "eps_cagr", "gross_margin", "operating_margin",
           "net_margin", "roe", "roic", "fcf_margin", "fcf_yield", "non_operating_share"}
USD = {"free_cash_flow"}
MONTHS = {"cash_runway_months"}


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _cagr(first, last, periods):
    if first is None or last is None or first <= 0 or last <= 0 or periods <= 0:
        return None
    return (last / first) ** (1 / periods) - 1


def compute_ratios(fin, basis="ttm"):
    """basis "ttm": margins, returns, health and valuation on the latest twelve months and
    latest balance sheet. basis "fy": last full fiscal year. Growth is always fiscal-year based."""
    ends = fin["ends"]
    first, fy_last = ends[0], ends[-1]
    periods = len(ends) - 1
    values = {concept: dict(series) for concept, series in fin["values"].items()}
    if basis == "ttm":
        for concept, value in fin["ttm"]["values"].items():
            values[concept]["TTM"] = value
        last, prev = "TTM", fy_last
        label = f"twelve months to {fin['ttm']['period_end']}"
    else:
        last, prev = fy_last, ends[-2]
        label = f"fiscal year ending {fy_last}"
    notes = []

    def get(concept, end=last):
        return values[concept].get(end)

    def total_debt(end):
        parts = [get(c, end) for c in ("current_debt", "short_term_borrowings", "long_term_debt")]
        if all(p is None for p in parts):
            notes.append(f"No debt reported for {end}; assumed 0")
        return sum(p or 0 for p in parts)

    def liquidity(end):
        cash = get("cash", end)
        if cash is None:
            return None
        investments = [get("short_term_investments", end), get("marketable_securities", end)]
        if all(i is None for i in investments):
            notes.append(f"No short-term investments or marketable securities for {end}; liquidity is cash only")
        return cash + sum(i or 0 for i in investments)

    def average(a, b):
        return None if a is None or b is None else (a + b) / 2

    def invested_capital(end):
        equity, liquid = get("equity", end), liquidity(end)
        if equity is None or liquid is None:
            return None
        return equity + total_debt(end) - liquid

    revenue, net_income = get("revenue"), get("net_income")
    operating_income = get("operating_income")

    tax_rate = _div(get("income_tax"), get("pretax_income"))
    if tax_rate is None or not 0 <= tax_rate <= 0.5:
        notes.append("Effective tax rate unusable; 21% assumed for ROIC")
        tax_rate = 0.21
    avg_ic = average(invested_capital(last), invested_capital(prev))
    nopat = None if operating_income is None else operating_income * (1 - tax_rate)

    da = get("depreciation_amortization")
    ebitda = None if operating_income is None or da is None else operating_income + da
    liquid = liquidity(last)
    net_debt = None if liquid is None else total_debt(last) - liquid

    ocf, capex = get("operating_cash_flow"), get("capex")
    fcf = None if ocf is None or capex is None else ocf - capex

    market_cap = fin["market"]["market_cap"]
    ev = None if net_debt is None else market_cap + net_debt

    first_revenue, last_revenue = get("revenue", first), get("revenue", fy_last)
    if first_revenue and last_revenue and first_revenue < 0.1 * last_revenue:
        notes.append(f"Revenue in {first} was under 10% of {fy_last}; growth rates start from a very small base")

    metrics = {
        "revenue_cagr": _cagr(get("revenue", first), get("revenue", fy_last), periods),
        "operating_income_cagr": _cagr(get("operating_income", first), get("operating_income", fy_last), periods),
        "eps_cagr": _cagr(get("eps_diluted", first), get("eps_diluted", fy_last), periods),
        "gross_margin": _div(get("gross_profit"), revenue),
        "operating_margin": _div(operating_income, revenue),
        "net_margin": _div(net_income, revenue),
        "roe": _div(net_income, average(get("equity"), get("equity", prev))),
        "roic": _div(nopat, avg_ic) if avg_ic and avg_ic > 0 else None,
        "non_operating_share": _div(get("pretax_income") - operating_income, get("pretax_income"))
        if get("pretax_income") and get("pretax_income") > 0 and operating_income is not None else None,
        "net_debt_to_ebitda": _div(net_debt, ebitda) if ebitda and ebitda > 0 else None,
        "current_ratio": _div(get("current_assets"), get("current_liabilities")),
        "interest_coverage": _div(operating_income, get("interest_expense"))
        if operating_income is not None and operating_income > 0 else None,
        "free_cash_flow": fcf,
        "fcf_margin": _div(fcf, revenue),
        "cash_runway_months": _div(liquid, -fcf) * 12 if fcf is not None and fcf < 0 and liquid else None,
        "pe": _div(market_cap, net_income) if net_income and net_income > 0 else None,
        "ev_to_ebitda": _div(ev, ebitda) if ebitda and ebitda > 0 else None,
        "ev_to_sales": _div(ev, revenue),
        "fcf_yield": _div(fcf, market_cap),
    }
    return {"basis": label, "periods": periods, "metrics": metrics,
            "notes": list(dict.fromkeys(notes))}


def format_metric(name, value):
    if value is None:
        return "n/a"
    if name in PERCENT:
        return f"{value:.1%}"
    if name in USD:
        return f"{value / 1e6:,.0f} M"
    if name in MONTHS:
        return f"{value:.0f} months"
    return f"{value:.2f}x"


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    basis = "fy" if "--fy" in sys.argv else "ttm"
    fin = build_financials(ticker)
    result = compute_ratios(fin, basis)
    print(f"{fin['name']} ({fin['ticker']})  basis: {result['basis']}, "
          f"growth over {result['periods']} fiscal years, price as of {fin['market']['as_of']}")
    for group, names in GROUPS.items():
        print(f"\n{group}")
        for name in names:
            print(f"  {name:<22} {format_metric(name, result['metrics'][name]):>14}")
    if result["notes"]:
        print("\nNotes")
        for note in result["notes"]:
            print(f"  - {note}")
    if "--formulas" in sys.argv:
        print("\nFormulas")
        for name, formula in FORMULAS.items():
            print(f"  {name}: {formula}")