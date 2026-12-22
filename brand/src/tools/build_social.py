"""Generates brand/src/*.html social artwork sources and brand/social render jobs."""
import json, math, pathlib, sys
ROOT = pathlib.Path(r"C:/Users/ivnov/Development/anchor-aitoolz/brand")
SRC, SOC = ROOT / "src", ROOT / "social"
TOOLS = pathlib.Path(__file__).parent
W = json.load(open(TOOLS.parent / "wordmark.json"))
ASSET = {k: (SRC / "assets" / f"contours-{k}.svg").read_text() for k in ("wide", "tall", "square")}
PHOTO = "../_vendor/images/unsplash-hco-ripples-ET7HhIWd3SQ.jpg"
INK_L, INK_W = 13.9, 5602.5

def mark_g(col, sw=6.5):
    return (f'<g transform="translate(0 1.5)" fill="none" stroke="{col}" stroke-width="{sw}">'
            '<circle cx="32" cy="10" r="6"/><path d="M32 16V57"/><path d="M10 31V35A22 22 0 0 0 54 35V31"/>'
            '<circle cx="10" cy="26" r="5"/><circle cx="54" cy="26" r="5"/></g>')

def mark(size, col="var(--signal)", style=""):
    return f'<svg width="{size}" height="{size}" viewBox="-2 -2 68 68" style="{style}">{mark_g(col)}</svg>'

def lockup(height, mcol="var(--signal)", wcol="currentColor", style=""):
    cap = 36; s = cap / W["cap"]; wd = INK_W * s; tx = 86 - INK_L * s
    vbw = 86 + wd + 4
    return (f'<svg height="{height}" viewBox="-2 -2 {vbw:.1f} 68" style="display:block;{style}">{mark_g(mcol)}'
            f'<path transform="translate({tx:.3f} {32-cap/2}) scale({s:.6f})" fill="{wcol}" d="{W["d"]}"/></svg>')

def wordmark(height, col="currentColor"):
    s = 36 / W["cap"]; wd = INK_W * s
    return (f'<svg height="{height}" viewBox="-1 -1 {wd+2:.1f} 39" style="display:block">'
            f'<path transform="translate({-INK_L*s:.3f} .5) scale({s:.6f})" fill="{col}" d="{W["d"]}"/></svg>')

def ticks(w, h, step=40, col="rgba(143,163,182,.30)"):
    """Graduated chart neatline: alternating filled/empty segments like a nautical chart border."""
    t = []
    band = 6
    for x in range(0, w, step):
        if (x // step) % 2 == 0:
            t.append(f'<rect x="{x}" y="0" width="{step}" height="{band}"/><rect x="{x}" y="{h-band}" width="{step}" height="{band}"/>')
    for y in range(0, h, step):
        if (y // step) % 2 == 0:
            t.append(f'<rect x="0" y="{y}" width="{band}" height="{step}"/><rect x="{w-band}" y="{y}" width="{band}" height="{step}"/>')
    return (f'<svg class="ticks" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="{col}">'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" fill="none" stroke="{col}"/>'
            f'<rect x="{band}.5" y="{band}.5" width="{w-2*band-1}" height="{h-2*band-1}" fill="none" stroke="{col}"/>'
            + "".join(t) + "</svg>")

def frame(x, y, w, h, col="rgba(143,163,182,.26)"):
    return f'<div class="frame" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;border:none">{ticks(w, h, col=col)}</div>'

NODES = ["memory", "context", "guardian", "state", "recovery", "research", "graph"]
def graph(size, labels=NODES, col="var(--fog)", accent="var(--signal)", label_px=13, start=-90, ring_r=None, show_labels=True, lab_col="var(--fog)"):
    """Knowledge-graph constellation: the anchor at the hub, subsystems as ring nodes."""
    c = size / 2; R = ring_r or size * 0.38; n = len(labels); out = []
    pts = []
    for i, lab in enumerate(labels):
        a = math.radians(start + 360 * i / n)
        pts.append((c + R * math.cos(a), c + R * math.sin(a), lab, a))
    # outer chain + a few chords (dashed) — the "links"
    for i in range(n):
        x1, y1, *_ = pts[i]; x2, y2, *_ = pts[(i + 1) % n]
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-opacity=".28" stroke-width="1.2" stroke-dasharray="3 6"/>')
    for i in range(n):
        x, y, *_ = pts[i]
        out.append(f'<line x1="{c}" y1="{c}" x2="{x:.1f}" y2="{y:.1f}" stroke="{col}" stroke-opacity=".45" stroke-width="1.4"/>')
    nr = size * 0.022
    for x, y, lab, a in pts:
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{nr:.1f}" fill="var(--bg,#07131F)" stroke="{col}" stroke-width="{nr*0.55:.1f}"/>')
        if show_labels:
            lx = x + math.cos(a) * nr * 2.6; ly = y + math.sin(a) * nr * 2.6 + label_px * 0.35
            anchor = "middle" if abs(math.cos(a)) < 0.3 else ("start" if math.cos(a) > 0 else "end")
            out.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" font-family="JetBrains Mono" font-size="{label_px}" letter-spacing="1.6" fill="{lab_col}">{lab.upper()}</text>')
    hub = size * 0.25
    out.append(f'<circle cx="{c}" cy="{c}" r="{hub*0.78:.1f}" fill="var(--bg,#07131F)"/>')
    out.append(f'<circle cx="{c}" cy="{c}" r="{hub*0.78:.1f}" fill="none" stroke="{accent}" stroke-opacity=".35" stroke-width="1.2"/>')
    out.append(f'<g transform="translate({c-hub/2:.1f} {c-hub/2:.1f}) scale({hub/64:.4f})">{mark_g(accent)}</g>')
    return f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" overflow="visible">{"".join(out)}</svg>'

def grain(w, h):
    return (f'<svg class="layer grain" width="{w}" height="{h}"><filter id="n"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" stitchTiles="stitch"/>'
            f'<feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .9 0"/></filter><rect width="100%" height="100%" filter="url(#n)"/></svg>')

def page(name, w, h, body, paper=False, contour="wide", extra_css="", vignette=True, title="ANCHOR"):
    cls = "paper" if paper else ""
    bg = "#F3EFE6" if paper else "#07131F"
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title} — {name} ({w}x{h})</title>
<link rel="stylesheet" href="brand.css">
<style>:root{{--w:{w}px;--h:{h}px;--bg:{bg}}}{extra_css}</style></head>
<body class="{cls}">
{f'<div class="layer contours">{ASSET[contour]}</div>' if contour else ''}
{'<div class="layer vignette"></div>' if vignette else ''}
{grain(w, h)}
{body}
</body></html>"""
    (SRC / f"{name}.html").write_text(html, encoding="utf-8")
    return f"{SRC / (name + '.html')}|{SOC / (name + '.png')}|{w}|{h}|1"

JOBS = []
STATUS = 'v0.1.0 · specification phase · in development'

# ---------- 1. GitHub social preview 1280x640 (safe area: 40px inset) ----------
JOBS.append(page("github-social-1280x640", 1280, 640, f"""
{frame(40, 40, 1200, 560)}
<div style="position:absolute;left:96px;top:104px;width:640px">
  {lockup(78, wcol='var(--chart)')}
  <div class="headline" style="font-size:58px;margin-top:58px">Agents change.<br><span class="signal">The project holds.</span></div>
  <div class="sub" style="font-size:23px;margin-top:24px;width:560px">Local-first continuity infrastructure for AI coding agents — memory, context and guardrails that live in your repo.</div>
</div>
<div style="position:absolute;left:96px;bottom:86px;display:flex;gap:22px;align-items:center">
  <span class="pill">In development</span><span class="label">anchor-aitoolz · Python · local · offline · git</span>
</div>
<div style="position:absolute;left:782px;top:120px">{graph(400, label_px=12)}</div>
"""))

# ---------- 2. README hero 1280x400, dark + light ----------
for paper in (False, True):
    nm = "readme-hero-light-1280x400" if paper else "readme-hero-dark-1280x400"
    mc = "var(--bronze)" if paper else "var(--signal)"; wc = "var(--ink)" if paper else "var(--chart)"
    fc = "rgba(11,26,40,.16)" if paper else "rgba(143,163,182,.26)"
    JOBS.append(page(nm, 1280, 400, f"""
{frame(24, 24, 1232, 352, col=fc)}
<div style="position:absolute;left:84px;top:92px">
  {lockup(64, mcol=mc, wcol=wc)}
  <div class="headline" style="font-size:40px;margin-top:40px;font-weight:600">Agents change. <span class="signal">The project holds.</span></div>
  <div class="sub" style="font-size:19px;margin-top:14px">Local-first AI project continuity infrastructure · vendor-agnostic · plain text in Git</div>
</div>
<div style="position:absolute;right:120px;top:62px">{graph(276, label_px=10, col='var(--slate)' if paper else 'var(--fog)', accent=mc, lab_col='var(--slate)' if paper else 'var(--fog)')}</div>
<div class="label" style="position:absolute;left:84px;bottom:52px;font-size:12px">{STATUS}</div>
""", paper=paper))

# ---------- 3. Open Graph 1200x630 ----------
JOBS.append(page("og-1200x630", 1200, 630, f"""
{frame(36, 36, 1128, 558)}
<div style="position:absolute;left:92px;top:96px">{lockup(60, wcol='var(--chart)')}</div>
<div class="headline" style="position:absolute;left:92px;top:212px;font-size:66px;white-space:nowrap">Your project’s memory,<br><span class="signal">anchored.</span></div>
<div class="sub" style="position:absolute;left:92px;top:378px;font-size:24px;width:580px">Continuity across sessions, agents and time. Runs on your machine. No cloud backend.</div>
<div style="position:absolute;left:92px;bottom:84px;display:flex;gap:22px;align-items:center"><span class="pill">In development</span><span class="label">github · anchor-aitoolz</span></div>
<div style="position:absolute;right:84px;top:168px;opacity:.95">{graph(300, show_labels=False)}</div>
"""))

# ---------- 4. X header 1500x500 (avatar overlaps bottom-left ~ 0-400 x 300-500) ----------
JOBS.append(page("x-header-1500x500", 1500, 500, f"""
<div style="position:absolute;right:120px;top:118px;text-align:right">
  <div class="label" style="margin-bottom:26px">AI project continuity infrastructure</div>
  <div class="headline" style="font-size:66px">Agents change.<br><span class="signal">The project holds.</span></div>
  <div class="label" style="margin-top:30px">local-first · vendor-agnostic · in development</div>
</div>
<div style="position:absolute;left:430px;top:100px;opacity:.9">{graph(300, show_labels=False)}</div>
""", extra_css=".vignette{background:radial-gradient(90% 120% at 75% 50%,transparent 20%,rgba(7,19,31,.9) 100%)}"))

# ---------- 5. LinkedIn banner 1584x396 (avatar overlaps left ~0-560 bottom) ----------
JOBS.append(page("linkedin-banner-1584x396", 1584, 396, f"""
<div style="position:absolute;left:600px;top:72px">{lockup(46, wcol='var(--chart)')}</div>
<div class="headline" style="position:absolute;left:600px;top:150px;font-size:42px;font-weight:600">Agents change.<br><span class="signal">The project holds.</span></div>
<div class="label" style="position:absolute;left:600px;top:272px;font-size:13px">local-first continuity for AI coding agents · in development</div>
<div style="position:absolute;right:90px;top:58px;opacity:.9">{graph(280, show_labels=False)}</div>
""", extra_css=".vignette{background:linear-gradient(90deg,rgba(7,19,31,.6),transparent 40%)}"))

# ---------- 6. Square campaign posts 1080x1080 ----------
FOOT = f"""<div style="position:absolute;left:90px;right:90px;bottom:80px;display:flex;justify-content:space-between;align-items:center">
  {lockup(40, wcol='var(--chart)')}<span class="label" style="font-size:14px">in development · v0.1.0</span></div>"""

JOBS.append(page("post-01-problem-1080x1080", 1080, 1080, f"""
{frame(40, 40, 1000, 1000)}
<div class="label signal" style="position:absolute;left:90px;top:108px;font-size:17px">01 — The problem</div>
<div class="headline" style="position:absolute;left:90px;top:160px;font-size:88px;width:900px">Your agent forgot<br>everything.<br><span class="signal">Again.</span></div>
<div class="term" style="position:absolute;left:90px;top:540px;width:900px;--tf:21px">
 <div class="bar"><i></i><i></i><i></i><span>session 14 · yesterday’s context</span></div>
<pre><span class="dim">›</span> context compacted <span class="dim">— earlier messages dropped</span>
<span class="dim">›</span> decision “keep SQLite, no ORM” <span class="warn">not found</span>
<span class="dim">›</span> src/core/ledger.py <span class="warn">overwritten</span> <span class="dim">by new session</span>
<span class="dim">›</span> “What were we working on?”<span class="cur"></span></pre>
</div>
{FOOT}
""", contour="square"))

JOBS.append(page("post-02-idea-1080x1080", 1080, 1080, f"""
{frame(40, 40, 1000, 1000)}
<div class="label signal" style="position:absolute;left:90px;top:108px;font-size:17px">02 — The idea</div>
<div class="headline" style="position:absolute;left:90px;top:160px;font-size:80px;width:900px">Agents change.<br><span class="signal">The project holds.</span></div>
<div class="sub" style="position:absolute;left:90px;top:362px;font-size:26px;width:820px">ANCHOR keeps a project’s knowledge in plain text, in your repo — and hands each agent exactly the context it needs.</div>
<div style="position:absolute;left:330px;top:478px">{graph(420, label_px=14)}</div>
{FOOT}
""", contour="square"))

JOBS.append(page("post-03-cli-1080x1080", 1080, 1080, f"""
{frame(40, 40, 1000, 1000)}
<div class="label signal" style="position:absolute;left:90px;top:108px;font-size:17px">03 — A CLI moment</div>
<div class="headline" style="position:absolute;left:90px;top:160px;font-size:80px;width:900px">New session.<br><span class="signal">Same project.</span></div>
<div class="term" style="position:absolute;left:90px;top:400px;width:900px;--tf:21px">
 <div class="bar"><i></i><i></i><i></i><span>~/code/ledger</span></div>
<pre><span class="p">$</span> anchor recover
<span class="dim">  snapshot  2026-12-21 18:04 · git a1c9e3f</span>
<span class="ok">  ✓</span> decisions     12 entries restored
<span class="ok">  ✓</span> state         last task: auth refactor
<span class="ok">  ✓</span> guardian      L3 on src/core/ · unchanged
<span class="warn">  ?</span> 1 claim could not be verified <span class="dim">→ flagged for you</span>

<span class="p">$</span> anchor context --budget 8k <span class="dim">› context.md</span><span class="cur"></span></pre>
</div>
<div class="label" style="position:absolute;left:90px;top:878px;font-size:13px;letter-spacing:.1em">Design preview · output is illustrative · ANCHOR is in development</div>
{FOOT}
""", contour="square"))

JOBS.append(page("post-04-principles-1080x1080", 1080, 1080, f"""
{frame(40, 40, 1000, 1000)}
<div class="label signal" style="position:absolute;left:90px;top:108px;font-size:17px">04 — What it stands on</div>
<div class="headline" style="position:absolute;left:90px;top:160px;font-size:72px;width:900px">Built to be <span class="signal">trusted</span>,<br>not just used.</div>
<div style="position:absolute;left:90px;top:420px;width:900px;display:grid;grid-template-columns:1fr 1fr;gap:44px 48px">
 {''.join(f'<div style="border-top:1px solid rgba(143,163,182,.35);padding-top:18px"><div class="label signal" style="font-size:16px">{k}</div><div class="sub" style="font-size:31px;margin-top:14px;color:#E3E8EC">{v}</div></div>' for k,v in [
   ("01 · local","Runs on your machine. Works offline. No cloud backend."),
   ("02 · plain text","The source of truth is text, versioned in Git."),
   ("03 · honest","Never claims a guarantee it cannot prove."),
   ("04 · yours","The human stays the final authority. Any agent, any vendor.")])}
</div>
{FOOT}
""", contour="square"))

# ---------- 7. Story 1080x1920 (photo duotone; safe zone 250px top/bottom) ----------
JOBS.append(page("story-1080x1920", 1080, 1920, f"""
<div class="layer" style="background:url('{PHOTO}') center 18%/cover;filter:grayscale(1) contrast(1.15) brightness(.85)"></div>
<div class="layer" style="background:#0F2436;mix-blend-mode:color"></div>
<div class="layer" style="background:linear-gradient(180deg,rgba(7,19,31,.96) 0%,rgba(7,19,31,.72) 38%,rgba(7,19,31,.62) 66%,rgba(7,19,31,.95) 100%)"></div>
<div style="position:absolute;left:90px;top:300px">{mark(150)}</div>
<div class="label signal" style="position:absolute;left:96px;top:520px;font-size:20px">ANCHOR · coming soon</div>
<div class="headline" style="position:absolute;left:90px;top:580px;font-size:118px;width:920px">Agents<br>change.<br><span class="signal">The project<br>holds.</span></div>
<div class="sub" style="position:absolute;left:94px;top:1180px;font-size:32px;width:820px;color:#DCE3E9">Local-first continuity infrastructure for AI coding agents. Memory, context and guardrails — in plain text, in your repo.</div>
<div style="position:absolute;left:94px;bottom:300px;display:flex;flex-direction:column;gap:22px">
  <span class="pill" style="--pill:20px;align-self:flex-start">In development · v0.1.0</span>
  <span class="label" style="font-size:20px;color:#C9D3DC">github · anchor-aitoolz</span></div>
""", contour=None, vignette=False))

# ---------- 8. Thumbnail 1280x720 ----------
JOBS.append(page("thumbnail-1280x720", 1280, 720, f"""
<div class="layer" style="background:url('{PHOTO}') center 30%/cover;filter:grayscale(1) contrast(1.2) brightness(.7)"></div>
<div class="layer" style="background:#0F2436;mix-blend-mode:color"></div>
<div class="layer" style="background:linear-gradient(90deg,rgba(7,19,31,.97) 0%,rgba(7,19,31,.85) 52%,rgba(7,19,31,.35) 100%)"></div>
<div style="position:absolute;left:80px;top:84px">{lockup(52, wcol='var(--chart)')}</div>
<div class="headline" style="position:absolute;left:76px;top:200px;font-size:112px;width:820px;letter-spacing:-.03em">Context that<br><span class="signal">stays put.</span></div>
<div class="label" style="position:absolute;left:82px;bottom:84px;font-size:18px">Local-first continuity for AI coding agents · in development</div>
<div style="position:absolute;right:70px;top:170px">{mark(380)}</div>
""", contour=None, vignette=False))

(TOOLS.parent / "social_jobs.txt").write_text("\n".join(JOBS))
print(len(JOBS), "pages")
