"""Rotation experiment: every model in every role, on frozen dossiers. Resumable, runnable in parts.
Usage: python -m council.experiments [--dry-run] [--limit N] [--cooldown SECONDS]"""
import itertools
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from council.config import ROLE_MODELS, THINK
from council.dossier import DOSSIER_DIR
from council.orchestrator import build_graph, initial_state, to_record
from council.prompts import JUDGE_PROMPT_VERSION, PROMPT_VERSION

MODELS = ["gemma4:e4b", "ministral-3:8b", "qwen3.5:9b"]
ROLES = ["adventurer", "devils_advocate", "judge"]
TICKERS = ["NVDA", "TSLA", "KO", "RIVN"]
EXTRA_REPEATS = 2  # extra runs of the default configuration, for consistency
EXP_DIR = Path("data/experiment")
MINUTES_PER_COUNCIL = 5


def configurations():
    """6 rotations (each model in a different role) + 3 single-model councils."""
    configs = [("rotation", dict(zip(ROLES, perm))) for perm in itertools.permutations(MODELS)]
    configs += [("single", {role: model for role in ROLES}) for model in MODELS]
    return configs


def build_plan():
    """Judge reading order is balanced: each configuration reads bull-first for two
    companies and bear-first for the other two."""
    runs = []
    configs = configurations()
    for c, (kind, models) in enumerate(configs):
        for t, ticker in enumerate(TICKERS):
            order = "bull_first" if (c + t) % 2 == 0 else "bear_first"
            runs.append({"id": f"c{c}-{ticker}", "config": c, "kind": kind, "models": models,
                         "ticker": ticker, "judge_order": order, "repeat": 0})
    default = next(c for c, (_, models) in enumerate(configs) if models == ROLE_MODELS)
    for rep in range(1, EXTRA_REPEATS + 1):
        for t, ticker in enumerate(TICKERS):
            order = "bull_first" if (default + t) % 2 == 0 else "bear_first"
            runs.append({"id": f"c{default}-{ticker}-r{rep}", "config": default, "kind": "repeat",
                         "models": ROLE_MODELS, "ticker": ticker, "judge_order": order, "repeat": rep})
    return runs


def latest_frozen(ticker):
    files = sorted(DOSSIER_DIR.glob(f"{ticker}_*.json"))
    if not files:
        sys.exit(f"No frozen dossier for {ticker}. Run: python -m council.dossier {ticker}")
    return files[-1].name


def load_manifest():
    """The manifest pins dossiers, prompts and the plan, so a resumed run stays comparable."""
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    path = EXP_DIR / "manifest.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    manifest = {"created": datetime.now().isoformat(timespec="seconds"),
                "dossiers": {t: latest_frozen(t) for t in TICKERS},
                "prompt_version": PROMPT_VERSION, "judge_prompt_version": JUDGE_PROMPT_VERSION,
                "think": THINK, "runs": build_plan()}
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def is_done(run):
    return (EXP_DIR / f"{run['id']}.json").exists()


def main(dry_run=False, limit=None, cooldown=0):
    manifest = load_manifest()
    if (manifest["prompt_version"], manifest["judge_prompt_version"]) != (PROMPT_VERSION, JUDGE_PROMPT_VERSION):
        sys.exit("Prompt versions changed since this experiment started. Start a new experiment folder.")
    if manifest["think"] != THINK:
        sys.exit("Reasoning settings changed since this experiment started. Restore them or delete the manifest.")
    pending = [r for r in manifest["runs"] if not is_done(r)]
    todo = pending[:limit] if limit else pending
    print(f"Experiment from {manifest['created']}: {len(manifest['runs'])} councils, {len(pending)} pending, "
          f"{len(todo)} in this session (about {len(todo) * MINUTES_PER_COUNCIL / 60:.1f} hours)")
    if dry_run:
        for r in manifest["runs"]:
            roles = " / ".join(r["models"][role] for role in ROLES)
            print(f"  {r['id']:<14} {r['kind']:<8} {r['judge_order']:<10} {roles}  {'done' if is_done(r) else ''}")
        return

    for i, run in enumerate(todo, 1):
        print(f"\n[{i}/{len(todo)}] {run['id']}  judge reads {run['judge_order']}", flush=True)
        dossier_file = DOSSIER_DIR / manifest["dossiers"][run["ticker"]]
        dossier = json.loads(dossier_file.read_text(encoding="utf-8"))
        start = time.perf_counter()
        try:
            state = build_graph().invoke(initial_state(dossier, run["models"], run["judge_order"]))
        except Exception as exc:  # keep going; a failed council is retried on the next launch
            with open(EXP_DIR / "failures.log", "a", encoding="utf-8") as log:
                log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {run['id']}: {exc}\n")
            print(f"  FAILED: {exc}", flush=True)
            continue
        record = to_record(state)
        record.update({"experiment_id": run["id"], "config": run["config"], "kind": run["kind"],
                       "repeat": run["repeat"], "minutes": round((time.perf_counter() - start) / 60, 1)})
        (EXP_DIR / f"{run['id']}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False),
                                                    encoding="utf-8")
        v = record["verdict"]
        print(f"  {v['label']} ({v['score']}) in {record['minutes']} min", flush=True)
        if cooldown and i < len(todo):
            print(f"  cooling down {cooldown} s", flush=True)
            time.sleep(cooldown)

    remaining = len([r for r in manifest["runs"] if not is_done(r)])
    print(f"\nSession finished. {remaining} councils still pending.")


def _int_arg(name, default=None):
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default


if __name__ == "__main__":
    main(dry_run="--dry-run" in sys.argv, limit=_int_arg("--limit"), cooldown=_int_arg("--cooldown", 0))