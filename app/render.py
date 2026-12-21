"""Draws a council record, live or saved, in the platform's visual language."""
import html
import json
import re
import streamlit as st

from council.dossier import DOSSIER_DIR
from council.factcheck import DATE, TOKEN
from council.ratios import format_metric
from council.schemas import JudgeReport, Thesis
from ui import MUTED, ROLE_COLORS, ROLE_NAMES, role_heading

DIMENSIONS = ["growth", "profitability", "financial_health", "valuation", "risks_and_catalysts"]
DIMENSION_LABELS = {"growth": "Growth", "profitability": "Profitability",
                    "financial_health": "Financial health", "valuation": "Valuation",
                    "risks_and_catalysts": "Risks and catalysts"}
VERDICT_COLORS = {"Invest": "#2F9E6B", "Wait": "#C9A227", "Discard": "#C8483E", "No verdict": MUTED}
EMPTY_SQUARE = "#2A2926"


def squares(value, color, total=10):
    """A row of filled and empty squares: the platform's geometric scale."""
    return "".join(f'<span class="tc-sq" style="background:{color if i < value else EMPTY_SQUARE}"></span>'
                   for i in range(total))

def strip_markdown(text):
    """Display only: remove bold/italic markers some models emit despite the prompt."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return re.sub(r"(?<!\w)\*(\S[^*]*?)\*(?!\w)", r"\1", text)

def highlight(text, untraceable):
    """Escape the text and mark every untraceable number in red."""
    text = strip_markdown(text)
    bad = set(untraceable or [])
    dates = [m.span() for m in DATE.finditer(text)]
    parts, last = [], 0
    for m in TOKEN.finditer(text):
        if any(start <= m.start() < end for start, end in dates):
            continue
        if f"{m.group(1)}{m.group(2) or ''}" in bad:
            parts.append(html.escape(text[last:m.start()]))
            parts.append(f'<span class="tc-flag">{html.escape(m.group(0))}</span>')
            last = m.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts)


def load_dossier_for(record):
    for directory in (DOSSIER_DIR, DOSSIER_DIR / "live"):
        path = directory / f"{record['ticker']}_{record['dossier_created']}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return None

def _metric(label, value, note=""):
    return (f'<div><div class="tc-metric-label">{label}</div>'
            f'<div class="tc-metric-value">{value}</div>'
            f'<div class="tc-metric-note">{note}</div></div>')


def render_dossier_summary(dossier):
    if dossier is None:
        st.caption("Dossier file not found on this machine.")
        return
    m, peers, mk, risk = dossier["metrics"], dossier["peers"]["medians"], dossier["market"], dossier["risk"]

    def vs_peers(name):
        median = peers.get(name)
        return f"peers {format_metric(name, median)}" if median is not None else ""

    cards = [
        _metric("Price", f"${mk['price']:,.2f}", f"as of {mk['as_of']}"),
        _metric("Market cap", f"${mk['market_cap'] / 1e9:,.0f} B"),
        _metric("Revenue CAGR", format_metric("revenue_cagr", m["revenue_cagr"]), vs_peers("revenue_cagr")),
        _metric("Operating margin", format_metric("operating_margin", m["operating_margin"]),
                vs_peers("operating_margin")),
        _metric("P/E", format_metric("pe", m["pe"]), vs_peers("pe")),
        _metric("Volatility 1y", f"{risk['volatility_1y']:.1%}", f"beta {risk['beta_1y']:.2f}"),
    ]
    st.markdown(f'<div class="tc-metrics">{"".join(cards)}</div>', unsafe_allow_html=True)
    st.caption(f"Financials: {dossier['basis']} · peers: {', '.join(dossier['peers']['tickers']) or 'none'}")


def render_thesis(role, packed):
    with st.container(border=True):
        if not packed:
            role_heading(role, "waiting")
            return
        if packed.get("error"):
            role_heading(role, f"{packed['model']} · invalid output")
            st.code((packed.get("raw") or "")[:2000])
            return
        thesis = Thesis.model_validate_json(packed["raw"])
        role_heading(role, f"{packed['model']} · {packed['seconds']} s")
        st.markdown(f'<span class="tc-label">Conviction {thesis.conviction}/10</span>'
                    f'{squares(thesis.conviction, ROLE_COLORS[role])}', unsafe_allow_html=True)
        bad = (packed.get("check") or {}).get("untraceable", [])
        for i, arg in enumerate(thesis.arguments, 1):
            st.markdown(f'<div class="tc-arg"><div class="tc-claim">{i}. {highlight(arg.claim, bad)}</div>'
                        f'<div class="tc-evidence">{highlight(arg.evidence, bad)}</div></div>',
                        unsafe_allow_html=True)
        st.markdown(f'<div class="tc-evidence"><span class="tc-label">Key condition</span>'
                    f'{highlight(thesis.key_condition, bad)}</div>', unsafe_allow_html=True)
        count = len(bad)
        color = "#2F9E6B" if count == 0 else "#C8483E"
        text = ("All numbers traceable to the dossier" if count == 0
                else f"{count} number{'s' if count != 1 else ''} not in the dossier")
        st.markdown(f'<span class="tc-badge" style="color:{color};border-color:{color}">{text}</span>',
                    unsafe_allow_html=True)


def render_judge(packed):
    with st.container(border=True):
        if not packed:
            role_heading("judge", "waiting")
            return
        if packed.get("error"):
            role_heading("judge", f"{packed['model']} · invalid output")
            st.code((packed.get("raw") or "")[:2000])
            return
        report = JudgeReport.model_validate_json(packed["raw"])
        note = " · retried without reasoning" if packed.get("fallback") else ""
        role_heading("judge", f"{packed['model']} · {packed['seconds']} s{note}")
        gold = ROLE_COLORS["judge"]
        for name in DIMENSIONS:
            d = getattr(report, name)
            winner = ROLE_NAMES.get(d.winner, "Tie")
            winner_color = ROLE_COLORS.get(d.winner, MUTED)
            st.markdown(f'<div class="tc-dim"><span>{DIMENSION_LABELS[name]}</span>'
                        f'<span>{squares(d.score, gold)} <span class="tc-label">{d.score}</span></span>'
                        f'<span style="color:{winner_color}">{winner}</span>'
                        f'<span class="tc-evidence" style="margin:0">{html.escape(d.reason)}</span></div>',
                        unsafe_allow_html=True)
        claims = report.unsupported_claims
        if claims:
            with st.expander(f"Unsupported claims flagged by the judge ({len(claims)})"):
                for claim in claims:
                    st.markdown(f'<div class="tc-evidence">{html.escape(claim)}</div>', unsafe_allow_html=True)


def render_verdict(verdict, report_raw=None):
    if not verdict:
        return
    color = VERDICT_COLORS.get(verdict["label"], MUTED)
    score = f'{verdict["score"]} / 10' if verdict["score"] is not None else verdict.get("reason") or ""
    extra = ""
    if report_raw:
        report = JudgeReport.model_validate_json(report_raw)
        extra = (f'<div class="tc-evidence" style="margin-top:14px"><span class="tc-label">Deciding point</span>'
                 f'{html.escape(report.deciding_point)}</div>'
                 f'<div class="tc-evidence"><span class="tc-label">What would change it</span>'
                 f'{html.escape(report.what_would_change)}</div>')
    st.markdown(f'<div class="tc-verdict" style="border-color:{color}">'
                f'<div class="tc-label">Verdict · 12-month horizon</div>'
                f'<div class="tc-verdict-label" style="color:{color}">{verdict["label"]}</div>'
                f'<div class="tc-sub">{html.escape(score)}</div>{extra}</div>', unsafe_allow_html=True)


def _meta_line(record):
    think = record.get("think")
    judge_think = think.get("judge") if isinstance(think, dict) else think
    order = "bull thesis first" if record.get("judge_order") == "bull_first" else "bear thesis first"
    parts = [f"prompts {record.get('prompt_version', '?')}",
             f"judge {record.get('judge_prompt_version', '?')}",
             f"judge reasoning {'on' if judge_think else 'off'}",
             f"judge read {order}"]
    return " · ".join(parts)


def render_council(record, dossier=None):
    dossier = dossier or load_dossier_for(record)
    name = dossier["name"] if dossier else record["ticker"]
    st.markdown(f"### {name} ({record['ticker']})")
    st.markdown(f'<div class="tc-meta">{html.escape(_meta_line(record))}</div>', unsafe_allow_html=True)
    render_dossier_summary(dossier)
    left, right = st.columns(2)
    with left:
        render_thesis("adventurer", record.get("adventurer"))
    with right:
        render_thesis("devils_advocate", record.get("devils_advocate"))
    render_judge(record.get("judge"))
    judge = record.get("judge") or {}
    report_raw = judge.get("raw") if judge and not judge.get("error") else None
    render_verdict(record.get("verdict"), report_raw)