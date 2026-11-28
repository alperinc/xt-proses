"""X_T dosyasindan dort gorunuslu SVG uretir (on / ust / yan / izometrik)."""

from __future__ import annotations

import math
import sys

from xt_kenar import edges
from xt_oku import parse, tokenize

MARGIN = 26.0
GAP = 20.0
COS30 = math.cos(math.radians(30.0))
SIN30 = math.sin(math.radians(30.0))

VIEWS = (
    ("ONDEN  (XZ)", lambda p: (p[0], p[2])),
    ("USTTEN (XY)", lambda p: (p[0], p[1])),
    ("YANDAN (YZ)", lambda p: (p[1], p[2])),
    ("IZOMETRIK", lambda p: ((p[0] - p[1]) * COS30, p[2] - (p[0] + p[1]) * SIN30)),
)


def build(path: str, out_path: str) -> None:
    points, surfaces = parse(tokenize(path))
    lines, arcs = edges(points, surfaces)
    polylines = [[tuple(v * 1000.0 for v in q) for q in poly] for poly in lines + arcs]
    points = [tuple(v * 1000.0 for v in p) for p in points]

    spans = []
    for _, project in VIEWS:
        flat = [project(q) for poly in polylines for q in poly]
        us = [f[0] for f in flat]
        vs = [f[1] for f in flat]
        spans.append((min(us), max(us), min(vs), max(vs)))

    width = max(s[1] - s[0] for s in spans)
    height = max(s[3] - s[2] for s in spans)
    scale = 430.0 / max(width, height)

    cell_w = width * scale + 2 * MARGIN
    cell_h = height * scale + 2 * MARGIN + 18
    total_w = cell_w * 2 + GAP
    total_h = cell_h * 2 + GAP + 46

    axes = list(zip(*points))
    size = [max(a) - min(a) for a in axes]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w:.0f}" '
        f'height="{total_h:.0f}" viewBox="0 0 {total_w:.0f} {total_h:.0f}">',
        f'<rect width="{total_w:.0f}" height="{total_h:.0f}" fill="#fbfbfa"/>',
        '<g font-family="ui-monospace,Consolas,monospace">',
        f'<text x="14" y="26" font-size="15" fill="#1a1a19">{path}</text>',
        f'<text x="14" y="44" font-size="12" fill="#6b6a67">'
        f'gabari {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} mm &#183; '
        f'{len(polylines)} kenar &#183; olcek 1:{1 / scale * 10:.1f}</text>',
    ]

    for index, ((label, project), span) in enumerate(zip(VIEWS, spans)):
        ox = (index % 2) * (cell_w + GAP)
        oy = 46 + (index // 2) * (cell_h + GAP)
        min_u, max_u, min_v, max_v = span
        cx = ox + MARGIN + (width - (max_u - min_u)) * scale / 2.0
        cy = oy + MARGIN + 18 + (height - (max_v - min_v)) * scale / 2.0

        def to_xy(p, _proj=project, _cx=cx, _cy=cy, _mu=min_u, _mv=max_v):
            u, v = _proj(p)
            return (_cx + (u - _mu) * scale, _cy + (_mv - v) * scale)

        parts.append(
            f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" '
            f'fill="#ffffff" stroke="#dcdbd7" rx="4"/>'
        )
        parts.append(
            f'<text x="{ox + 10:.1f}" y="{oy + 18:.1f}" font-size="11" fill="#8b8a85">{label}</text>'
        )
        parts.append('<g fill="none" stroke="#1f4f42" stroke-width="0.5" stroke-opacity="0.6">')
        for poly in polylines:
            coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in (to_xy(q) for q in poly))
            parts.append(f'<polyline points="{coords}"/>')
        parts.append('</g>')

    parts.append('</g></svg>')
    open(out_path, "w", encoding="utf-8").write("\n".join(parts))
    print(f"yazildi: {out_path}  ({len(polylines)} kenar)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("kullanim: python xt_gorunum.py parca.x_t [cikti.svg]")
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "gorunum.svg")
