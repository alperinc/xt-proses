"""ASCII DXF model-space XY preview."""
from collections import Counter
import html
from itertools import pairwise
import math


def entities(path):
    with path.open("rb") as f:
        if f.read(22).startswith(b"AutoCAD Binary DXF"):
            raise ValueError("İkili DXF için dosyayı ASCII DXF olarak kaydet.")
        f.seek(0)
        kind, fields = "", []
        active = False
        for raw in f:
            code = int(raw.strip())
            line = f.readline()
            if not line:
                raise ValueError("DXF kaydı eksik.")
            value = line.strip().decode("latin-1")
            if code == 0:
                if active and kind not in ("SECTION", "ENDSEC"):
                    yield kind, fields
                if value in ("SECTION","ENDSEC","EOF"):
                    active = False
                kind, fields = value, []
            elif kind == "SECTION" and code == 2:
                active = value == "ENTITIES"
            elif active:
                fields.append((code,value))


def curved_segment(a,b,bulge):
    dx,dy = b[0]-a[0], b[1]-a[1]
    if abs(bulge)<1e-12 or not (dx or dy):
        return [b]
    k = (1-bulge**2)/(4*bulge)
    cx,cy = (a[0]+b[0])/2-dy*k,(a[1]+b[1])/2+dx*k
    radius = math.hypot(dx,dy)*(1+bulge**2)/(4*abs(bulge))
    start = math.atan2(a[1]-cy,a[0]-cx)
    sweep = 4*math.atan(bulge)
    steps = max(2,math.ceil(abs(sweep)/0.06))
    return [(cx+radius*math.cos(start+sweep*i/steps),cy+radius*math.sin(start+sweep*i/steps)) for i in range(1,steps)]+[b]


def polyline(vertices, closed):
    if not vertices:
        return []
    seq = vertices + vertices[:1] if closed else vertices
    pts = [seq[0][:2]]
    for a,b in pairwise(seq):
        pts.extend(curved_segment(a[:2],b[:2],a[2]))
    return pts


def render_dxf(path):
    paths, skipped = [], Counter()
    pending = None
    closed = False
    for kind,fields in entities(path):
        f = dict(fields)
        def number(code, default=0):
            return float(f.get(code,default))
        def point(i):
            return number(i),number(i+10)
        if kind == "SEQEND":
            if pending is not None:
                paths.append(polyline(pending,closed))
            pending = None
            continue
        if int(number(67)) == 1:
            continue
        if kind == "VERTEX":
            if pending is not None:
                pending.append((*point(10),number(42)))
            continue
        if (number(210),number(220),number(230,1)) != (0,0,1):
            skipped[kind] += 1
            continue
        if kind == "POLYLINE":
            flags = int(number(70))
            if flags & (16|64):
                skipped[kind] += 1
                continue
            pending, closed = [], bool(flags & 1)
        elif kind == "LINE":
            paths.append([point(10),point(11)])
        elif kind in ("ARC","CIRCLE"):
            x,y = point(10)
            start = math.radians(number(50))
            sweep = math.tau if kind=="CIRCLE" else math.radians((number(51)-number(50))%360)
            steps = max(2,math.ceil(sweep/0.05))
            r = number(40)
            paths.append([(x+r*math.cos(start+sweep*i/steps),y+r*math.sin(start+sweep*i/steps)) for i in range(steps+1)])
        elif kind == "LWPOLYLINE":
            verts = []
            for code,value in fields:
                if code == 10:
                    verts.append([float(value),0,0])
                elif verts and code in (20,42):
                    verts[-1][1 if code==20 else 2] = float(value)
            paths.append(polyline(verts,int(number(70)) & 1))
        elif kind == "3DFACE":
            pts = [point(i) for i in (10,11,12)]
            if 13 in f:
                pts.append(point(13))
            paths.append(pts+pts[:1])
        else:
            skipped[kind] += 1
    paths = [p for p in paths if len(p)>1]
    omitted = ", ".join(f"{html.escape(k)} × {n}" for k,n in skipped.items())
    if not paths:
        raise ValueError("Çizilebilir DXF öğesi bulunamadı. " + omitted)
    coords = [p for line in paths for p in line]
    if not all(math.isfinite(v) for p in coords for v in p):
        raise ValueError("DXF koordinatı geçersiz.")
    xs,ys = zip(*coords)
    xmin,xmax,ymin,ymax = min(xs),max(xs),min(ys),max(ys)
    pad = max(xmax-xmin,ymax-ymin,1e-9)*0.06
    box = f"{xmin-pad} {-ymax-pad} {xmax-xmin+2*pad} {ymax-ymin+2*pad}"
    strokes = "".join('<polyline vector-effect="non-scaling-stroke" points="' +
                      " ".join(f"{x},{-y}" for x,y in line)+'"/>' for line in paths)
    status = f" · Atlanan öğeler: {omitted}" if omitted else ""
    title = html.escape(path.name)
    return f"""<!doctype html><html lang="tr"><meta charset="utf-8"><title>{title}</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#15171b;color:#dae3ec;font:14px 'Segoe UI',sans-serif}}header{{position:fixed;top:12px;left:12px;background:#232932;padding:10px 14px;border-radius:6px}}svg{{width:100vw;height:100vh;display:block;touch-action:none;cursor:grab}}</style>
<header><b>{title}</b> · DXF / XY · {len(paths)} çizim öğesi{status}<br>Tekerlekle yakınlaş · Sürükleyerek kaydır · Çift tıkla sığdır</header>
<svg id="drawing" viewBox="{box}"><g fill="none" stroke="#a4d9e9" stroke-width="1.4">{strokes}</g></svg>
<script>
const svg=document.querySelector('svg'),v=svg.viewBox.baseVal,initial=svg.getAttribute('viewBox');
function pos(e){{return new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse())}}
svg.onwheel=e=>{{e.preventDefault();const p=pos(e),k=e.deltaY<0?0.84:1/0.84;v.x=p.x+(v.x-p.x)*k;v.y=p.y+(v.y-p.y)*k;v.width*=k;v.height*=k}};
let anchor; svg.onpointerdown=e=>{{anchor=pos(e);svg.setPointerCapture(e.pointerId)}};
svg.onpointermove=e=>{{if(anchor){{const p=pos(e);v.x+=anchor.x-p.x;v.y+=anchor.y-p.y}}}};
svg.onlostpointercapture=()=>anchor=null;svg.ondblclick=()=>svg.setAttribute('viewBox',initial);
</script></html>"""
