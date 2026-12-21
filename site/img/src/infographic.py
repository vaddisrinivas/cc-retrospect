#!/usr/bin/env python3
"""Generate research-infographic.svg (1080x1350) and research-og.svg (1200x630).
Numbers live in D. Render: rsvg-convert -w 1080 / -w 1200 (see bottom of file)."""
import subprocess, sys, textwrap
from pathlib import Path
from xml.sax.saxutils import escape as e

OUT = Path(__file__).resolve().parent.parent
D = dict(
    calls="612,050", url="cc-retrospect.thetechcruise.com/research.html",
    cta="measure your own: /cc-retrospect:warehouse then /cc-retrospect:findings",
    wait=13.7, reread=53.9, rtk=2.1, bill=(0.1, 1.2), top10=59,
    hdi=(-2.8, -1.8), sonnet=-2.3, opus=-0.15, astra=0.6,
    batch_real=(2, 4), batch_cap=(12, 14),
    hk_rr=(57.7, 28.7), hk_poll=(2.9, 1.0), hk_day=(235, 122),
)
BG, FG, MUT, LINE, CARD, ACC, WARN, GRAY = "#fbfbfa", "#17181c", "#51545e", "#e3e3e0", "#ffffff", "#4338ca", "#b45309", "#c2c2bd"
FONT = "-apple-system, Segoe UI, Inter, Helvetica, Arial, sans-serif"

def t(x, y, s, size, fill=FG, w=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{fill}" text-anchor="{anchor}">{e(s)}</text>'

def lines(x, y, s, size, width, fill=FG, lh=32):
    return "".join(t(x, y + i * lh, l, size, fill) for i, l in enumerate(textwrap.wrap(s, width)))

def svg(w, h, title, desc, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'font-family="{FONT}" role="img" aria-labelledby="t d"><title id="t">{e(title)}</title>'
            f'<desc id="d">{e(desc)}</desc><rect width="{w}" height="{h}" fill="{BG}"/>{body}</svg>')

def tag(x, y, label, measured):
    c = ACC if measured else WARN
    dot = f'<circle cx="{x+9}" cy="{y-7}" r="8" fill="{c}"/>' if measured else \
          f'<circle cx="{x+9}" cy="{y-7}" r="6.5" fill="none" stroke="{c}" stroke-width="3"/>'
    return dot + t(x + 26, y, label, 22, c, 700)

def bar(x, y, w, h, frac, fill=ACC):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{LINE}"/>'
            f'<rect x="{x}" y="{y}" width="{max(w*frac,4):.1f}" height="{h}" rx="4" fill="{fill}"/>')

def panel(x, y, tg, meas, num, txt, vis, wrap=34):
    s = f'<rect x="{x}" y="{y}" width="500" height="308" rx="16" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>'
    s += tag(x + 28, y + 42, tg, meas) + t(x + 28, y + 104, num, 64, FG, 800)
    s += lines(x + 28, y + 140, txt, 26, wrap, MUT if False else FG)
    return s + vis(x + 28, y + 224)

W = 444
def v_wait(x, y): return bar(x, y, W, 18, D["wait"]/100) + t(x, y+46, f'{D["wait"]}% of {D["calls"]} calls', 22, MUT)
def v_reread(x, y):
    a = W * D["reread"] / 100
    return (f'<rect x="{x}" y="{y}" width="{a-1:.1f}" height="18" rx="4" fill="{WARN}"/>'
            f'<rect x="{x+a+1:.1f}" y="{y}" width="{W-a-1:.1f}" height="18" rx="4" fill="{LINE}"/>'
            + t(x, y+46, "re-reads | first reads of a known file", 22, MUT))
def v_rtk(x, y):
    s = lambda v: W * v / 5
    r = (f'<rect x="{x}" y="{y}" width="{s(D["rtk"]):.1f}" height="14" rx="4" fill="{ACC}"/>'
         + t(x+s(D["rtk"])+8, y+13, "output cut", 22, MUT))
    a, b = D["bill"]
    r += (f'<rect x="{x+s(a):.1f}" y="{y+26}" width="{s(b)-s(a):.1f}" height="14" rx="4" fill="{WARN}"/>'
          + t(x+s(b)+8, y+39, "bill saving", 22, MUT))
    return r + t(x, y+68, "scale 0 to 5%", 22, MUT)
def v_top(x, y):
    a = W * D["top10"] / 100
    return (f'<rect x="{x}" y="{y}" width="{a-1:.1f}" height="18" rx="4" fill="{ACC}"/>'
            f'<rect x="{x+a+1:.1f}" y="{y}" width="{W-a-1:.1f}" height="18" rx="4" fill="{LINE}"/>'
            + t(x, y+46, "10 costliest sessions | all the rest", 22, MUT))
def v_ctx(x, y):
    y -= 18
    X = lambda v: x + (v + 3) / 4 * W
    ay = y + 16
    lo, hi = D["hdi"]
    r = f'<line x1="{x}" y1="{ay}" x2="{x+W}" y2="{ay}" stroke="{GRAY}" stroke-width="2"/>'
    r += f'<line x1="{X(0):.1f}" y1="{ay-10}" x2="{X(0):.1f}" y2="{ay+10}" stroke="{MUT}" stroke-width="2"/>'
    r += f'<line x1="{X(lo):.1f}" y1="{ay}" x2="{X(hi):.1f}" y2="{ay}" stroke="{ACC}" stroke-width="8" stroke-linecap="round"/>'
    for v, c in ((D["sonnet"], ACC), (D["opus"], MUT), (D["astra"], WARN)):
        r += f'<circle cx="{X(v):.1f}" cy="{ay}" r="9" fill="{c}" stroke="{CARD}" stroke-width="2"/>'
    r += t(x, y-8, "Sonnet bar: 94% HDI", 22, MUT)
    r += t(X(D["opus"]), y-8, "Opus flat", 22, MUT, 400, "middle")
    r += t(X(0), y+44, "0", 22, FG, 700, "middle")
    r += t(x, y+64, "Sonnet", 22, ACC, 700) + t(x+W, y+64, "gpt-6-astra +0.6", 22, WARN, 700, "end")
    r += t(x, y+88, "pp change at 150k+ (left = fails less)", 22, MUT)
    return r
def v_batch(x, y):
    s = lambda v: W * v / 24
    a, b = D["batch_real"]; c, d = D["batch_cap"]
    r = (f'<rect x="{x}" y="{y}" width="{s(b):.1f}" height="14" rx="4" fill="#c7c4f0"/>'
         f'<rect x="{x+s(a):.1f}" y="{y}" width="{s(b)-s(a):.1f}" height="14" rx="4" fill="{ACC}"/>'
         + t(x+s(b)+8, y+13, f"realistic {a}\u2013{b}%", 22, MUT))
    r += (f'<rect x="{x}" y="{y+26}" width="{s(d):.1f}" height="14" rx="4" fill="{LINE}"/>'
          f'<rect x="{x+s(c):.1f}" y="{y+26}" width="{s(d)-s(c):.1f}" height="14" rx="4" fill="{GRAY}"/>'
          + t(x+s(d)+8, y+39, f"ceiling {c}\u2013{d}%", 22, MUT))
    return r + t(x, y+68, "share of round trips, scale 0 to 24%", 22, MUT)

def _pair(x, y, a, b, top, la, lb):
    s = lambda v: W * v / top
    return (bar(x, y, W, 14, a / top, GRAY) + t(x + s(a) + 8 if s(a) < W - 120 else x + W - 4, y + 13, la, 22, MUT, 400, "start" if s(a) < W - 120 else "end")
            + bar(x, y + 26, W, 14, b / top) + t(x + s(b) + 8, y + 39, lb, 22, ACC, 700))
def v_hk_rr(x, y):
    a, b = D["hk_rr"]
    return _pair(x, y, a, b, 100, f"year {a}", f"hooks on {b}") + t(x, y + 68, "re-reads per 100 reads, Claude Code", 22, MUT)
def v_hk_cost(x, y):
    a, b = D["hk_day"]
    return _pair(x, y, a, b, 400, f"Dec ${a}/day", f"hooks on ${b}/day") + t(x, y + 68, "Claude Code spend per day", 22, MUT)

def infographic():
    b = t(40, 74, "Hungry Harnesses", 64, ACC, 800)
    b += t(40, 118, f'{D["calls"]} AI coding-agent tool calls', 30, FG, 700)
    b += t(40, 152, "Claude Code + Codex, Feb to Dec 2026 · n=1 developer", 26, MUT)
    P = [
     ("MEASURED, TIME SHARE ESTIMATE", True, f'{D["wait"]}%', "of tool calls were polling or waiting: about 30% of agent time.", v_wait),
     ("ESTIMATE · CLAUDE CODE", False, f'{D["reread"]}%', "of reads of an already-read file were re-reads.", v_reread),
     ("MEASURED · n=114,435", True, f'{D["rtk"]}%', "output cut by rtk; 96% of commands unchanged. Bill saving 0.1\u20131.2%. TOON: 0.02%.", v_rtk),
     ("MEASURED", True, f'{D["top10"]}%', "of Claude Code spend sat in the 10 costliest sessions. Sub-agents: 55\u201383% of the top six.", v_top),
     ("MEASURED · BAYESIAN MODEL", True, "−2.3 pp", "Sonnet 5.5 fails less at 150k+ context: 5.10% to 2.82%.", v_ctx),
     ("ESTIMATE", False, "2\u20134%", "realistic round-trip saving from batching read-only runs (17\u201318% of calls sit in runs).", v_batch),
     ("MEASURED · HOOKS ON*", True, "\u221250%", "re-reads vs the year before. Polling \u221266%, dumps \u221246%.", v_hk_rr),
     ("ESTIMATE · NOT CREDITED*", False, "\u221248%", "Claude Code spend per day; cost per call \u221262%. Weekend, other work.", v_hk_cost),
    ]
    for i, (tg, m, n, tx, v) in enumerate(P):
        b += panel(40 + (i % 2) * 520, 170 + (i // 2) * 318, tg, m, n, tx, v)
    b += f'<rect x="40" y="1454" width="1000" height="118" rx="16" fill="#eef0ff" stroke="{LINE}" stroke-width="2"/>'
    b += lines(64, 1492, "Also: ~12k of 46k input tokens on a trivial call are rules, memory and skills (estimate). A per-command run-time lookup caught ~3% of long calls.", 26, 76, FG, 32)
    b += t(64, 1556, "What works: deterministic pre-tool hooks. Prose rules did not stick.", 26, ACC, 700)
    b += t(40, 1604, D["cta"].capitalize().replace("/cc-retrospect:warehouse","/cc-retrospect:warehouse").replace("Measure","Measure"), 26, FG, 400)
    b += t(40, 1648, "cc-retrospect · " + D["url"], 26, ACC, 700)
    b += t(40, 1694, "* Hooks on about two days (Dec 18\u201320, 2026), 11\u201317 sessions; observational.", 22, MUT)
    return svg(1080, 1720, "Hungry Harnesses: what 612,050 AI coding agent tool calls show",
               "Six findings from 612,050 Claude Code and Codex tool calls by one developer: waiting 13.7%, re-reads 53.9%, compression 2.1%, top-10 sessions 59% of spend, Sonnet 5.5 failure rate -2.3 pp at long context, batching saves 2-4%; with the hooks on (about two days) re-reads halved and spend per day fell 48%, not credited to the hooks.", b)

def og():
    b = f'<rect x="0" y="0" width="12" height="630" fill="{ACC}"/>'
    b += t(60, 100, "Hungry Harnesses", 64, ACC, 800)
    b += t(60, 148, f'What {D["calls"]} AI coding-agent tool calls show', 34, FG, 700)
    b += t(60, 188, "Claude Code + Codex · n=1 developer", 26, MUT)
    S = [(f'{D["wait"]}%', "of calls were polling or waiting"),
         (f'{D["rtk"]}%', "output cut by compression; barely pays"),
         ("−2.3 pp", "Sonnet 5.5 fails less at long context")]
    for i, (n, l) in enumerate(S):
        x = 60 + i * 372
        b += f'<rect x="{x}" y="236" width="348" height="240" rx="16" fill="{CARD}" stroke="{LINE}" stroke-width="2"/>'
        b += t(x + 24, 340, n, 72, FG, 800) + lines(x + 24, 392, l, 26, 24, MUT)
    b += t(60, 566, D["url"], 30, ACC, 700)
    b += t(60, 604, "measured on 612,050 real calls", 22, MUT)
    return svg(1200, 630, "Hungry Harnesses: what 612,050 AI coding agent tool calls show",
               "Share card: 13.7% of calls were waiting, compression cut output 2.1%, Sonnet 5.5 fails less at long context.", b)

if __name__ == "__main__":
    for name, s, w in (("research-infographic", infographic(), 1080), ("research-og", og(), 1200)):
        src = OUT / "src" / f"{name}.svg" if name == "research-og" else OUT / f"{name}.svg"
        src.write_text(s)
        subprocess.run(["rsvg-convert", "-w", str(w), str(src), "-o", str(OUT / f"{name}.png")], check=True)
        print(src)
