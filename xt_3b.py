"""X_T geometrisini tek dosyalik, etkilesimli 3B tel kafes goruntuleyiciye yazar."""

from __future__ import annotations

import json
import sys

from xt_kenar import edges
from xt_oku import SURFACES, parse, tokenize

TEMPLATE = """<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8">
<title>__BASLIK__</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; background:#15171b; color:#d7dae0;
         font:13px/1.55 ui-monospace,Consolas,monospace; overflow:hidden; }
  #tuval { display:block; cursor:grab; }
  #tuval:active { cursor:grabbing; }
  #panel { position:fixed; top:14px; left:14px; background:#1e2127ee; border:1px solid #32363e;
           border-radius:8px; padding:13px 15px; min-width:232px; }
  h1 { margin:0 0 2px; font-size:13px; font-weight:600; color:#f0f2f5; }
  .alt { color:#7f858f; font-size:11px; margin-bottom:9px; }
  table { border-collapse:collapse; width:100%; }
  td { padding:1px 0; }
  td:last-child { text-align:right; color:#8fd1b4; }
  label { display:block; margin-top:6px; color:#aeb3bc; cursor:pointer; user-select:none; }
  .gor { margin-top:9px; display:flex; gap:5px; }
  button { flex:1; background:#282c34; color:#c3c8d0; border:1px solid #3a3f48;
           border-radius:5px; padding:4px 0; font:inherit; font-size:11px; cursor:pointer; }
  button:hover { background:#31363f; }
  #ipuc { position:fixed; bottom:14px; left:14px; color:#6b7078; font-size:11px; }
</style></head><body>
<canvas id="tuval"></canvas>
<div id="panel">
  <h1>__BASLIK__</h1>
  <div class="alt">__ALT__</div>
  <table>__SATIRLAR__</table>
  <label><input type="checkbox" id="g_kenar" checked> kenarlar</label>
  <label><input type="checkbox" id="g_nokta"> kose noktalari</label>
  <label><input type="checkbox" id="g_kutu" checked> sinirlayici kutu</label>
  <div class="gor">
    <button data-g="izo">izo</button><button data-g="on">on</button>
    <button data-g="ust">ust</button><button data-g="yan">yan</button>
  </div>
</div>
<div id="ipuc">surukle: dondur &nbsp;|&nbsp; tekerlek: yakinlas &nbsp;|&nbsp; cift tik: sifirla</div>
<script>
const V = __VERI__;
const tuval = document.getElementById('tuval'), ctx = tuval.getContext('2d');
const GORUS = { izo:[0.62,-0.46], on:[0,0], ust:[0,-1.5707], yan:[1.5707,0] };
let yaw = 0.62, pitch = -0.46, zoom = 1, dpr = 1;

const merkez = V.merkez, yaricap = V.yaricap, KUTU = V.kutu;
const kutuKose = [];
for (const x of [KUTU[0],KUTU[3]]) for (const y of [KUTU[1],KUTU[4]])
  for (const z of [KUTU[2],KUTU[5]]) kutuKose.push([x,y,z]);
const kutuKenar = [[0,1],[0,2],[0,4],[1,3],[1,5],[2,3],[2,6],[3,7],[4,5],[4,6],[5,7],[6,7]];

function olcuAl(){ dpr = Math.min(window.devicePixelRatio||1, 2);
  tuval.width = innerWidth*dpr; tuval.height = innerHeight*dpr;
  tuval.style.width = innerWidth+'px'; tuval.style.height = innerHeight+'px'; }

function izdusum(x, y, z, s, cx, cy){
  x -= merkez[0]; y -= merkez[1]; z -= merkez[2];
  const cyw=Math.cos(yaw), syw=Math.sin(yaw);
  const a = x*cyw - y*syw, b = x*syw + y*cyw;
  const cp=Math.cos(pitch), sp=Math.sin(pitch);
  return [cx + a*s, cy - (b*sp + z*cp)*s, b*cp - z*sp];
}

function ciz(){
  const w=tuval.width, h=tuval.height;
  ctx.fillStyle='#15171b'; ctx.fillRect(0,0,w,h);
  const s = Math.min(w,h)/(2.6*yaricap)*zoom, cx=w/2, cy=h/2;

  if (document.getElementById('g_kutu').checked){
    const pk = kutuKose.map(p=>izdusum(p[0],p[1],p[2],s,cx,cy));
    ctx.strokeStyle='#31353d'; ctx.lineWidth=dpr; ctx.beginPath();
    for (const pair of kutuKenar){
      ctx.moveTo(pk[pair[0]][0],pk[pair[0]][1]); ctx.lineTo(pk[pair[1]][0],pk[pair[1]][1]); }
    ctx.stroke();
  }

  if (document.getElementById('g_kenar').checked){
    const hazir = [];
    for (const poly of V.kenarlar){
      const pr = []; let d = 0;
      for (let i=0;i<poly.length;i+=3){
        const q = izdusum(poly[i],poly[i+1],poly[i+2],s,cx,cy); pr.push(q); d += q[2];
      }
      hazir.push({pr:pr, d:d/pr.length});
    }
    hazir.sort(function(a,b){ return a.d-b.d; });
    ctx.lineWidth = 1.15*dpr; ctx.lineCap='round';
    for (const k of hazir){
      const t = Math.max(0, Math.min(1, 0.5 + k.d/(2.0*yaricap)));
      ctx.strokeStyle = 'rgba(' + Math.round(70+130*t) + ',' + Math.round(158+80*t) + ','
                      + Math.round(128+66*t) + ',' + (0.3+0.62*t).toFixed(2) + ')';
      ctx.beginPath(); ctx.moveTo(k.pr[0][0], k.pr[0][1]);
      for (let i=1;i<k.pr.length;i++) ctx.lineTo(k.pr[i][0], k.pr[i][1]);
      ctx.stroke();
    }
  }

  if (document.getElementById('g_nokta').checked){
    ctx.fillStyle='rgba(224,108,90,0.8)'; const r=1.5*dpr;
    for (let i=0;i<V.noktalar.length;i+=3){
      const q=izdusum(V.noktalar[i],V.noktalar[i+1],V.noktalar[i+2],s,cx,cy);
      ctx.beginPath(); ctx.arc(q[0],q[1],r,0,6.2832); ctx.fill(); }
  }
}

let suruk=false, sx=0, sy=0;
tuval.addEventListener('pointerdown', function(e){ suruk=true; sx=e.clientX; sy=e.clientY;
  tuval.setPointerCapture(e.pointerId); });
tuval.addEventListener('pointerup', function(){ suruk=false; });
tuval.addEventListener('pointermove', function(e){ if(!suruk) return;
  yaw += (e.clientX-sx)*0.009; pitch += (e.clientY-sy)*0.009;
  pitch = Math.max(-Math.PI/2, Math.min(Math.PI/2, pitch));
  sx=e.clientX; sy=e.clientY; ciz(); });
tuval.addEventListener('wheel', function(e){ e.preventDefault();
  zoom *= e.deltaY<0 ? 1.12 : 0.893; zoom=Math.max(0.25,Math.min(22,zoom)); ciz(); },
  {passive:false});
tuval.addEventListener('dblclick', function(){ yaw=GORUS.izo[0]; pitch=GORUS.izo[1];
  zoom=1; ciz(); });
for (const id of ['g_kenar','g_nokta','g_kutu'])
  document.getElementById(id).addEventListener('change', ciz);
for (const b of document.querySelectorAll('button'))
  b.addEventListener('click', function(){ const g=GORUS[b.dataset.g];
    yaw=g[0]; pitch=g[1]; zoom=1; ciz(); });
addEventListener('resize', function(){ olcuAl(); ciz(); });
olcuAl(); ciz();
</script></body></html>
"""


def build(path: str, out_path: str) -> None:
    points, surfaces = parse(tokenize(path))
    lines, arcs = edges(points, surfaces)

    def flat(polyline):
        return [round(v * 1000.0, 3) for p in polyline for v in p]

    polylines = [flat(p) for p in lines] + [flat(p) for p in arcs]
    pts = [round(v * 1000.0, 3) for p in points for v in p]

    axes = list(zip(*points))
    low = [min(a) * 1000.0 for a in axes]
    high = [max(a) * 1000.0 for a in axes]
    center = [(low[k] + high[k]) / 2.0 for k in range(3)]

    rows = [
        ("gabari", f"{high[0]-low[0]:.2f} x {high[1]-low[1]:.2f} x {high[2]-low[2]:.2f} mm"),
        ("kenar", str(len(polylines))),
        ("kose noktasi", str(len(points))),
    ]
    for code, (name, _, _) in SURFACES.items():
        if code >= 50 and surfaces[code]:
            rows.append((name.lower(), str(len(surfaces[code]))))

    data = {
        "kenarlar": polylines,
        "noktalar": pts,
        "merkez": [round(v, 3) for v in center],
        "yaricap": round(max(high[k] - low[k] for k in range(3)) / 2.0, 3),
        "kutu": [round(v, 3) for v in low + high],
    }
    html = (
        TEMPLATE
        .replace("__BASLIK__", path)
        .replace("__ALT__", "Parasolid X_T &#183; sema katalogsuz dogrudan okuma")
        .replace("__SATIRLAR__", "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows))
        .replace("__VERI__", json.dumps(data, separators=(",", ":")))
    )
    open(out_path, "w", encoding="utf-8").write(html)
    print(f"yazildi: {out_path}  ({len(html)/1024:.0f} KB, {len(polylines)} kenar)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("kullanim: python xt_3b.py parca.x_t [cikti.html]")
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "gorunum3b.html")
