"""Render a standalone exercise handoff sheet with no network dependencies."""

from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .community import Draft, Exercise


@dataclass(frozen=True)
class SiteCoverage:
    site: str
    state: str
    report_id: str | None = None
    observed_at: datetime | None = None


def site_coverage(exercise: "Exercise", drafts: list["Draft"]) -> list[SiteCoverage]:
    by_site: dict[str, list[tuple[datetime, "Draft"]]] = {}
    for draft in drafts:
        for source in draft.source_reports:
            by_site.setdefault(source.site, []).append((source.observed_at, draft))

    rows = []
    for site in dict.fromkeys(exercise.expected_sites):
        reports = by_site.get(site, [])
        if not reports:
            rows.append(SiteCoverage(site, "missing"))
            continue
        usable = [(observed, draft) for observed, draft in reports if observed <= exercise.as_of]
        observed, draft = max(usable or reports, key=lambda pair: pair[0])
        if not usable or "conflicting_report_id" in draft.flags:
            state = "verify"
        elif "stale_observation" in draft.flags:
            state = "stale"
        else:
            state = "reported"
        rows.append(SiteCoverage(site, state, draft.report_id, observed))
    return rows


LABELS = {
    "missing": "No report received",
    "verify": "Evidence needs verification",
    "stale": "Last report is stale",
    "reported": "Recent report on file",
}


def _display(value: str) -> str:
    return escape(value.replace("_", " ").replace("-", " ").capitalize())


def _draft_card(draft: "Draft") -> str:
    flags = " · ".join(_display(flag) for flag in draft.flags)
    actions = "".join(f"<li>{escape(action)}</li>" for action in draft.checklist)
    evidence = "".join(
        f"<li>{escape(source.observed_at.isoformat(timespec='minutes'))} · "
        f"{_display(source.site)} · {_display(source.channel)} · {_display(source.status.value)}"
        f"<blockquote>{escape(source.text)}</blockquote></li>"
        for source in draft.source_reports
    )
    return f"""
      <article class="card" id="report-{escape(draft.report_id)}">
        <div class="label">{escape(draft.report_id)} · {_display(draft.site)}</div>
        <h3>{_display(draft.category)}</h3>
        <p class="meta">Reported status: {_display(draft.status.value)} · Human review required</p>
        <p class="meta">{escape(draft.classification_method)} · {escape(draft.playbook_version)}</p>
        {f'<p class="flags">{flags}</p>' if flags else ''}
        <p><strong>{escape(draft.suggested_role)}</strong></p>
        <ul>{actions}</ul>
        <details><summary>Source reports ({len(draft.source_reports)})</summary><ul>{evidence}</ul></details>
      </article>"""


def render_dashboard(exercise: "Exercise", drafts: list["Draft"]) -> str:
    cards = "".join(_draft_card(draft) for draft in drafts)
    rows = []
    for row in site_coverage(exercise, drafts):
        anchor = ""
        if row.report_id and row.observed_at:
            anchor = (
                f'<a href="#report-{escape(row.report_id)}">{escape(row.report_id)}</a> · '
                f"{escape(row.observed_at.isoformat(timespec='minutes'))}"
            )
        rows.append(
            f'<li><div><strong>{_display(row.site)}</strong><p>{anchor}</p></div>'
            f'<span class="status {row.state}">{LABELS[row.state]}</span></li>'
        )
    roster = "".join(rows) or "<li>No expected sites configured for the exercise.</li>"
    as_of = escape(exercise.as_of.isoformat(timespec="minutes"))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MaRa · Flood readiness exercise</title>
<style>
:root {{ color-scheme: light; font-family: system-ui,sans-serif; color:#18332b; background:#f4f7f2; }}
* {{ box-sizing:border-box; }} body {{ margin:0; }} header {{ padding:18px max(5vw,24px); background:#14382e; color:#effbf4; font-weight:700; }}
main {{ max-width:1060px; margin:auto; padding:28px 24px 46px; }} h1 {{ font-size:clamp(2rem,6vw,3.7rem); letter-spacing:-.05em; margin:.35em 0; line-height:1.07; }}
h2 {{ margin-top:32px; }} h3 {{ margin:5px 0 10px; font-size:1.45rem; }} p {{ line-height:1.5; }} a {{ color:#145941; }}
.notice {{ background:#e1efe6; border-left:4px solid #388467; padding:12px 15px; }}
.roster {{ padding:0; list-style:none; border:1px solid #d1dfd5; border-radius:13px; overflow:hidden; background:white; }}
.roster li {{ display:flex; align-items:center; justify-content:space-between; gap:12px; padding:14px; border-bottom:1px solid #e2e9e3; }}
.roster li:last-child {{ border:0; }} .roster p {{ margin:4px 0 0; color:#465f54; font-size:.86rem; }}
.status {{ padding:5px 10px; border-radius:9px; background:#e8f5eb; font-size:.85rem; }}
.missing,.stale,.verify,.flags {{ color:#683d0d; background:#fff2da; }} .flags {{ padding:6px 9px; border-radius:5px; }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,305px),1fr)); gap:14px; }}
.card {{ border:1px solid #d1dfd5; background:white; padding:17px; border-radius:13px; overflow-wrap:anywhere; }}
.label,.meta {{ color:#445e52; font-size:.875rem; }} .label,summary {{ font-weight:650; }} ul {{ padding-left:1.3em; }}
li {{ margin-bottom:.28em; }} blockquote {{ border-left:2px solid #8fb09e; margin:.35em 0 .7em; padding-left:.65em; }}
@media(max-width:460px) {{ .roster li {{ align-items:flex-start; flex-direction:column; }} main {{ padding-inline:16px; }} }}
</style></head><body><header>MaRa · RESILIENT-TT exercise beta</header><main>
<h1>Community flood readiness</h1>
<p class="notice">Fictional drill. A missing update means no report was received. Drafts require review. No messages or alerts are sent.</p>
<h2>Expected site updates</h2><p>Exercise snapshot at {as_of}</p><ul class="roster">{roster}</ul>
<h2>Draft follow-up</h2><p>Open a source report to verify the suggestion before assigning a task.</p>
<div class="cards">{cards}</div></main></body></html>"""
