"""Find XBRL tags in a company's SEC facts.
Usage: python -m council.inspect TICKER keyword [keyword ...]"""
import sys
from datetime import date

from council.edgar import company_facts, ticker_to_cik


def _days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def inspect(ticker, keywords, periods=3):
    cik, name = ticker_to_cik(ticker)
    facts = company_facts(cik)
    print(f"{name} ({ticker.upper()})  latest {periods} periods per tag; (Nd) = duration in days\n")
    for namespace, tags in facts["facts"].items():
        for tag, data in tags.items():
            if not any(k.lower() in tag.lower() for k in keywords):
                continue
            for unit, entries in data.get("units", {}).items():
                rows = {}
                for e in entries:
                    if e.get("form") not in ("10-K", "10-Q"):
                        continue
                    days = _days(e["start"], e["end"]) if "start" in e else 0
                    if days and not (80 <= days <= 100 or 350 <= days <= 380):
                        continue  # keep balances, quarters and full years only
                    rows[(e["end"], days)] = e
                latest = sorted(rows.items(), reverse=True)[:periods]
                if not latest:
                    continue
                scale = 1e6 if unit in ("USD", "shares") else 1
                cells = "   ".join(f"{end}{f' ({d}d)' if d else ''}: {e['val'] / scale:,.2f}"
                                   for (end, d), e in latest)
                print(f"{namespace}:{tag} [{unit}]\n    {cells}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("Usage: python -m council.inspect TICKER keyword [keyword ...]")
    inspect(sys.argv[1], sys.argv[2:])