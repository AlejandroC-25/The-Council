"""Flag numbers in an agent's output that cannot be traced to the dossier.
Untraceable = invented or computed by the model; both deserve review.
This is a lower bound: a wrong number can coincidentally match another dossier figure."""
import re

DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
TOKEN = re.compile(r"(?<![\w-])(-?\$?\d[\d,]*(?:\.\d+)?)\s*(%|x|trillion|billion|bn|million|t|b|m|k)?(?!\w)",
                   re.IGNORECASE)
TO_MILLIONS = {"trillion": 1e6, "t": 1e6, "billion": 1e3, "bn": 1e3, "b": 1e3, "k": 1e3}


def extract_numbers(text, skip_trivial=True):
    """Return [(token, value, suffix)]. Skips dates, years and small counts when skip_trivial."""
    found = []
    for raw, suffix in TOKEN.findall(DATE.sub(" ", text)):
        clean = raw.replace("$", "").replace(",", "")
        try:
            value = float(clean)
        except ValueError:
            continue
        plain_integer = not suffix and "." not in clean and "," not in raw
        if skip_trivial and plain_integer and (abs(value) <= 10 or 1900 <= value <= 2100):
            continue
        found.append((f"{raw}{suffix}", value, suffix.lower()))
    return found


def _normalize(value, suffix):
    """Dossier amounts are USD millions; amounts written with B/billion/K are converted, on both sides."""
    return abs(value) * TO_MILLIONS.get(suffix, 1.0)


def untraceable(text, dossier_text):
    """Tokens in `text` whose value does not appear in the dossier (0.6% or 0.05 tolerance)."""
    reference = {_normalize(v, s) for _, v, s in extract_numbers(dossier_text, skip_trivial=False)}
    missing = []
    for token, value, suffix in extract_numbers(text):
        normalized = _normalize(value, suffix)
        if not any(abs(normalized - d) <= max(0.006 * d, 0.051) for d in reference):
            missing.append(token)
    return missing



def check_thesis(thesis, dossier_text):
    text = " ".join([a.claim + " " + a.evidence for a in thesis.arguments] + [thesis.key_condition])
    numbers = extract_numbers(text)
    missing = untraceable(text, dossier_text)
    return {"numbers": len(numbers), "untraceable": missing}

JUDGE_DIMENSIONS = ["growth", "profitability", "financial_health", "valuation", "risks_and_catalysts"]


def check_judge(report, dossier_text):
    """Numbers in the judge's own reasoning. unsupported_claims is excluded: it may quote bad numbers on purpose."""
    parts = [getattr(report, d).reason for d in JUDGE_DIMENSIONS]
    text = " ".join(parts + [report.deciding_point, report.what_would_change])
    return {"numbers": len(extract_numbers(text)), "untraceable": untraceable(text, dossier_text)}



if __name__ == "__main__":
    import json
    from pathlib import Path

    from council.dossier import DOSSIER_DIR, render_dossier
    from council.schemas import Thesis

    for path in sorted(Path("data/runs").glob("*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if run["error"]:
            print(f"{path.name}: invalid format")
            continue
        dossier_file = DOSSIER_DIR / f"{run['ticker']}_{run['dossier_created']}.json"
        dossier_text = render_dossier(json.loads(dossier_file.read_text(encoding="utf-8")))
        check = check_thesis(Thesis.model_validate_json(run["raw"]), dossier_text)
        print(f"{path.name}: prompt {run['prompt_version']}, {check['numbers']} numbers, "
              f"{len(check['untraceable'])} untraceable: {', '.join(check['untraceable']) or 'none'}")