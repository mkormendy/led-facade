"""Draw the unfolded strings. Power tap positions come from diagrams 109–113."""
import re
import csv
import json
from pathlib import Path

root = Path(__file__).resolve().parent
destination = root.parent / 'images/history'
# Last left column, last face column, power connections (0 and N are ends).
plans = [(5,12,[0,8,14]), (2,18,[0,4,8,12,16,20]), (5,11,[0,6,12]),
         (2,8,[0,4,6,10]), (2,8,[0,4,10])]
ink, teal, orange, plum = '#183544', '#006762', '#ab4312', '#8a325e'

def draw(r):
    p = r['panel']
    q = 1 if p <= 2 else 2
    n = len(r['draftCounts'])
    total = r['configuredOutputLength']
    visible = sum(r['draftCounts'].values())
    left, face, taps = plans[p-1]
    step = 80 if n <= 14 else 66
    width = 120+n*step
    bottom = 305+17*(max(r['draftCounts'].values())-1)
    height = bottom+189
    def x(c):
        return 60+(c-.5)*step
    def y(row):
        return bottom-17*row
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
           f'<title>Panel {p} · front view · {total} physical pixels</title>',
           '<rect width="100%" height="100%" rx="16" fill="#fbfaf6"/>',
           '<g font-family="Helvetica Neue,Arial,sans-serif" font-weight="600">']
    def text(a,b,s,size=14,color=ink,align='middle'):
        out.append(f'<text x="{a}" y="{b}" font-size="{size}" text-anchor="{align}" fill="{color}">{s}</text>')
    def line(a,b,c,d,color=teal,weight=2):
        out.append(f'<path d="M{a} {b}L{c} {d}" stroke="{color}" stroke-width="{weight}"/>')
    def box(a,b,w,h,color,rad=4):
        out.append(f'<rect x="{a}" y="{b}" width="{w}" height="{h}" rx="{rad}" fill="{color}"/>')
    text(30,39,f'Panel {p}   /   {total} physical pixels',26,ink,'start')
    text(width-30,38,f'{visible} visible    +    {total-visible} hidden',19,teal,'end')
    bus = r['outputNumber']
    text(30,68,f"Dig-Quad {q}   ·   OUT {bus}   ·   GPIO {[2,4,12][bus-1]}   ·   Offset {r['outputStart']}   ·   " + ('Reversed' if r['reversed'] else 'Forward'),16,ink,'start')
    text(width-30,68,'FRONT VIEW   /   '+r['orientation'].upper()+' START',14,teal,'end')
    text(30,101,'POWER PLAN    /    +12 V and GND only',14,orange,'start')
    text(width-30,101,'Feed from '+('left' if p<=2 else 'right'),14,orange,'end')
    line(30 if p<=2 else width-30,132,60+step*(max(taps) if p<=2 else min(taps)),132,orange,4)
    for t in taps:
        a = 60+t*step
        box(a-6,126,12,12,orange,6)
        text(a,155,'C1' if not t else f'C{n}' if t==n else f'{t} / {t+1}',14,orange)
    out.append('<g transform="translate(0 54)">')
    right = r['orientation'].endswith('right')
    counts = list(r['draftCounts'][str(j)] for j in range(1,n+1))
    if right:
        counts.reverse()
    for i,(a,b,label) in enumerate([(0,left,'Left'),(left,face,'Face'),(face,n,'Right')]):
        box(62+a*step,168,(b-a)*step-4,bottom-105,['#e6eeef','#e0f2eb','#e6eeef'][i],8)
        text(60+(a+b)*step/2,189,f'{label} · {sum(counts[a:b])}',14)
    with (root/f'Dig-Quad-{q}/addresses.csv').open() as f:
        addresses = {int(d['physical_pixel']):(int(d['column']),int(d['y'])) for d in csv.DictReader(f) if int(d['panel'])==p}
    base = max(b for a,b in addresses.values())
    assert len(addresses)==visible
    number = 1
    def hidden(a,b,num):
        box(a-14,b-8,28,16,plum,5)
        text(a,b+4,num,11,'white')
    for j in range(1,n+1):
        c = n+1-j if right else j
        down = r['orientation'].startswith('top') == (j%2==1)
        length = counts[c-1]
        a = x(c)
        text(a,213,f'C{c} '+('↓' if down else '↑'),17,teal)
        text(a,232,f'{length} px',13)
        start,stop = (y(length-1),bottom) if down else (bottom,y(length-1))
        if j==1:
            b = start+(-20 if down else 20)
            line(a,b,a,start)
            assert r['leadingHidden']==1
            hidden(a,b,number)
            text(a+(30 if right else -30),b+5,'IN',13,plum)
            number+=1
        line(a,start,a,stop)
        for k in range(length):
            row = length-1-k if down else k
            assert addresses[number]==(c,base-row)
            b = y(row)
            box(a-16,b-7,32,14,teal if k in (0,length-1) else '#ffffff')
            text(a,b+4,number,11,'white' if k in (0,length-1) else ink)
            number+=1
        if j<n:
            next_c = c+(-1 if right else 1)
            dest = x(next_c)
            end = bottom if down else y(counts[next_c-1]-1)
            turn = bottom+22 if down else min(stop,end)-21
            line(a,stop+7*(1 if down else -1),a,turn)
            line(a,turn,dest,turn)
            line(dest,turn,dest,end+7*(1 if down else -1))
            gap = r['junctionHidden'][str(j)]
            for k in range(gap):
                hidden((a+dest)/2,turn+(k-(gap-1)/2)*18,number)
                number+=1
        else:
            for k in range(r['trailingHidden']):
                b = stop-(k+1)*20
                line(a,b+12,a,b+8)
                hidden(a,b,number)
                number+=1
            text(a+(-34 if right else 34),stop-20*r['trailingHidden']+5,'END',12,plum)
    assert number==total+1
    text(30,bottom+90,'Physical addresses   /   1-based per panel',15,ink,'start')
    text(width-30,bottom+90,'Teal: visible endpoints     •     Plum: concealed pixels',15,ink,'end')
    text(30,bottom+115,'Follow the arrows from IN. Counts above each column include visible pixels only.',14,teal,'start')
    out.append('</g>')
    # Give the concealed turn to the left span, regardless of data direction.
    edges = sorted(set([0, *taps, n]))
    cuts = [total if right else 0]
    for col in edges[1:-1]:
        run = [num for num,(c,_) in addresses.items() if c == col+1]
        cuts.append(max(run) if right else min(run)-1)
    cuts.append(0 if right else total)
    spans = []
    for a,b,first,last in zip(edges,edges[1:],cuts,cuts[1:]):
        lo,hi = sorted((first,last))
        spans.append((a+1,b,lo+1,hi))
        mid = 60+(a+b)*step/2
        line(64+a*step,170,56+b*step,170,orange)
        text(mid,191,f'{hi-lo} px',16,orange)
        text(mid,208,f'{lo+1}–{hi}',12,ink)
    assert sum(end-start+1 for _,_,start,end in spans)==total
    out.append('</g></svg>')
    injection(p,total,visible,spans)
    (destination/f'{113+p}-panel-{p}-installed.svg').write_text('\n'.join(out)+'\n')

def injection(p,total,visible,spans):
    source = destination/f'{[110,109,111,112,113][p-1]}-panel-{p}-injection.svg'
    svg = source.read_text()
    summary = f'{total} physical pixels   ·   {visible} visible   ·   {total-visible} concealed'
    svg = re.sub(r'>(?:Estimated pixels per section|Projected   •|421 physical pixels)[^<]*<',
                 '>'+summary+'<',svg)
    counts = [end-start+1 for _,_,start,end in spans]
    if p == 1:
        assert counts == [235,186]
    else:
        labels = iter(counts)
        svg,number = re.subn(r'≈[0-9]+ px',lambda _: f'{next(labels)} px',svg)
        assert number == len(counts)
    svg = re.sub(r'>(?:Counts use the projected|Each section includes|Each concealed tap|The concealed tap)[^<]*<',
                 '>Hidden pixels at each tap count toward the section on its left.<',svg)
    svg = svg.replace('height="514" rx="14"', 'height="604" rx="14"')
    (destination/f'{118+p}-panel-{p}-power.svg').write_text(svg)
    print(p,spans)

for panel in json.loads((root/'rockface-pixel-measurements.json').read_text())['panels']:
    draw(panel)
