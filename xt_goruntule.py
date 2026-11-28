"""mesh.json'u tek dosyalik, golgeli WebGL goruntuleyiciye cevirir.

Konumlar sinirlayici kutu uzerinden 16 bit, normaller 8 bit olarak nicelenip
base64 ile gomulur; boylece HTML tek basina calisir, sunucu gerekmez.
"""

from __future__ import annotations

import base64
import json
import struct
import sys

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
  #panel { position:fixed; top:14px; left:14px; background:#1e2127ee;
           border:1px solid #32363e; border-radius:8px; padding:13px 15px; min-width:262px; }
  h1 { margin:0 0 2px; font-size:13px; font-weight:600; color:#f0f2f5; }
  .alt { color:#7f858f; font-size:11px; margin-bottom:10px; }
  table { border-collapse:collapse; width:100%; margin-bottom:8px; }
  td { padding:1px 0; }
  td:last-child { text-align:right; color:#8fd1b4; }
  label { display:flex; align-items:center; gap:7px; margin-top:5px;
          color:#aeb3bc; cursor:pointer; user-select:none; }
  .nokta { width:9px; height:9px; border-radius:2px; flex:0 0 auto; }
  .say { margin-left:auto; color:#8fd1b4; font-size:11px; }
  .gor { margin-top:10px; display:flex; gap:5px; }
  button { flex:1; background:#282c34; color:#c3c8d0; border:1px solid #3a3f48;
           border-radius:5px; padding:4px 0; font:inherit; font-size:11px; cursor:pointer; }
  button:hover { background:#31363f; }
  hr { border:0; border-top:1px solid #2c3037; margin:10px 0 4px; }
  #ipuc { position:fixed; bottom:14px; left:14px; color:#6b7078; font-size:11px; }
</style></head><body>
<canvas id="tuval"></canvas>
<div id="panel">
  <h1>__BASLIK__</h1>
  <div class="alt">__ALT__</div>
  <table>__SATIRLAR__</table>
  <div id="govdeler"></div>
  <hr>
  <label><input type="checkbox" id="g_kesit"> kesit (eksenden dikey kes)</label>
  <div class="gor">
    <button data-g="izo">izo</button><button data-g="on">on</button>
    <button data-g="ust">ust</button><button data-g="yan">yan</button>
  </div>
</div>
<div id="ipuc">surukle: dondur &nbsp;|&nbsp; tekerlek: yakinlas &nbsp;|&nbsp; cift tik: sifirla</div>
<script>
const V = __VERI__;
const RENK = [[0.42,0.66,0.92],[0.45,0.80,0.62],[0.92,0.66,0.40],[0.87,0.50,0.58],[0.70,0.60,0.92]];
const GORUS = { izo:[0.62,-0.46], on:[0,0], ust:[0,-1.5707], yan:[1.5707,0] };
let yaw = 0.62, pitch = -0.46, zoom = 0.88;
const acik = V.aralik.map(() => true);

function coz(b64){ const s = atob(b64); const a = new Uint8Array(s.length);
  for (let i=0;i<s.length;i++) a[i] = s.charCodeAt(i); return a; }
const ham = coz(V.p), hamN = coz(V.n);
const konum = new Int16Array(ham.buffer, ham.byteOffset, ham.byteLength/2);
const normal = new Int8Array(hamN.buffer, hamN.byteOffset, hamN.byteLength);

const tuval = document.getElementById('tuval');
const gl = tuval.getContext('webgl', {antialias:true, depth:true, preserveDrawingBuffer:true});
if (!gl) document.body.innerHTML = '<p style="padding:20px">WebGL yok.</p>';

const VS = `
attribute vec3 aKonum; attribute vec3 aNormal;
uniform mat4 uMVP; uniform mat3 uNormalM; uniform vec3 uOlcek; uniform vec3 uKaydir;
varying vec3 vN; varying vec3 vP;
void main(){
  // Konumlar zaten merkeze gore nicelendi; model boylece orijinde durur.
  vec3 p = aKonum * uOlcek;
  vN = normalize(uNormalM * aNormal);
  vec4 c = uMVP * vec4(p, 1.0);
  vP = p; gl_Position = c;
}`;
const FS = `
precision mediump float;
varying vec3 vN; varying vec3 vP;
uniform vec3 uRenk; uniform float uKesit; uniform float uKesitZ;
void main(){
  if (uKesit > 0.5 && vP.x > uKesitZ) discard;
  vec3 n = normalize(vN);
  vec3 isik = normalize(vec3(0.45, 0.6, 0.75));
  float d = abs(dot(n, isik));
  float kenar = pow(1.0 - abs(n.z), 2.0) * 0.18;
  vec3 c = uRenk * (0.30 + 0.72 * d) + kenar;
  gl_FragColor = vec4(c, 1.0);
}`;
function derle(tip, src){ const s = gl.createShader(tip); gl.shaderSource(s, src);
  gl.compileShader(s); return s; }
const prog = gl.createProgram();
gl.attachShader(prog, derle(gl.VERTEX_SHADER, VS));
gl.attachShader(prog, derle(gl.FRAGMENT_SHADER, FS));
gl.linkProgram(prog); gl.useProgram(prog);

const bufK = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, bufK); gl.bufferData(gl.ARRAY_BUFFER, konum, gl.STATIC_DRAW);
const locK = gl.getAttribLocation(prog, 'aKonum');
gl.enableVertexAttribArray(locK); gl.vertexAttribPointer(locK, 3, gl.SHORT, false, 0, 0);

const bufN = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, bufN); gl.bufferData(gl.ARRAY_BUFFER, normal, gl.STATIC_DRAW);
const locN = gl.getAttribLocation(prog, 'aNormal');
gl.enableVertexAttribArray(locN); gl.vertexAttribPointer(locN, 3, gl.BYTE, true, 0, 0);

const uMVP = gl.getUniformLocation(prog, 'uMVP');
const uNormalM = gl.getUniformLocation(prog, 'uNormalM');
const uOlcek = gl.getUniformLocation(prog, 'uOlcek');
const uKaydir = gl.getUniformLocation(prog, 'uKaydir');
const uRenk = gl.getUniformLocation(prog, 'uRenk');
const uKesit = gl.getUniformLocation(prog, 'uKesit');
const uKesitZ = gl.getUniformLocation(prog, 'uKesitZ');
gl.uniform3fv(uOlcek, V.olcek); gl.uniform3fv(uKaydir, V.kaydir);  // kaydir: kesit icin
gl.enable(gl.DEPTH_TEST);

const kutu = document.getElementById('govdeler');
V.aralik.forEach((r, i) => {
  const c = RENK[i % RENK.length].map(v => Math.round(v*255));
  const el = document.createElement('label');
  el.innerHTML = '<input type="checkbox" checked data-b="' + i + '">'
    + '<span class="nokta" style="background:rgb(' + c.join(',') + ')"></span>'
    + 'govde ' + i + '<span class="say">' + V.olcu[i] + '</span>';
  kutu.appendChild(el);
});
kutu.addEventListener('change', e => {
  if (e.target.dataset.b !== undefined) { acik[+e.target.dataset.b] = e.target.checked; ciz(); }
});
document.getElementById('g_kesit').addEventListener('change', ciz);

function carp(a, b){ const o = new Float32Array(16);
  for (let i=0;i<4;i++) for (let j=0;j<4;j++){ let s=0;
    for (let k=0;k<4;k++) s += a[k*4+j]*b[i*4+k]; o[i*4+j]=s; } return o; }

function ciz(){
  const w = tuval.width, h = tuval.height;
  gl.viewport(0,0,w,h);
  gl.clearColor(0.082,0.090,0.106,1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

  const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
  // Once yaw (z ekseni), sonra egim. Ekranda +z yukari bakar.
  //   ekran_x = cy*x - sy*y
  //   ekran_y = (sy*x + cy*y)*sp + z*cp
  //   derinlik = (sy*x + cy*y)*cp - z*sp
  const R = [ cy, sy*sp, sy*cp, 0,
             -sy, cy*sp, cy*cp, 0,
               0,    cp,   -sp, 0,
               0,     0,     0, 1];
  const s = zoom / V.yaricap;
  const en = w >= h ? h/w : 1, boy = w >= h ? 1 : w/h;
  const P = [s*en,0,0,0,  0,s*boy,0,0,  0,0,-s*0.5,0,  0,0,0,1];
  gl.uniformMatrix4fv(uMVP, false, carp(P, R));
  gl.uniformMatrix3fv(uNormalM, false,
    [R[0],R[1],R[2], R[4],R[5],R[6], R[8],R[9],R[10]]);
  const kesit = document.getElementById('g_kesit').checked;
  gl.uniform1f(uKesit, kesit ? 1 : 0);
  gl.uniform1f(uKesitZ, 0.0);

  V.aralik.forEach((r, i) => {
    if (!acik[i]) return;
    gl.uniform3fv(uRenk, RENK[i % RENK.length]);
    gl.drawArrays(gl.TRIANGLES, r[0], r[1]);
  });
}

function olcuAl(){ const dpr = Math.min(devicePixelRatio||1, 2);
  tuval.width = innerWidth*dpr; tuval.height = innerHeight*dpr;
  tuval.style.width = innerWidth+'px'; tuval.style.height = innerHeight+'px'; ciz(); }

let suruk=false, sx=0, sy2=0;
tuval.addEventListener('pointerdown', e=>{ suruk=true; sx=e.clientX; sy2=e.clientY;
  tuval.setPointerCapture(e.pointerId); });
tuval.addEventListener('pointerup', ()=>{ suruk=false; });
tuval.addEventListener('pointermove', e=>{ if(!suruk) return;
  yaw += (e.clientX-sx)*0.009; pitch += (e.clientY-sy2)*0.009;
  pitch = Math.max(-1.5707, Math.min(1.5707, pitch));
  sx=e.clientX; sy2=e.clientY; ciz(); });
tuval.addEventListener('wheel', e=>{ e.preventDefault();
  zoom *= e.deltaY<0 ? 1.12 : 0.893; zoom=Math.max(0.3,Math.min(30,zoom)); ciz(); },
  {passive:false});
tuval.addEventListener('dblclick', ()=>{ yaw=GORUS.izo[0]; pitch=GORUS.izo[1]; zoom=0.88; ciz(); });
for (const b of document.querySelectorAll('button'))
  b.addEventListener('click', ()=>{ const g=GORUS[b.dataset.g];
    yaw=g[0]; pitch=g[1]; zoom=0.88; ciz(); });
addEventListener('resize', olcuAl);
olcuAl();
</script></body></html>
"""


def build(mesh_path: str, out_path: str, title: str) -> None:
    mesh = json.load(open(mesh_path, encoding="utf-8"))
    positions = mesh["p"]
    normals = mesh["n"]
    groups = mesh["g"]

    low = [min(positions[k::3]) for k in range(3)]
    high = [max(positions[k::3]) for k in range(3)]
    center = [(low[k] + high[k]) / 2.0 for k in range(3)]
    radius = max(high[k] - low[k] for k in range(3)) / 2.0
    scale = [(high[k] - low[k]) / 65534.0 or 1.0 for k in range(3)]

    # Konumlari kutuya gore 16 bit'e, normalleri 8 bit'e nicele.
    quant = bytearray()
    for i, value in enumerate(positions):
        k = i % 3
        q = int(round((value - center[k]) / scale[k]))
        quant += struct.pack("<h", max(-32768, min(32767, q)))
    norm_bytes = bytes(
        max(-127, min(127, int(round(v * 127.0)))) & 0xFF for v in normals
    )

    # Ucgenler gövde sirasinda uretildigi icin her gövde bitisik bir aralik.
    ranges = []
    start = 0
    for body in sorted(set(groups)):
        count = sum(1 for g in groups if g == body)
        ranges.append([start * 3, count * 3])
        start += count

    sizes = []
    for body_index, (first, count) in enumerate(ranges):
        xs = positions[first * 3: (first + count) * 3: 3]
        ys = positions[first * 3 + 1: (first + count) * 3: 3]
        zs = positions[first * 3 + 2: (first + count) * 3: 3]
        width = max(max(xs) - min(xs), max(ys) - min(ys))
        sizes.append(f"O{width:.1f} x {max(zs) - min(zs):.1f}")

    rows = [
        ("gabari", f"{high[0]-low[0]:.2f} x {high[1]-low[1]:.2f} x {high[2]-low[2]:.2f} mm"),
        ("govde", str(len(ranges))),
        ("ucgen", f"{len(groups):,}".replace(",", ".")),
    ]

    payload = {
        "p": base64.b64encode(bytes(quant)).decode("ascii"),
        "n": base64.b64encode(norm_bytes).decode("ascii"),
        "aralik": ranges,
        "olcu": sizes,
        "olcek": [round(v, 9) for v in scale],
        "kaydir": [round(v, 5) for v in center],
        "yaricap": round(radius * 1.35, 4),
    }
    html = (
        TEMPLATE
        .replace("__BASLIK__", title)
        .replace("__ALT__", "Parasolid X_T &#183; ucgenlenmis B-Rep")
        .replace("__SATIRLAR__", "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows))
        .replace("__VERI__", json.dumps(payload, separators=(",", ":")))
    )
    open(out_path, "w", encoding="utf-8").write(html)
    print(f"yazildi: {out_path}  ({len(html)/1024/1024:.2f} MB, {len(groups):,} ucgen)")


if __name__ == "__main__":
    build(
        sys.argv[1] if len(sys.argv) > 1 else "mesh.json",
        sys.argv[2] if len(sys.argv) > 2 else "kati.html",
        sys.argv[3] if len(sys.argv) > 3 else "X_T kati gorunum",
    )
