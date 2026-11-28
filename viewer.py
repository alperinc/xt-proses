import base64
import html
import json
import os
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from xt_goruntule import TEMPLATE
from dxf_view import render_dxf

ASSETS = Path(__file__).resolve().parent

EXTENSIONS = ".x_t .xmt_txt .stl .dxf .step .stp .iges .igs .brep .brp".split()

# X_T faces are extracted by an external tool that prints the faces JSON read by xt_kati.py.
GEOM_TOOL = os.environ.get("XT_GEOM_TOOL", str(ROOT / "tools" / "dump_geom.exe"))


def triangulation(mesh, transform=None, reverse=False):
    if mesh is None or not mesh.NbTriangles():
        raise ValueError("Üçgen ağı boş.")
    points = []
    for i in range(1, mesh.NbNodes() + 1):
        p = mesh.Node(i)
        if transform is not None:
            p.Transform(transform)
        points.append(p.Coord())
    indices = np.array([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles()+1)]) - 1
    return np.asarray(points)[indices[:, ::-1] if reverse else indices]


def read_shape(path):
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Reader
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS, TopoDS_Shape

    ext = path.suffix.lower()
    if ext in (".brep", ".brp"):
        shape = TopoDS_Shape()
        if not BRepTools.Read_s(shape, str(path), BRep_Builder()):
            raise ValueError("BREP okunamadı.")
    else:
        reader = STEPControl_Reader() if ext in (".stp", ".step") else IGESControl_Reader()
        if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.TransferRoots():
            raise ValueError("CAD dosyasında aktarılabilir geometri bulunamadı.")
        shape = reader.OneShape()
    BRepMesh_IncrementalMesh(shape, 0.1, False, 0.35, True)
    faces = TopExp_Explorer(shape, TopAbs_FACE)
    chunks = []
    missing = 0
    while faces.More():
        face = TopoDS.Face_s(faces.Current())
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, loc)
        if mesh is not None and mesh.NbTriangles():
            chunks.append(triangulation(mesh, loc.Transformation(), face.Orientation() == TopAbs_REVERSED))
        else:
            missing += 1
        faces.Next()
    if not chunks:
        raise ValueError("Görüntülenecek yüzey bulunamadı.")
    return np.concatenate(chunks), f"Yüzey önizlemesi · Atlanan yüzey {missing}"


def render_mesh(path, triangles, normals, groups, note, unit):
    if triangles.size == 0 or not np.isfinite(triangles).all():
        raise ValueError("Geçerli üçgen bulunamadı.")
    if normals is None:
        n = np.cross(triangles[:,1]-triangles[:,0], triangles[:,2]-triangles[:,0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
        normals = np.repeat(n[:,None,:], 3, axis=1)
    points = triangles.reshape(-1,3)
    low, high = points.min(axis=0), points.max(axis=0)
    span = high - low
    center = (low + high) / 2
    scale = np.where(span > 0, span / 65534, 1)
    def encode(array):
        return base64.b64encode(array.tobytes()).decode("ascii")
    bounds = np.flatnonzero(np.diff(groups)) + 1 if groups is not None else []
    ends = [0, *map(int, bounds), len(triangles)]
    ranges = [[3*a, 3*(b-a)] for a,b in zip(ends, ends[1:])]
    data = dict(p=encode(np.rint((points-center)/scale).astype("<i2")),
                n=encode(np.rint(np.clip(normals,-1,1)*127).astype("i1")),
                aralik=ranges, olcu=[f"{n//3:,} üçgen" for _,n in ranges],
                olcek=scale.tolist(), kaydir=center.tolist(), yaricap=max(float(np.linalg.norm(span))/2,1e-20))
    size = " × ".join(f"{x:.3g}" for x in span)
    rows = f"<tr><td>Boyut</td><td>{size} {unit}</td></tr><tr><td>Üçgen</td><td>{len(triangles):,}</td></tr>"
    return (TEMPLATE.replace("</style>", (ASSETS / "mesh-style.css").read_text(encoding="utf-8")+"</style>")
            .replace("const dpr = Math.min", "const viewWidth = innerWidth >= 760 ? innerWidth - 280 : innerWidth; const dpr = Math.min")
            .replace("innerWidth*dpr","viewWidth*dpr").replace("innerWidth+'px'","viewWidth+'px'")
            .replace(">izo<", ">İzometrik<").replace(">on<", ">Ön<").replace(">ust<", ">Üst<").replace(">yan<", ">Yan<")
            .replace("govde ' + i", "Grup ' + (i+1)").replace("kesit (eksenden dikey kes)", "Kesit")
            .replace("surukle: dondur", "Sürükle: döndür").replace("yakinlas", "yakınlaş").replace("cift tik: sifirla","çift tık: sıfırla")
            .replace("__VERI__", json.dumps(data)).replace("__SATIRLAR__",rows)
            .replace("__ALT__",html.escape(note)).replace("__BASLIK__",html.escape(path.name)))


def convert(path, folder):
    ext = path.suffix.lower()
    normals = groups = None
    unit = "mm"
    if ext == ".dxf":
        return render_dxf(path)
    if ext in (".x_t", ".xmt_txt"):
        from xt_kati import build
        geom, out = folder / "faces.json", folder / "mesh.json"
        if not Path(GEOM_TOOL).is_file():
            raise ValueError("X_T yuzey araci bulunamadi. XT_GEOM_TOOL ortam degiskenini ayarla.")
        with geom.open("wb") as stream:
            result = subprocess.run([GEOM_TOOL, path],
                                    stdout=stream, stderr=subprocess.PIPE, timeout=180)
        if result.returncode:
            raise ValueError("X_T okuyucusu bu dosyayı çözümleyemedi.")
        build(str(geom), str(out))
        mesh = json.loads(out.read_bytes())
        triangles = np.asarray(mesh["p"]).reshape(-1,3,3)
        normals = np.asarray(mesh["n"]).reshape(-1,3,3)
        groups = mesh["g"]
        note = "Parasolid X_T · Yaklaşık yüzey önizlemesi"
    elif ext == ".stl":
        from OCP.RWStl import RWStl
        triangles = triangulation(RWStl.ReadFile_s(str(path)))
        note, unit = "STL · Üçgen ağı", "dosya birimi"
    elif ext in EXTENSIONS:
        triangles, note = read_shape(path)
    else:
        raise ValueError("Desteklenmeyen uzantı: " + ext)
    return render_mesh(path, triangles, normals, groups, note, unit)


def with_drop(markup):
    script = """<script>
    window.addEventListener('dragover',e=>{
      e.preventDefault();parent.postMessage({kind:'drag',on:true},'*');
    });
    window.addEventListener('dragleave',e=>{
      if(!e.relatedTarget)parent.postMessage({kind:'drag',on:false},'*');
    });
    window.addEventListener('drop',e=>{
      e.preventDefault();parent.postMessage({kind:'drag',on:false},'*');
      const file=e.dataTransfer.files[0];
      if(file)parent.postMessage({kind:'file',file},'*');
    });
    </script>"""
    return markup.replace("</html>",script+"</html>")


def main():
    import secrets
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import unquote

    token = os.environ.get("XT_VIEW_ROUTE") or secrets.token_urlsafe(24)
    route = "/" + token + "/"
    accept = ",".join(EXTENSIONS)
    def page():
        return (ASSETS / "interface.html").read_text(encoding="utf-8").replace("__ACCEPT__", accept)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, mime="text/plain"):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == route:
                self.reply(200,page(),"text/html")
            else:
                self.reply(404,"Bulunamadı.")

        def do_POST(self):
            if self.path != route+"open":
                return self.reply(404,"Bulunamadı.")
            try:
                name = Path(unquote(self.headers.get("X-File-Name",""))).name
                length = int(self.headers.get("Content-Length","0"))
                if not name or Path(name).suffix.lower() not in EXTENSIONS or length<=0:
                    raise ValueError("Geçerli bir CAD dosyası seç.")
                with tempfile.TemporaryDirectory() as temp:
                    folder = Path(temp)
                    source = folder / "input"
                    source.mkdir()
                    path = source / name
                    with path.open("wb") as dest:
                        while length:
                            chunk = self.rfile.read(min(length,1024*1024))
                            if not chunk:
                                raise ValueError("Dosya aktarımı yarıda kesildi.")
                            dest.write(chunk)
                            length -= len(chunk)
                    result = convert(path,folder)
            except Exception as exc:
                return self.reply(422,str(exc))
            self.reply(200,with_drop(result),"text/html")

    with ThreadingHTTPServer(("127.0.0.1",int(os.environ.get("XT_VIEW_PORT",0))),Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}{route}"
        print("XT View:",url,flush=True)
        print("Kapatmak icin bu pencereyi kapatin veya Ctrl+C kullanin.",flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
