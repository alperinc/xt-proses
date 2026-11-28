"""Egri dugumlerini kose noktalariyla kirparak gercek kenarlari cikarir.

Topoloji cozulmedigi icin trim bilgisi dosyadan okunmuyor; bunun yerine
bir egrinin uzerinde yatan kose noktalari bulunup egri o noktalardan
bolunuyor. Parca sinirlayici kutusunun disina tasan yaylar atiliyor.
"""

from __future__ import annotations

import math

import numpy as np

TOL = 1e-7          # metre; kose noktasinin egri uzerinde sayilma esigi
ARC_STEP = 0.35     # radyan; yay ornekleme adimi


def _basis(axis, ref):
    a = np.array(axis, dtype=float)
    r = np.array(ref, dtype=float)
    return a, r, np.cross(a, r)


def trim_line(values, verts):
    p0 = np.array(values[0:3])
    d = np.array(values[3:6])
    w = verts - p0
    t = w @ d
    perp = w - np.outer(t, d)
    on = np.linalg.norm(perp, axis=1) < TOL
    if on.sum() < 2:
        return []
    ts = np.unique(np.round(t[on], 9))
    return [[tuple(p0 + ts[k] * d), tuple(p0 + ts[k + 1] * d)] for k in range(len(ts) - 1)]


def trim_circle(values, verts, box_lo, box_hi):
    c = np.array(values[0:3])
    a, r, e2 = _basis(values[3:6], values[6:9])
    radius = values[9]
    w = verts - c
    height = w @ a
    inplane = w - np.outer(height, a)
    on = (np.abs(height) < TOL) & (np.abs(np.linalg.norm(inplane, axis=1) - radius) < TOL)

    def sample(a0, a1):
        steps = max(2, int(abs(a1 - a0) / ARC_STEP) + 1)
        return [
            tuple(c + radius * (math.cos(t) * r + math.sin(t) * e2))
            for t in (a0 + (a1 - a0) * k / steps for k in range(steps + 1))
        ]

    if not on.any():
        arc = sample(0.0, 2.0 * math.pi)
        return [arc] if _inside(arc[len(arc) // 2], box_lo, box_hi) else []

    q = inplane[on]
    angles = np.unique(np.round(np.arctan2(q @ e2, q @ r), 9))
    out = []
    for k in range(len(angles)):
        a0 = angles[k]
        a1 = angles[(k + 1) % len(angles)]
        if k == len(angles) - 1:
            a1 += 2.0 * math.pi
        if a1 - a0 < 1e-9:
            continue
        arc = sample(a0, a1)
        if _inside(arc[len(arc) // 2], box_lo, box_hi):
            out.append(arc)
    return out


def _inside(p, lo, hi):
    return all(lo[k] <= p[k] <= hi[k] for k in range(3))


def edges(points, surfaces):
    """Kirpilmis kenarlari (metre cinsinden polyline listesi) dondurur."""
    verts = np.array(points, dtype=float)
    margin = 0.02 * float(np.max(verts.max(axis=0) - verts.min(axis=0)))
    lo = verts.min(axis=0) - margin
    hi = verts.max(axis=0) + margin

    lines = []
    for values in surfaces[30]:
        lines.extend(trim_line(values, verts))
    arcs = []
    for values in surfaces[31]:
        arcs.extend(trim_circle(values, verts, lo, hi))
    return lines, arcs
