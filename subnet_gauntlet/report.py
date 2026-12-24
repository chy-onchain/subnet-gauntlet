"""Terminal and standalone-HTML reporting for Subnet Gauntlet.

The HTML report is a single self-contained file (inline CSS, no CDN, no
JavaScript) so it can be opened anywhere, attached to a submission, or
screen-recorded for the demo video without a server.
"""

from __future__ import annotations

import html


def _pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def terminal_report(result: dict) -> str:
    s = result["summary"]
    mech = result["mechanism"]
    lines = [
        f"Subnet Gauntlet — {result['scenario']} "
        f"(seed {result['seed']}, {result['epochs']} epochs, "
        f"mechanism: {mech['name']})",
        f"  {result['description']}",
        "",
        f"  Attacker emission share : {_pct(s['attacker_emission_share'])}",
        f"  Honest emission share   : {_pct(s['honest_emission_share'])}",
        f"  Lazy emission share     : {_pct(s['lazy_emission_share'])}",
        f"  Emission Gini / HHI     : {s['emission_gini']:.3f} / "
        f"{s['emission_hhi']:.3f}",
        "",
        "  Top miners by emission:",
        f"    {'miner':<16}{'behaviour':<12}{'quality':>8}"
        f"{'emission':>10}{'vs quality':>12}",
    ]
    for row in result["miners"][:10]:
        lines.append(
            f"    {row['id']:<16}{row['behaviour']:<12}"
            f"{row['quality']:>8.2f}{_pct(row['emission_share']):>10}"
            f"{row['emission_vs_quality']:>11.2f}x")
    lines += ["", "  Detections:"]
    for det in result["detections"]:
        lines.append(f"    [{det['type']}] {det['subject']}")
        lines.append(f"      {det['explanation']}")
    return "\n".join(lines)


def terminal_compare(scenario_name: str, rows: list[dict]) -> str:
    lines = [
        f"Subnet Gauntlet A/B — {scenario_name} "
        "(same scenario, same seed, only the mechanism changes)",
        "",
        f"  {'mechanism':<18}{'kappa':>6}{'div':>6}{'sup':>6}"
        f"{'attacker':>10}{'honest':>9}{'lazy':>8}{'gini':>7}",
    ]
    baseline_attacker = rows[0]["attacker_emission_share"] if rows else 0
    for row in rows:
        delta = ""
        if row["mechanism"] != "baseline" and baseline_attacker:
            change = (row["attacker_emission_share"] - baseline_attacker) \
                / baseline_attacker * 100
            delta = f"  attacker {change:+.1f}% vs baseline"
        lines.append(
            f"  {row['mechanism']:<18}{row['kappa']:>6.2f}"
            f"{row['diversity_penalty']:>6.2f}{row['support_penalty']:>6.2f}"
            f"{_pct(row['attacker_emission_share']):>10}"
            f"{_pct(row['honest_emission_share']):>9}"
            f"{_pct(row['lazy_emission_share']):>8}"
            f"{row['emission_gini']:>7.3f}{delta}")
    return "\n".join(lines)


_CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;
max-width:960px;padding:0 1rem;color:#1a1d21;background:#fbfbfc}
h1{font-size:1.5rem;margin-bottom:.2rem}h2{font-size:1.1rem;margin-top:2rem}
.sub{color:#5a6270}.cards{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0}
.card{background:#fff;border:1px solid #e3e6ea;border-radius:10px;
padding:.9rem 1.1rem;min-width:160px}
.card .v{font-size:1.4rem;font-weight:700}.card .k{color:#5a6270;font-size:.8rem}
.bad{color:#b3261e}.good{color:#137333}
table{border-collapse:collapse;width:100%;background:#fff;
border:1px solid #e3e6ea;border-radius:10px;overflow:hidden}
th,td{padding:.45rem .6rem;text-align:left;font-size:.9rem;
border-bottom:1px solid #eef0f2}th{background:#f3f5f7}
.bar{background:#e8ecf1;border-radius:4px;height:10px;min-width:90px}
.bar>i{display:block;height:10px;border-radius:4px;background:#3b6fe0}
.bar>i.atk{background:#d64541}.bar>i.hon{background:#2e9e5b}
.det{background:#fff;border:1px solid #e3e6ea;border-left:4px solid #d64541;
border-radius:8px;padding:.7rem 1rem;margin:.6rem 0}
.det b{font-family:ui-monospace,monospace;font-size:.85rem}
code{background:#eef0f2;padding:.1rem .3rem;border-radius:4px}
footer{color:#5a6270;font-size:.8rem;margin-top:2.5rem}
"""


def _bar(share: float, max_share: float, css_class: str) -> str:
    width = (share / max_share * 100) if max_share else 0
    return (f'<div class="bar"><i class="{css_class}" '
            f'style="width:{width:.1f}%"></i></div>')


def html_report(result: dict, compare_rows: list[dict] | None = None) -> str:
    s = result["summary"]
    mech = result["mechanism"]
    max_share = max((r["emission_share"] for r in result["miners"]),
                    default=0) or 1
    miner_rows = []
    for row in result["miners"]:
        css = "atk" if row["behaviour"] in ("collusion", "sybil", "copycat") \
            else "hon" if row["behaviour"] == "honest" else ""
        miner_rows.append(
            f"<tr><td><code>{html.escape(row['id'])}</code></td>"
            f"<td>{html.escape(row['behaviour'])}</td>"
            f"<td>{row['quality']:.2f}</td>"
            f"<td>{_bar(row['emission_share'], max_share, css)}</td>"
            f"<td>{_pct(row['emission_share'])}</td>"
            f"<td>{row['emission_vs_quality']:.2f}x</td>"
            f"<td>{row['max_fingerprint_similarity']:.3f}</td></tr>")
    detections = "".join(
        f'<div class="det"><b>{html.escape(d["type"])}</b> — '
        f'{html.escape(d["subject"])}<br>{html.escape(d["explanation"])}</div>'
        for d in result["detections"])
    compare_html = ""
    if compare_rows:
        rows = "".join(
            f"<tr><td><code>{html.escape(r['mechanism'])}</code></td>"
            f"<td>{r['kappa']:.2f}</td><td>{r['diversity_penalty']:.2f}</td>"
            f"<td>{r['support_penalty']:.2f}</td>"
            f"<td>{_pct(r['attacker_emission_share'])}</td>"
            f"<td>{_pct(r['honest_emission_share'])}</td>"
            f"<td>{r['emission_gini']:.3f}</td></tr>"
            for r in compare_rows)
        compare_html = f"""
<h2>Mechanism A/B (same scenario, same seed)</h2>
<table><tr><th>mechanism</th><th>kappa</th><th>diversity</th><th>support</th>
<th>attacker share</th><th>honest share</th><th>Gini</th></tr>{rows}</table>"""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Subnet Gauntlet — {html.escape(result['scenario'])}</title>
<style>{_CSS}</style></head><body>
<h1>Subnet Gauntlet — {html.escape(result['scenario'])}</h1>
<p class="sub">{html.escape(result['description'])}<br>
Seed {result['seed']} · {result['epochs']} epochs · mechanism
<code>{html.escape(mech['name'])}</code> (kappa {mech['kappa']},
diversity penalty {mech['diversity_penalty']},
support penalty {mech['support_penalty']})</p>
<div class="cards">
<div class="card"><div class="v bad">{_pct(s['attacker_emission_share'])}</div>
<div class="k">attacker emission share</div></div>
<div class="card"><div class="v good">{_pct(s['honest_emission_share'])}</div>
<div class="k">honest emission share</div></div>
<div class="card"><div class="v">{s['emission_gini']:.3f}</div>
<div class="k">emission Gini</div></div>
<div class="card"><div class="v">{s['emission_hhi']:.3f}</div>
<div class="k">emission HHI</div></div>
</div>
<h2>Miners by emission share</h2>
<table><tr><th>miner</th><th>behaviour (ground truth)</th><th>quality</th>
<th></th><th>emission</th><th>vs quality</th><th>max fingerprint sim.</th></tr>
{''.join(miner_rows)}</table>
<h2>Detections (label-free)</h2>
{detections}
{compare_html}
<footer>Generated locally by Subnet Gauntlet. Simulation only — a design-time
stress test, not a substitute for testnet deployment.</footer>
</body></html>
"""
