"""Generate local WLED maps from the corrected Rockface measurement snapshot."""
import json, csv
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
source = root / 'rockface-pixel-measurements.json'
records = {r['panel']:r for r in json.loads(source.read_text())['panels']}
preview = ['''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rockface • LED maps</title><style>
body{background:#101917;color:#eef8f2;font:16px system-ui;max-width:1080px;margin:4vw auto;padding:0 18px}
p{color:#b6cec5;line-height:1.6}section{background:#182522;border-radius:16px;padding:18px;margin:20px 0}
.grid{display:grid;gap:1px;font:11px monospace;text-align:center;align-items:center}
i{display:block;border-radius:3px;height:13px;background:#22312e}i:hover{outline:2px solid white}
b{padding:9px 0}output{display:block;padding-top:14px;min-height:24px;color:#ffe09d}
</style><h1>Rockface · WLED maps</h1><p>Front view, bottom aligned. Column numbers run left to right within each panel. Dark cells are gaps. Point at or tap a pixel to see its address. Arrows show wiring direction.</p>''']
files=[]
for dq,ids in [(1,[1,2]),(2,[3,4,5])]:
    folder=root/f'Dig-Quad-{dq}'
    folder.mkdir(exist_ok=True)
    cols=[]; hidden=set(); offset=0; labels=[]; header=''
    for panel in ids:
        r=records[panel]; size=r['configuredOutputLength']
        assert r['outputStart']==offset and not r['manualHidden'] and not r['columnEnds']
        def address(n):
            return offset + (size-n if r['reversed'] else n-1)
        runs=[]; start=1+r['leadingHidden']
        count={1:14,2:23,3:13,4:10,5:10}[panel]
        used=set()
        for j in range(1,count+1):
            length=r['draftCounts'][str(j)]
            down=r['orientation'].startswith('top') == (j%2==1)
            run=list(range(start,start+length))
            used.update(run)
            if not down: run.reverse()
            runs.append((down,[(address(n),n) for n in run]))
            gap=r['trailingHidden'] if j==count else r['junctionHidden'][str(j)]
            start+=length+gap
        assert start==size+1
        hidden.update(address(n) for n in range(1,size+1) if n not in used)
        if r['orientation'].endswith('right'): runs.reverse()
        color=['','#5bdbb6','#ffbd73','#78beff','#e99bbd','#b6df75'][panel]
        header+=f'<b style="grid-column:span {count};color:{color}">Panel {panel}</b>'
        for c,(down,run) in enumerate(runs,1):
            cols.append(run); labels.append((panel,c,color,'↓' if down else '↑'))
        offset+=size
    w=len(cols); h=max(map(len,cols)); flat=[]; rows=[]
    tiles=header+''.join(f'<span>{c}{arrow}</span>' for p,c,color,arrow in labels)
    for y in range(h):
        for x,col in enumerate(cols):
            k=y-h+len(col)
            if k<0:
                flat.append(-1);tiles+='<i></i>';continue
            a,n=col[k];p,c,color,arrow=labels[x]
            flat.append(a);rows.append((x,y,p,c,n,a))
            desc=f'Panel {p} · C{c} · Physical pixel {n} · WLED index {a} · ({x}, {y})'
            tiles+=f'<i style="background:{color}" title="{desc}"></i>'
    visible=[a for a in flat if a>=0]
    assert len(flat)==w*h and len(set(visible))==len(visible)
    assert set(visible)==set(range(offset))-hidden
    assert len(visible)==(1224 if dq==1 else 1045)
    path=folder/'ledmap.json'
    path.write_text(json.dumps(dict(width=w,height=h,map=flat),separators=(',',':'))+'\n')
    with (folder/'addresses.csv').open('w',newline='') as f:
        writer=csv.writer(f);writer.writerow(['x','y','panel','column','physical_pixel','wled_index']);writer.writerows(rows)
    files.extend([path,folder/'addresses.csv'])
    title=f'Dig-Quad {dq} · {w} × {h}'
    detail=f'{len(visible):,} visible pixels · {len(hidden)} hidden pixels excluded · {flat.count(-1)} gap cells'
    print(title,detail)
    preview.append(f'<section><h2>{title}</h2><p>{detail}</p><div style="overflow:auto"><div class="grid" style="grid-template-columns:repeat({w},1fr);min-width:{w*22}px">{tiles}</div></div><output>Choose a pixel</output></section>')
preview.append("""<script>for(let event of ['pointerover','click'])document.addEventListener(event,e=>{if(e.target.title)e.target.closest('section').querySelector('output').textContent=e.target.title})</script>""")
(root/'preview.html').write_text(''.join(preview))
with ZipFile(root/'Rockface-WLED-maps.zip','w',ZIP_DEFLATED) as z:
    for f in files+[root/'preview.html']:z.write(f,f.relative_to(root))
