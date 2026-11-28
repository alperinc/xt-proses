"""Yuzeyleri ucgenleyerek golgeli katı icin mesh uretir.

Her yuzey kendi parametre uzayina (u,v) ters cevrilir, kirpma cevrimleri
orada ucgenlenir (kulak kirpma), sonra noktalar yuzey denkleminden 3B'ye
geri tasinir. Egri yuzeylerde duz ucgenin yuzeyden sapmasi olculur ve
sapma toleransi asarsa ucgen bolunur.

Analitik olmayan yuzeyler (B-spline, offset, swept, spun, blend) icin
sinir noktalarina en iyi uyan duzlem kullanilir.
"""

from __future__ import annotations

import json
import math
import sys

import numpy as np

SAPMA = 0.35        # mm; ucgenin yuzeyden izin verilen sapmasi
MAX_BOLME = 2       # uyarlamali bolme derinligi


# ── Yuzey degerlendirme ─────────────────────────────────────────────────────

def _frame(b):
    loc = np.array(b[0:3], dtype=float)
    axis = np.array(b[3:6], dtype=float)
    ref = np.array(b[6:9], dtype=float)
    n = np.linalg.norm(axis)
    axis = axis / n if n > 1e-12 else np.array([0.0, 0.0, 1.0])
    ref = ref - axis * float(ref @ axis)
    n = np.linalg.norm(ref)
    ref = ref / n if n > 1e-12 else _perp(axis)
    return loc, axis, ref, np.cross(axis, ref)


def _perp(axis):
    other = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    v = np.cross(axis, other)
    return v / np.linalg.norm(v)


class Surface:
    """Bir yuzeyin (u,v) <-> 3B donusumu."""

    def __init__(self, kind, basis, extra, boundary):
        self.kind = kind
        if kind == "other" or len(basis) < 9:
            self.kind = "other"
            self._fit_plane(boundary)
            return
        self.loc, self.axis, self.x, self.y = _frame(basis)
        self.extra = extra

    def _fit_plane(self, boundary):
        pts = np.asarray(boundary, dtype=float)
        self.loc = pts.mean(axis=0)
        # Newell yontemi: kapali sinirdan tutarli bir normal.
        rolled = np.roll(pts, -1, axis=0)
        normal = np.array([
            float(((pts[:, 1] - rolled[:, 1]) * (pts[:, 2] + rolled[:, 2])).sum()),
            float(((pts[:, 2] - rolled[:, 2]) * (pts[:, 0] + rolled[:, 0])).sum()),
            float(((pts[:, 0] - rolled[:, 0]) * (pts[:, 1] + rolled[:, 1])).sum()),
        ])
        n = np.linalg.norm(normal)
        self.axis = normal / n if n > 1e-12 else np.array([0.0, 0.0, 1.0])
        self.x = _perp(self.axis)
        self.y = np.cross(self.axis, self.x)

    def to_uv(self, p):
        w = np.asarray(p, dtype=float) - self.loc
        if self.kind in ("plane", "other"):
            return float(w @ self.x), float(w @ self.y)
        if self.kind == "sphere":
            radius = self.extra[0]
            height = max(-1.0, min(1.0, float(w @ self.axis) / radius))
            return math.atan2(float(w @ self.y), float(w @ self.x)), math.asin(height)
        if self.kind == "torus":
            major, minor = self.extra[0], self.extra[1]
            along = float(w @ self.axis)
            radial = w - along * self.axis
            return (
                math.atan2(float(w @ self.y), float(w @ self.x)),
                math.atan2(along / minor, (np.linalg.norm(radial) - major) / minor),
            )
        # cylinder, cone
        return math.atan2(float(w @ self.y), float(w @ self.x)), float(w @ self.axis)

    def to_xyz(self, u, v):
        if self.kind in ("plane", "other"):
            return self.loc + u * self.x + v * self.y
        cos_u, sin_u = math.cos(u), math.sin(u)
        radial = cos_u * self.x + sin_u * self.y
        if self.kind == "cylinder":
            return self.loc + self.extra[0] * radial + v * self.axis
        if self.kind == "cone":
            radius, angle = self.extra[0], self.extra[1]
            return self.loc + v * self.axis + radial * (radius + v * math.tan(angle))
        if self.kind == "sphere":
            radius = self.extra[0]
            return self.loc + radius * (radial * math.cos(v) + self.axis * math.sin(v))
        # torus
        major, minor = self.extra[0], self.extra[1]
        return self.loc + radial * (major + minor * math.cos(v)) + minor * math.sin(v) * self.axis

    def normal(self, u, v):
        """Kismi turevlerin capraz carpimindan yuzey normali."""
        if self.kind in ("plane", "other"):
            return self.axis
        d = 1e-4
        du = (self.to_xyz(u + d, v) - self.to_xyz(u - d, v)) / (2 * d)
        dv = (self.to_xyz(u, v + d) - self.to_xyz(u, v - d)) / (2 * d)
        n = np.cross(du, dv)
        length = np.linalg.norm(n)
        return n / length if length > 1e-12 else self.axis

    @property
    def periodic_u(self):
        return self.kind in ("cylinder", "cone", "sphere", "torus")


# ── Poligon ucgenleme ───────────────────────────────────────────────────────

def _area(poly):
    x = poly[:, 0]
    y = poly[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _cross2(o, a, b):
    """(a-o) x (b-o)."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def ear_clip(poly, eps=1e-12):
    """Basit poligonu ucgenler. Indeks ucluleri dondurur.

    Kose, ucgeninin icinde BASKA hicbir kose kalmiyorsa kirpilir. Test kati
    (sinirdaki nokta engel sayilmaz), cunku egri sinirlar cok yogun ve
    neredeyse dogrusal noktalar uretir.
    """
    n = len(poly)
    if n < 3:
        return []
    order = list(range(n))
    if _area(poly) < 0:
        order.reverse()
    triangles = []
    while len(order) > 3:
        clipped = False
        count = len(order)
        for k in range(count):
            i0, i1, i2 = order[k - 1], order[k], order[(k + 1) % count]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if _cross2(a, b, c) <= eps:
                continue
            blocked = False
            for j in order:
                if j in (i0, i1, i2):
                    continue
                p = poly[j]
                if (
                    _cross2(a, b, p) > eps
                    and _cross2(b, c, p) > eps
                    and _cross2(c, a, p) > eps
                ):
                    blocked = True
                    break
            if blocked:
                continue
            triangles.append((i0, i1, i2))
            order.pop(k)
            clipped = True
            break
        if not clipped:
            # Kulak bulunamadi: cevrim kendini kesiyor ya da koseler neredeyse
            # dogrusal. En disbukey koseyi zorla kirpip ilerle; aksi halde
            # yuzey yarim uclenmis kalir.
            best, best_cross = 0, -math.inf
            for k in range(count):
                a = poly[order[k - 1]]
                b = poly[order[k]]
                c = poly[order[(k + 1) % count]]
                value = _cross2(a, b, c)
                if value > best_cross:
                    best, best_cross = k, value
            i0 = order[best - 1]
            i1 = order[best]
            i2 = order[(best + 1) % count]
            triangles.append((i0, i1, i2))
            order.pop(best)
    if len(order) == 3:
        triangles.append(tuple(order))
    return triangles


def polar_cap(surface, rings, sense):
    """Bir kutbu kapatan yuzeyi yelpaze ile orer.

    Kure ya da koni uzerinde tek bir cevrim u'da tam devir yapiyorsa, yuzey
    o cevrimden kutba (kurede v=+-pi/2, konide yaricapin sifirlandigi v)
    kadar uzanir. Cevrimin uv'deki alani sifir oldugu icin kulak kirpma bu
    yuzeyi goremez.
    """
    if surface.kind not in ("sphere", "cone") or len(rings) != 1:
        return None
    ring = rings[0]
    if abs((ring[:, 0].max() - ring[:, 0].min()) - 2 * math.pi) > 0.08:
        return None

    sweep = ring[-1, 0] - ring[0, 0]
    order = np.argsort(ring[:, 0])
    us, vs = ring[order, 0], ring[order, 1]

    if surface.kind == "sphere":
        upward = (sweep > 0) == (sense > 0)
        v_pole = math.pi / 2 if upward else -math.pi / 2
        if abs(v_pole - vs.mean()) > math.pi:
            return None
    else:
        radius, angle = surface.extra[0], surface.extra[1]
        if abs(math.tan(angle)) < 1e-9:
            return None
        v_pole = -radius / math.tan(angle)

    steps = max(32, len(us))
    grid = np.linspace(us[0], us[-1], steps + 1)
    edge = np.interp(grid, us, vs)
    # Kutba tek sira uzun ucgenle gitmek isin deseni birakir; es merkezli
    # halkalara bolerek hem geometri hem golgeleme duzeliyor.
    rings_out = 4
    triangles = []
    for r in range(rings_out):
        t0 = r / rings_out
        t1 = (r + 1) / rings_out
        inner = edge + (v_pole - edge) * t1
        outer = edge + (v_pole - edge) * t0
        for k in range(steps):
            a = (grid[k], outer[k])
            b = (grid[k + 1], outer[k + 1])
            if r == rings_out - 1:
                triangles.append((a, b, ((grid[k] + grid[k + 1]) / 2.0, v_pole)))
                continue
            c = (grid[k + 1], inner[k + 1])
            d = (grid[k], inner[k])
            triangles.append((a, b, c))
            triangles.append((a, c, d))
    return triangles


def periodic_band(surface, rings):
    """Tam devir yapan iki cevrim arasini izgara ile doldurur.

    Silindirik/konik bir delik ya da goebek, uv uzayinda 2*pi genisliginde bir
    seritdir; cevrimleri basit bir poligon olusturmadigi icin kulak kirpma
    calismaz. Iki cevrimi u boyunca ornekleyip aralarini dogrudan orebiliriz.
    """
    if not surface.periodic_u or len(rings) != 2:
        return None
    if any(abs((r[:, 0].max() - r[:, 0].min()) - 2 * math.pi) > 0.08 for r in rings):
        return None
    curves = []
    for ring in rings:
        order = np.argsort(ring[:, 0])
        curves.append((ring[order, 0], ring[order, 1]))
    lo = max(c[0][0] for c in curves)
    hi = min(c[0][-1] for c in curves)
    if hi - lo < 1e-6:
        return None
    steps = max(24, int((hi - lo) / 0.12))
    us = np.linspace(lo, hi, steps + 1)
    va = np.interp(us, curves[0][0], curves[0][1])
    vb = np.interp(us, curves[1][0], curves[1][1])
    triangles = []
    for k in range(steps):
        p00, p10 = (us[k], va[k]), (us[k + 1], va[k + 1])
        p01, p11 = (us[k], vb[k]), (us[k + 1], vb[k + 1])
        triangles.append((p00, p10, p11))
        triangles.append((p00, p11, p01))
    return triangles


def _dedupe(ring, tol=1e-12):
    """Ardisik ayni noktalari ele."""
    out = [ring[0]]
    for point in ring[1:]:
        if abs(point[0] - out[-1][0]) > tol or abs(point[1] - out[-1][1]) > tol:
            out.append(point)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) <= tol and abs(out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return np.asarray(out, dtype=float)


def merge_holes(rings):
    """Delikleri dis cevrime kopru ile baglayip tek poligon yapar."""
    outer = rings[0]
    if len(rings) == 1:
        return outer
    merged = list(outer)
    for hole in rings[1:]:
        start = int(np.argmax(hole[:, 0]))
        point = hole[start]
        distances = np.linalg.norm(np.asarray(merged) - point, axis=1)
        join = int(np.argmin(distances))
        bridge = (
            merged[: join + 1]
            + [hole[(start + k) % len(hole)] for k in range(len(hole))]
            + [hole[start], merged[join]]
        )
        merged = bridge + merged[join + 1:]
    return np.asarray(merged, dtype=float)


# ── Mesh uretimi ────────────────────────────────────────────────────────────

def unwrap(values):
    """Periyodik u degerlerini surekli hale getirir."""
    out = [values[0]]
    for value in values[1:]:
        previous = out[-1]
        shifted = value
        while shifted - previous > math.pi:
            shifted -= 2 * math.pi
        while previous - shifted > math.pi:
            shifted += 2 * math.pi
        out.append(shifted)
    return out


def subdivide(surface, tri_uv, depth):
    """Yuzeyden sapma buyukse ucgeni dorde boler."""
    if depth >= MAX_BOLME:
        return [tri_uv]
    (u0, v0), (u1, v1), (u2, v2) = tri_uv
    corners = [surface.to_xyz(u0, v0), surface.to_xyz(u1, v1), surface.to_xyz(u2, v2)]
    worst = 0.0
    mids = []
    for (ua, va), (ub, vb), pa, pb in (
        ((u0, v0), (u1, v1), corners[0], corners[1]),
        ((u1, v1), (u2, v2), corners[1], corners[2]),
        ((u2, v2), (u0, v0), corners[2], corners[0]),
    ):
        um, vm = (ua + ub) / 2.0, (va + vb) / 2.0
        mids.append((um, vm))
        worst = max(worst, float(np.linalg.norm(surface.to_xyz(um, vm) - (pa + pb) / 2.0)))
    if worst <= SAPMA:
        return [tri_uv]
    m01, m12, m20 = mids
    parts = [
        ((u0, v0), m01, m20),
        (m01, (u1, v1), m12),
        (m20, m12, (u2, v2)),
        (m01, m12, m20),
    ]
    out = []
    for part in parts:
        out.extend(subdivide(surface, part, depth + 1))
    return out


def build(path: str, out_path: str) -> None:
    data = json.load(open(path, encoding="utf-8"))
    positions: list[float] = []
    normals: list[float] = []
    groups: list[int] = []
    skipped = 0
    stats: dict = {}

    for body_index, body in enumerate(data["bodies"]):
        for face in body["faces"]:
            rings3d = [
                np.asarray(loop, dtype=float).reshape(-1, 3) for loop in face["loops"]
            ]
            rings3d = [r for r in rings3d if len(r) >= 3]
            if not rings3d:
                continue
            surface = Surface(face["k"], face["b"], face["r"], np.vstack(rings3d))

            rings_uv = []
            for ring in rings3d:
                uvs = [surface.to_uv(p) for p in ring]
                us = [uv[0] for uv in uvs]
                vs = [uv[1] for uv in uvs]
                if surface.periodic_u:
                    us = unwrap(us)
                if surface.kind == "torus":
                    vs = unwrap(vs)
                rings_uv.append(np.column_stack([us, vs]))

            rings_uv = [_dedupe(r) for r in rings_uv]
            rings_uv = [r for r in rings_uv if len(r) >= 3]
            if not rings_uv:
                continue
            rings_uv.sort(key=lambda r: -abs(_area(r)))
            sense = 1.0 if face["s"] > 0 else -1.0
            tris_uv = periodic_band(surface, rings_uv)
            if tris_uv is not None:
                stats["serit"] = stats.get("serit", 0) + 1
                triangles = None
            elif (cap := polar_cap(surface, rings_uv, sense)) is not None:
                tris_uv = cap
                stats["kutup"] = stats.get("kutup", 0) + 1
                triangles = None
            else:
                polygon = merge_holes(rings_uv)
                # u radyan, v milimetre olabilir; ucgenlemeyi birim kutuda yap.
                span = polygon.max(axis=0) - polygon.min(axis=0)
                span = np.where(span > 1e-12, span, 1.0)
                triangles = ear_clip((polygon - polygon.min(axis=0)) / span)
                tris_uv = [
                    (tuple(polygon[i0]), tuple(polygon[i1]), tuple(polygon[i2]))
                    for i0, i1, i2 in triangles
                ]
            if triangles is not None and not triangles:
                skipped += 1
                stats["bos"] = stats.get("bos", 0) + 1
                continue
            stats["yuzey"] = stats.get("yuzey", 0) + 1
            if len(rings_uv) > 1:
                stats["delikli"] = stats.get("delikli", 0) + 1
            if triangles is not None and len(triangles) < len(polygon) - 2:
                stats["yarim"] = stats.get("yarim", 0) + 1
                stats.setdefault("yarim_tur", {})
                stats["yarim_tur"][face["k"]] = stats["yarim_tur"].get(face["k"], 0) + 1

            for tri in tris_uv:
                for piece in subdivide(surface, tri, 0):
                    for u, v in piece:
                        point = surface.to_xyz(u, v)
                        normal = surface.normal(u, v) * sense
                        positions.extend(float(c) for c in point)
                        normals.extend(float(c) for c in normal)
                        groups.append(body_index)

    count = len(positions) // 9
    print(f"ucgen: {count:,}   atlanan yuzey: {skipped}")
    print("istatistik:", stats)

    mesh = {
        "p": [round(v, 3) for v in positions],
        "n": [round(v, 3) for v in normals],
        "g": groups[::3],
    }
    json.dump(mesh, open(out_path, "w", encoding="utf-8"), separators=(",", ":"))
    size = len(json.dumps(mesh, separators=(",", ":"))) / 1024 / 1024
    print(f"yazildi: {out_path}  ({size:.1f} MB)")


if __name__ == "__main__":
    build(
        sys.argv[1] if len(sys.argv) > 1 else "yuzeyler.json",
        sys.argv[2] if len(sys.argv) > 2 else "mesh.json",
    )
