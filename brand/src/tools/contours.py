import numpy as np, contourpy, sys
seed,W,H,levels,out=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),sys.argv[5]
rng=np.random.default_rng(seed); n=4
xs=np.linspace(0,W,W//n); ys=np.linspace(0,H,H//n); X,Y=np.meshgrid(xs,ys)
Z=np.zeros_like(X)
for k in range(38):
    cx,cy=rng.uniform(-0.1*W,1.1*W),rng.uniform(-0.1*H,1.1*H); s=rng.uniform(0.08,0.32)*W; a=rng.uniform(-1,1)
    Z+=a*np.exp(-((X-cx)**2+(Y-cy)**2)/(2*s*s))
Z+=0.15*np.sin(X/W*5+Y/H*2)
gen=contourpy.contour_generator(X,Y,Z,line_type=contourpy.LineType.Separate)
lv=np.linspace(Z.min(),Z.max(),levels+2)[1:-1]
paths=[]
for i,l in enumerate(lv):
    for seg in gen.lines(l):
        if len(seg)<6: continue
        seg=seg[::2] if len(seg)>40 else seg
        d="M"+" ".join(f"{x:.1f} {y:.1f}" for x,y in seg)
        major= i%5==0
        paths.append(f'<path d="{d}" class="{"mj" if major else "mn"}"/>')
svg=(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice">'
     '<style>path{fill:none;stroke:var(--c,#8FA3B6);vector-effect:non-scaling-stroke}.mn{stroke-width:1;opacity:var(--mn,.18)}.mj{stroke-width:1.6;opacity:var(--mj,.38)}</style>'
     + "".join(paths)+'</svg>')
open(out,'w').write(svg); print(len(paths), len(svg)//1024,"KB")
