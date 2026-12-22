# outline.py font text wdth wght tracking(em units/1000) -> prints JSON {d, width, ascent(capheight)}
import sys, json
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
font, text, wdth, wght, track = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
kernpairs=json.loads(sys.argv[6]) if len(sys.argv)>6 else {}
f=TTFont(font)
axes={a.axisTag for a in f['fvar'].axes}
loc={'wght':wght}
if 'wdth' in axes: loc['wdth']=wdth
f=instantiateVariableFont(f, loc)
upm=f['head'].unitsPerEm
gs=f.getGlyphSet(); cmap=f.getBestCmap()
cap=f['OS/2'].sCapHeight
x=0; pen=SVGPathPen(gs)
names=[cmap[ord(c)] for c in text]
kern={}
for i,n in enumerate(names):
    tp=TransformPen(pen,(1,0,0,-1,x,cap))  # flip y, baseline at y=cap so caps sit 0..cap
    gs[n].draw(tp)
    if i<len(names)-1:
        x+=gs[n].width + track*upm/1000 + kernpairs.get(text[i]+text[i+1],0)*upm/1000
    else:
        x+=gs[n].width
print(json.dumps({"d":pen.getCommands(),"width":x,"cap":cap,"upm":upm}))
