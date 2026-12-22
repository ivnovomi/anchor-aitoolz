# usage: render.py html_path out_png width height [scale] [transparent]
import sys, pathlib
from playwright.sync_api import sync_playwright
jobs=[]
args=sys.argv[1:]
# allow batch file: render.py --batch jobs.txt  (lines: html|out|w|h|scale|transparent)
if args[0]=="--batch":
    for line in pathlib.Path(args[1]).read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            p=line.split('|'); jobs.append(p)
else:
    jobs.append(args)
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="msedge", headless=True)
    for j in jobs:
        html,out,w,h=j[0],j[1],int(j[2]),int(j[3])
        scale=float(j[4]) if len(j)>4 and j[4] else 1
        transp=len(j)>5 and j[5]=="1"
        pg=b.new_page(viewport={"width":w,"height":h},device_scale_factor=scale)
        pg.goto(pathlib.Path(html).resolve().as_uri())
        pg.wait_for_load_state("networkidle")
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(150)
        pg.screenshot(path=out, omit_background=transp, clip={"x":0,"y":0,"width":w,"height":h})
        pg.close(); print("ok",out)
    b.close()
