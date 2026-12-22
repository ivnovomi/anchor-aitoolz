import re, pathlib, math
L=pathlib.Path(r"C:/Users/ivnov/Development/anchor-aitoolz/brand/logo"); P=L/"png"; P.mkdir(exist_ok=True)
WR=pathlib.Path("wrap"); jobs=[]
def job(svg, out, w):
    src=L/("app-icon" if svg.startswith("app") else "favicon" if svg.startswith("fav") else "svg")/svg
    vb=[float(x) for x in re.search(r'viewBox="([^"]+)"',src.read_text()).group(1).split()]
    h=round(w*vb[3]/vb[2]); html=WR/(out+".html")
    html.write_text(f'<html><body style="margin:0;background:transparent"><img src="{src.as_uri()}" style="display:block;width:{w}px;height:{h}px"></body></html>')
    dest = (L/"app-icon"/f"{out}.png") if out.startswith("app-icon") else (L/"favicon"/("apple-touch-icon-180.png" if out=="app-icon-180" else f"{out}.png")) if out.startswith("fav") else P/f"{out}.png"
    if out=="app-icon-180": dest=L/"favicon"/"apple-touch-icon-180.png"
    jobs.append(f"{html}|{dest}|{w}|{h}|1|1")
for n in ["light","dark","ink","black","white"]:
    for w in (512,1024,2048): job(f"anchor-lockup-horizontal-{n}.svg", f"anchor-lockup-horizontal-{n}-{w}w", w)
    for w in (512,1024): job(f"anchor-lockup-stacked-{n}.svg", f"anchor-lockup-stacked-{n}-{w}w", w)
    for w in (64,128,256,512,1024): job(f"anchor-symbol-{n}.svg", f"anchor-symbol-{n}-{w}", w)
    job(f"anchor-wordmark-{n}.svg", f"anchor-wordmark-{n}-1024w", 1024)
for w in (180,512,1024): job("app-icon.svg", f"app-icon-{w}", w)
for w in (16,32,48): job("favicon.svg", f"favicon-{w}", w)
pathlib.Path("jobs.txt").write_text("\n".join(jobs)); print(len(jobs))
