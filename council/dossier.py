"""Assemble the frozen dossier the council reads: JSON for storage, compact text for agents."""
from importlib.resources import files
import json
import sys
from datetime import date
from pathlib import Path

from council.financials import build_financials
from council.news import company_news
from council.peers import COMPARED, peer_comparison
from council.ratios import GROUPS, compute_ratios, format_metric

DOSSIER_DIR = Path("data/dossiers")
REQUIRED_LATEST = ["revenue", "operating_income", "net_income", "operating_cash_flow",
                   "capex", "cash", "equity"]
MIN_YEARS = 3


def check_coverage(fin):
    """Key data the council cannot judge without. Any gap means no verdict."""
    missing = [c for c in REQUIRED_LATEST if fin["ttm"]["values"].get(c) is None]
    years = sum(1 for e in fin["ends"] if fin["values"]["revenue"].get(e) is not None)
    if years < MIN_YEARS:
        missing.append(f"revenue history ({years} of {MIN_YEARS} years)")
    if not fin["market"].get("market_cap"):
        missing.append("market cap")
    return {"ok": not missing, "missing": missing}


def _annual_table(fin):
    v = fin["values"]
    fcf = {e: v["operating_cash_flow"][e] - v["capex"][e] for e in fin["ends"]
           if e in v["operating_cash_flow"] and e in v["capex"]}
    return {"revenue": v["revenue"], "operating_income": v["operating_income"],
            "net_income": v["net_income"], "free_cash_flow": fcf}


def build_dossier(ticker):
    ticker = ticker.upper()
    fin = build_financials(ticker)
    ratios = compute_ratios(fin)
    news, news_total = company_news(ticker, fin["name"])
    peers = peer_comparison(ticker, fin["market"]["market_cap"])
    non_sec = sorted(f"{c} ({s})" for c, s in fin["ttm"]["sources"].items() if s != "SEC")
    return {
        "ticker": ticker, "name": fin["name"], "created": date.today().isoformat(),
        "horizon_months": 12, "period_end": fin["ttm"]["period_end"],
        "fiscal_years": fin["ends"], "coverage": check_coverage(fin),
        "annual": _annual_table(fin),
        "basis": ratios["basis"], "metrics": ratios["metrics"], "notes": ratios["notes"],
        "market": fin["market"], "risk": fin["risk"], "next_earnings": fin["next_earnings"],
        "peers": {"tickers": list(peers["peers"]), "medians": peers["medians"],
                  "counts": peers["counts"], "excluded": peers["skipped"]},
        "news": {"total_seen": news_total, "items": news},
        "non_sec_latest": non_sec,
    }


def save_dossier(dossier, directory=DOSSIER_DIR):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{dossier['ticker']}_{dossier['created']}.json"
    path.write_text(json.dumps(dossier, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _millions(value):
    return "n/a" if value is None else f"{value / 1e6:,.0f}"


def render_dossier(d):
    """Compact Markdown the agents read. Every number comes from the frozen JSON."""
    m, mk = d["metrics"], d["market"]
    lines = [
        f"# Dossier: {d['name']} ({d['ticker']})",
        f"Financials: {d['basis']}. Price as of {mk['as_of']}. Horizon: {d['horizon_months']} months.",
        f"Price {mk['price']:,.2f} USD; market cap {mk['market_cap'] / 1e9:,.0f} B USD. "
        "Amounts in USD millions unless stated.",
    ]
    if not d["coverage"]["ok"]:
        lines.append(f"\n**DATA COVERAGE INCOMPLETE. Missing: {', '.join(d['coverage']['missing'])}. "
                     "No verdict may be issued.**")

    years = d["fiscal_years"]
    lines += ["\n## Annual history (fiscal years)",
              "| Item | " + " | ".join(years) + " |",
              "|---|" + "---|" * len(years)]
    for item, series in d["annual"].items():
        lines.append(f"| {item} | " + " | ".join(_millions(series.get(e)) for e in years) + " |")

    for group, names in GROUPS.items():
        lines.append(f"\n## {group}")
        for name in names:
            median = d["peers"]["medians"].get(name) if name in COMPARED else None
            peer = f" (peer median {format_metric(name, median)})" if median is not None else ""
            lines.append(f"- {name}: {format_metric(name, m.get(name))}{peer}")
    lines.append(f"\nPeers used: {', '.join(d['peers']['tickers']) or 'none'}")

    r = d["risk"]
    lines += ["\n## Risks and catalysts",
              f"- Last 12 months: return {r['return_1y']:.1%}, volatility {r['volatility_1y']:.1%}, "
              f"beta vs S&P 500 {r['beta_1y']:.2f}, max drawdown {r['max_drawdown_1y']:.1%}",
              f"- Next earnings date: {d['next_earnings'] or 'not available'}",
              f"- News: at least {d['news']['total_seen']} items in the last 90 days; "
              "one selected per ~9-day window:"]
    for n in d["news"]["items"]:
        summary = f" — {n['summary']}" if n["summary"] else ""
        lines.append(f"  - {n['date']} [{n['source']}] {n['headline']}{summary}")

    notes = d["notes"] + [f"Latest value not from an SEC primary tag: {s}" for s in d["non_sec_latest"]]
    if notes:
        lines += ["\n## Data notes"] + [f"- {note}" for note in notes]
    return "\n".join(lines)


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    dossier = build_dossier(ticker)
    path = save_dossier(dossier)
    text = render_dossier(dossier)
    print(text)
    print(f"\n---\nSaved: {path}  |  ~{len(text) // 4:,} tokens  |  coverage ok: {dossier['coverage']['ok']}")

def load_dossier(ticker):
    """Most recent frozen dossier for a ticker."""
    files = sorted(DOSSIER_DIR.glob(f"{ticker.upper()}_*.json"))
    if not files:
        sys.exit(f"No frozen dossier for {ticker}. Run: python -m council.dossier {ticker}")
    return json.loads(files[-1].read_text(encoding="utf-8"))