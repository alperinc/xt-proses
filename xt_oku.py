"""Parasolid X_T (metin) dosyasindan olcu cikarir.

Sema katalogu gerektirmez: analitik geometri dugumlerini dogrudan okur.
Dogrulama: eksen/referans vektorlerinin birim uzunlukta olmasi sarti.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter

NUMBER = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
UINT = re.compile(r"^\d+$")

# tip -> (ad, geometri alan sayisi, birim vektorlerin geometri icindeki indisleri)
SURFACES = {
    30: ("LINE", 6, [(3, 6)]),
    31: ("CIRCLE", 10, [(3, 6), (6, 9)]),
    50: ("PLANE", 9, [(3, 6), (6, 9)]),
    51: ("CYLINDER", 10, [(3, 6), (7, 10)]),
    52: ("CONE", 12, [(3, 6), (9, 12)]),
    53: ("SPHERE", 10, [(4, 7), (7, 10)]),
    54: ("TORUS", 11, [(3, 6), (8, 11)]),
}
GEOM_START = 8       # isaret damgasi dahil
POINT_START = 7      # POINT dugumunde damga yok


def tokenize(path: str) -> list[str]:
    raw = open(path, "rb").read()
    index = raw.find(b"**END_OF_HEADER")
    if index < 0:
        raise SystemExit("X_T basligi bulunamadi")
    body = raw[index:].split(b"\n", 1)[1].decode("latin-1")
    # Satirlar 80 sutunda, token ortasindan bolunuyor: bosluk EKLEMEDEN birlestir.
    body = body.replace("\r\n", "").replace("\n", "")
    return [token for token in body.split(" ") if token]


def as_float(token: str) -> float | None:
    return float(token) if NUMBER.match(token) else None


def unit(values: list[float], span: tuple[int, int]) -> bool:
    chunk = values[span[0]:span[1]]
    return abs(math.hypot(*chunk) - 1.0) < 1e-6


def parse(tokens: list[str]) -> tuple[list[tuple[float, float, float]], dict[int, list]]:
    points: list[tuple[float, float, float]] = []
    surfaces: dict[int, list] = {code: [] for code in SURFACES}
    limit = len(tokens)

    for i, token in enumerate(tokens):
        if not UINT.match(token):
            continue
        code = int(token)

        if code == 29:
            end = i + POINT_START + 3
            if end > limit or not all(UINT.match(t) for t in tokens[i + 1:i + POINT_START]):
                continue
            raw = tokens[i + POINT_START:end]
            if not all(NUMBER.match(t) and ("." in t or "e" in t or "E" in t or t == "0")
                       for t in raw):
                continue
            values = [float(t) for t in raw]
            if max(abs(v) for v in values) < 100.0:
                points.append((values[0], values[1], values[2]))
            continue

        if code not in SURFACES:
            continue
        _, count, unit_spans = SURFACES[code]
        end = i + GEOM_START + count
        if end > limit or not all(UINT.match(t) for t in tokens[i + 1:i + GEOM_START]):
            continue
        head = tokens[i + GEOM_START]
        if not head or head[0] not in "+-":
            continue
        raw = [head[1:]] + tokens[i + GEOM_START + 1:end]
        values = []
        for t in raw:
            value = as_float(t)
            if value is None:
                break
            values.append(value)
        if len(values) != count:
            continue
        if not all(unit(values, span) for span in unit_spans):
            continue
        surfaces[code].append(values)

    return points, surfaces


def group(values: list[float], tol: float = 5e-7) -> list[tuple[float, int]]:
    counter: Counter[float] = Counter()
    for value in values:
        key = next((k for k in counter if abs(k - value) < tol), value)
        counter[key] += 1
    return sorted(counter.items())


def report(path: str) -> None:
    tokens = tokenize(path)
    points, surfaces = parse(tokens)

    print(f"Dosya       : {path}")
    print(f"Token       : {len(tokens):,}")
    print(f"Nokta       : {len(points):,}")

    if not points:
        raise SystemExit("Nokta dugumu bulunamadi")

    axes = list(zip(*points))
    print("\n--- SINIRLAYICI KUTU (kose noktalarindan, mm) ---")
    sizes = []
    for name, values in zip("XYZ", axes):
        low, high = min(values) * 1000, max(values) * 1000
        sizes.append(high - low)
        print(f"  {name}: {low:9.3f} .. {high:9.3f}   olcu {high - low:8.3f}")
    print(f"  Gabari: {sizes[0]:.2f} x {sizes[1]:.2f} x {sizes[2]:.2f} mm")

    print("\n--- GEOMETRI SAYIMI ---")
    for code, (name, _, _) in SURFACES.items():
        if surfaces[code]:
            print(f"  {name:9s} (tip {code:3d}): {len(surfaces[code]):5d}")

    if surfaces[51]:
        print("\n--- SILINDIR CAPLARI (mm) ---")
        for radius, count in group([s[6] for s in surfaces[51]]):
            print(f"  O{radius * 2000:8.3f}   x{count}")

    if surfaces[31]:
        print("\n--- CEMBER CAPLARI (mm) ---")
        rows = group([s[9] for s in surfaces[31]])
        for radius, count in rows[:25]:
            print(f"  O{radius * 2000:8.3f}   x{count}")
        if len(rows) > 25:
            print(f"  ... {len(rows) - 25} farkli cap daha")

    if surfaces[54]:
        print("\n--- TORUS / RADYUS (mm) ---")
        for minor, count in group([s[7] for s in surfaces[54]]):
            print(f"  R{minor * 1000:8.3f}   x{count}")

    if surfaces[52]:
        print("\n--- KONI ACILARI (derece) ---")
        angles = [math.degrees(math.atan2(s[7], s[8])) for s in surfaces[52]]
        for angle, count in group([round(a, 4) for a in angles], tol=1e-3):
            print(f"  {angle:8.3f}    x{count}")

    if surfaces[53]:
        print("\n--- KURE YARICAPLARI (mm) ---")
        for radius, count in group([s[3] for s in surfaces[53]]):
            print(f"  R{radius * 1000:8.3f}   x{count}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit("kullanim: python xt_oku.py parca.x_t")
    report(sys.argv[1])
