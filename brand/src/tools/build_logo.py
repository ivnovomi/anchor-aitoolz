import json, os, pathlib
OUT=pathlib.Path(r"C:/Users/ivnov/Development/anchor-aitoolz/brand/logo")
W=json.load(open(pathlib.Path(__file__).parent.parent/"wordmark.json"))
C=dict(abyss="#07131F",hull="#0F2436",chart="#F3EFE6",ink="#0B1A28",signal="#E9A23B",bronze="#9A5A08",black="#000000",white="#FFFFFF")
SW=6.5; SR=5
def mark(col, tx=0, ty=0, scale=1):
    return (f'<g transform="translate({tx:g} {ty:g}) scale({scale:g}) translate(0 1.5)" fill="none" stroke="{col}" stroke-width="{SW}">'
            f'<circle cx="32" cy="10" r="6"/><path d="M32 16V57"/>'
            f'<path d="M10 31V35A22 22 0 0 0 54 35V31"/>'
            f'<circle cx="10" cy="{31-SR}" r="{SR}"/><circle cx="54" cy="{31-SR}" r="{SR}"/></g>')
INK_L, INK_W = 13.9, 5602.5   # left side bearing of A, ink width (font units)
def word(col, x_ink, y_top, cap):
    s=cap/W['cap']; tx=x_ink-INK_L*s
    return f'<path transform="translate({tx:.3f} {y_top:.3f}) scale({s:.6f})" fill="{col}" d="{W["d"]}"/>', INK_W*s
def svg(vb, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" role="img" aria-label="{title}">'
            f'<title>{title}</title>{body}</svg>\n')
def write(name, s):
    sub = "app-icon" if name.startswith("app-icon") else "favicon" if name.startswith("favicon") else "svg"
    (OUT/sub).mkdir(exist_ok=True); (OUT/sub/name).write_text(s, encoding="utf-8"); print(name)
schemes={  # name: (mark color, word color)
 "light":(C['bronze'],C['ink']), "dark":(C['signal'],C['chart']),
 "ink":(C['ink'],C['ink']), "black":(C['black'],C['black']), "white":(C['white'],C['white'])}
M=2  # safety margin, no clipping
for n,(mc,wc) in schemes.items():
    # symbol
    write(f"anchor-symbol-{n}.svg", svg(f"{-M} {-M} {64+2*M} {64+2*M}", mark(mc), "ANCHOR symbol"))
    # wordmark
    cap=36; p,wd=word(wc, 0, 0.5, cap)
    write(f"anchor-wordmark-{n}.svg", svg(f"{-M} {-M} {wd+2*M:.2f} {cap+1+2*M}", p, "ANCHOR"))
    # horizontal
    p,wd=word(wc, 86, 32-cap/2, cap)
    write(f"anchor-lockup-horizontal-{n}.svg", svg(f"{-M} {-M} {86+wd+2*M:.2f} {64+2*M}", mark(mc)+p, "ANCHOR"))
    # stacked
    cap2=24; s2=cap2/W['cap']; wd2=INK_W*s2
    p,_=word(wc, 0, 100, cap2)
    write(f"anchor-lockup-stacked-{n}.svg", svg(f"{-M} {-M} {wd2+2*M:.2f} {100+cap2+1+2*M}", mark(mc, (wd2-80)/2, 0, 1.25)+p, "ANCHOR"))
# app icon / favicon tile: 64 grid tile, mark at 70%
def tile(r=14):
    k=0.70; off=(64-64*k)/2
    return (f'<rect width="64" height="64" rx="{r}" fill="{C["abyss"]}"/>'
            f'<rect x="0.4" y="0.4" width="63.2" height="63.2" rx="{r-0.4}" fill="none" stroke="#1B3A54" stroke-width="0.8"/>'
            + mark(C['signal'], off, off, k))
write("app-icon.svg", svg("0 0 64 64", tile(), "ANCHOR"))
# favicon: tighter crop for 16px legibility
# favicon: same construction, grid-fitted to a 16 px pixel grid for tab legibility
FAV=(f'<rect width="16" height="16" rx="3" fill="{C["abyss"]}"/>'
     f'<g fill="none" stroke="{C["signal"]}"><circle cx="8" cy="3.4" r="1.9" stroke-width="1.5"/>'
     f'<path d="M8 5.2V13.6" stroke-width="2"/>'
     f'<path d="M2.9 7.6V8.6A5.1 5.1 0 0 0 13.1 8.6V7.6" stroke-width="1.6"/>'
     f'<circle cx="2.9" cy="5.6" r="1.3" stroke-width="1.3"/><circle cx="13.1" cy="5.6" r="1.3" stroke-width="1.3"/></g>')
write("favicon.svg", svg("0 0 16 16", FAV, "ANCHOR"))
