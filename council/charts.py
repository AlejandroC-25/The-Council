"""Static charts for the README and project page, built from the experiment CSVs.
Usage: python -m council.charts"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

ANALYSIS = Path("data/experiment/analysis")
BLIND = Path("data/experiment/blind/blind_summary.csv")
OUT = Path("docs/img")

SURFACE, INK, MUTED, GRID, AXIS = "#141312", "#E8E4DA", "#9A958A", "#303030", "#474747"
MODEL_COLORS = {"gemma": "#338ced", "ministral": "#e76624", "qwen": "#00a888"}  # validated on SURFACE
MODEL_NAMES = {"gemma": "Gemma 4 E4B", "ministral": "Ministral 3 8B", "qwen": "Qwen 3.5 9B"}
ROLES = ["adventurer", "devils_advocate", "judge"]
ROLE_NAMES = {"adventurer": "Adventurer", "devils_advocate": "Devil's Advocate", "judge": "Judge"}
VERDICT_FILL = {"Invest": "#0aac23", "Wait": "#fbb315", "Discard": "#dc3c3d"}
VERDICT_TEXT = {"Invest": "#ffffff", "Wait": "#0b0b0b", "Discard": "#ffffff"}
TICKERS = ["NVDA", "KO", "TSLA", "RIVN"]


def new_figure(width, height, ncols=1):
    fig, axes = plt.subplots(1, ncols, figsize=(width, height))
    fig.patch.set_facecolor(SURFACE)
    return fig, axes


def style(ax, title=None):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=MUTED, labelsize=10)
    ax.yaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, color=INK, fontsize=12, loc="left", pad=10)


def grouped_bars(ax, table, value, fmt):
    """One group per role, one bar per model, value printed above each bar."""
    width = 0.24
    for i, model in enumerate(MODEL_COLORS):
        values = [table.loc[(role, model), value] if (role, model) in table.index else float("nan")
                  for role in ROLES]
        xs = [r + (i - 1) * width for r in range(len(ROLES))]
        ax.bar(xs, values, width, color=MODEL_COLORS[model], edgecolor=SURFACE, linewidth=2,
               label=MODEL_NAMES[model])
        for x, v in zip(xs, values):
            if pd.notna(v):
                ax.text(x, v, fmt.format(v), ha="center", va="bottom", color=INK, fontsize=9)
    ax.set_xticks(range(len(ROLES)))
    ax.set_xticklabels([ROLE_NAMES[r] for r in ROLES], color=INK, fontsize=11)


def legend(fig):
    fig.legend(*fig.axes[0].get_legend_handles_labels(), loc="upper right", ncol=3,
               frameon=False, labelcolor=INK, fontsize=10)


def save(fig, name, note=None):
    OUT.mkdir(parents=True, exist_ok=True)
    if note:
        fig.text(0.01, 0.015, note, color=MUTED, fontsize=9, ha="left")
    fig.tight_layout(rect=(0, 0.05 if note else 0, 1, 0.95))
    fig.savefig(OUT / name, dpi=200, facecolor=SURFACE)
    plt.close(fig)
    print(f"saved {OUT / name}")

def fabrication_chart(summary):
    fig, ax = new_figure(9, 4.8)
    style(ax, "Numbers not traceable to the dossier (average per output)")
    grouped_bars(ax, summary, "untraceable_avg", "{:.1f}")
    legend(fig)
    save(fig, "fabrication.png",
         "Base runs with saved texts; 4 to 14 outputs per bar. Includes numbers the model computed itself.")


def paradox_chart(summary, blind):
    fig, (left, right) = new_figure(13, 4.8, ncols=2)
    style(left, "Blind human rating of quality (1-5)")
    grouped_bars(left, blind, "quality", "{:.2f}")
    left.set_ylim(0, 5)
    style(right, "Numbers not traceable to the dossier")
    grouped_bars(right, summary, "untraceable_avg", "{:.1f}")
    legend(fig)
    fig.suptitle("What reads better is not what checks out", color=INK, fontsize=14, x=0.01, ha="left")
    save(fig, "paradox.png",
         "Left: 4 outputs per bar (one per company), scored blind by one rater. Right: automatic fact check.")


def verdict_chart(verdicts):
    base = verdicts[verdicts["repeat"] == 0]
    setups = base.drop_duplicates("config").sort_values("config")[["config", "setup"]]
    fig, ax = new_figure(9, 5.6)
    ax.set_facecolor(SURFACE)
    for row, (config, setup) in enumerate(setups.itertuples(index=False)):
        for col, ticker in enumerate(TICKERS):
            cell = base[(base["config"] == config) & (base["ticker"] == ticker)]
            if cell.empty:
                continue
            label, score = cell.iloc[0]["label"], cell.iloc[0]["score"]
            ax.add_patch(Rectangle((col + 0.03, row + 0.06), 0.94, 0.88, color=VERDICT_FILL.get(label, AXIS)))
            ax.text(col + 0.5, row + 0.5, f"{label} {score:.1f}", ha="center", va="center",
                    color=VERDICT_TEXT.get(label, INK), fontsize=10)
    ax.set_xlim(0, len(TICKERS))
    ax.set_ylim(len(setups), 0)
    ax.set_xticks([c + 0.5 for c in range(len(TICKERS))])
    ax.set_xticklabels(TICKERS, color=INK, fontsize=11)
    ax.set_yticks([r + 0.5 for r in range(len(setups))])
    ax.set_yticklabels([f"c{c}  {s}" for c, s in setups.itertuples(index=False)], color=INK, fontsize=10)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title("Verdict by configuration (adventurer / devil's advocate / judge)",
                 color=INK, fontsize=12, loc="left", pad=10)
    save(fig, "verdicts.png", "36 base councils on frozen dossiers. The 8 repeats of c0 kept the same labels.")


def judge_chart(summary):
    judges = summary.xs("judge", level="role")
    models = [m for m in MODEL_COLORS if m in judges.index]
    fig, (left, right) = new_figure(11, 4.4, ncols=2)
    panels = [(left, judges["seconds"] / 60, "Minutes per judgment (judge step only)", "{:.1f}"),
              (right, judges["judge_tie_share"] * 100, "Dimensions scored as a tie (%)", "{:.0f}")]
    for ax, series, title, fmt in panels:
        style(ax, title)
        for i, model in enumerate(models):
            value = series[model]
            ax.bar(i, value, 0.5, color=MODEL_COLORS[model], edgecolor=SURFACE, linewidth=2,
                   label=MODEL_NAMES[model])
            ax.text(i, value, fmt.format(value), ha="center", va="bottom", color=INK, fontsize=10)
        ax.set_xticks(range(len(models)))
        ax.set_xticklabels([MODEL_NAMES[m] for m in models], color=INK, fontsize=10)
    fig.suptitle("The judge's cost and decisiveness", color=INK, fontsize=14, x=0.01, ha="left")
    save(fig, "judges.png", "Qwen and Gemma judged with reasoning on; Ministral has no reasoning mode.")

def main():
    summary = pd.read_csv(ANALYSIS / "model_role_summary.csv", index_col=[0, 1])
    verdicts = pd.read_csv(ANALYSIS / "verdicts.csv")
    fabrication_chart(summary)
    verdict_chart(verdicts)
    judge_chart(summary)
    if BLIND.exists():
        paradox_chart(summary, pd.read_csv(BLIND, index_col=[0, 1]))
    else:
        print("Blind summary not found; run: python -m council.blind --results")


if __name__ == "__main__":
    main()