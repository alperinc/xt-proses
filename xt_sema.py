"""Sema katalogu olmayan X_T dosyalari icin kayit yerlesimi cikarimi.

Eski Parasolid surumleri (or. sch_8008) dosyaya gomulu sema tanimi koymaz;
alan yerlesimleri bilinmeden akis cozulemez.

Yontem: dogrulanabilen geometri kayitlari (birim vektor sinamasindan gecen
analitik egri/yuzeyler) sabit capa alinir. Iki capa arasindaki bosluk, kayit
dizisine ayristirilir. Ayristirma iki kisitla sinanir:

1. Her kaydin ilk tokeni gecerli bir dugum tipi olmali.
2. Her kaydin ikinci tokeni entity index'tir ve akista benzersizdir;
   capalarin index'leriyle cakisan bir cozum yanlistir.

Bu kisitlar altinda tek bir ayristirma kaliyorsa yerlesim ogrenilmis olur.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from xt_oku import SURFACES, tokenize

UINT = re.compile(r"^\d+$")
NUMBER = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")

MAX_TYPE = 250
MAX_RECORD = 60
GAP_NODES = 7


def _is_real(token: str) -> bool:
    return bool(NUMBER.match(token)) and (
        "." in token or "e" in token or "E" in token or token == "0"
    )


def _unit(values, span) -> bool:
    return abs(math.hypot(*values[span[0]:span[1]]) - 1.0) < 1e-6


def anchors(tokens: list[str]) -> list[tuple[int, int, int, int]]:
    """Dogrulanmis kayitlar: (baslangic, bitis, tip, entity_index)."""
    found: list[tuple[int, int, int, int]] = []
    limit = len(tokens)
    for i, token in enumerate(tokens):
        if not UINT.match(token):
            continue
        code = int(token)

        if code == 29:
            end = i + 10
            if end > limit or not all(UINT.match(t) for t in tokens[i + 1:i + 7]):
                continue
            if not all(_is_real(t) for t in tokens[i + 7:end]):
                continue
            values = [float(t) for t in tokens[i + 7:end]]
            if max(abs(v) for v in values) < 100.0:
                found.append((i, end, code, int(tokens[i + 1])))
            continue

        if code not in SURFACES:
            continue
        _, count, spans = SURFACES[code]
        end = i + 8 + count
        if end > limit or not all(UINT.match(t) for t in tokens[i + 1:i + 8]):
            continue
        head = tokens[i + 8]
        if not head or head[0] not in "+-":
            continue
        raw = [head[1:]] + tokens[i + 9:end]
        if not all(NUMBER.match(t) for t in raw):
            continue
        values = [float(t) for t in raw]
        if all(_unit(values, span) for span in spans):
            found.append((i, end, code, int(tokens[i + 1])))

    clean: list[tuple[int, int, int, int]] = []
    last = -1
    for item in found:
        if item[0] >= last:
            clean.append(item)
            last = item[1]
    return clean


class Layout:
    """Tip -> kayit uzunlugu; sabit ya da sayac bagimli."""

    def __init__(self) -> None:
        self.fixed: dict[int, int] = {29: 10}
        for code, (_, count, _) in SURFACES.items():
            self.fixed[code] = 8 + count
        self.variable: dict[int, int] = {}

    def size(self, tokens: list[str], pos: int) -> int | None:
        code = int(tokens[pos])
        if code in self.fixed:
            return self.fixed[code]
        if code in self.variable:
            if pos + 1 >= len(tokens) or not UINT.match(tokens[pos + 1]):
                return None
            return int(tokens[pos + 1]) + self.variable[code]
        return None

    def known(self, code: int) -> bool:
        return code in self.fixed or code in self.variable


def _decompose(tokens, start, stop, layout, taken, max_index, budget):
    """Boslugun kayit ayristirmalarini bul. Cozum: [(tip, sayac, uzunluk)]."""
    solutions = []

    def ok(pos: int) -> bool:
        if not UINT.match(tokens[pos]):
            return False
        code = int(tokens[pos])
        if code < 1 or code > MAX_TYPE:
            return False
        if pos + 1 >= stop or not UINT.match(tokens[pos + 1]):
            return False
        index = int(tokens[pos + 1])
        return 1 <= index <= max_index and index not in taken

    def walk(pos, assigned, trace, depth):
        if len(solutions) > 1 or depth > GAP_NODES:
            return
        if pos == stop:
            solutions.append(list(trace))
            return
        if pos >= stop or not ok(pos):
            return
        code = int(tokens[pos])
        count = int(tokens[pos + 1])
        size = layout.size(tokens, pos) or assigned.get(code)
        if size is not None:
            if pos + size <= stop:
                walk(pos + size, assigned, trace, depth + 1)
            return
        if len(assigned) >= budget:
            return
        for candidate in range(3, MAX_RECORD + 1):
            if pos + candidate > stop:
                break
            assigned[code] = candidate
            trace.append((code, count, candidate))
            walk(pos + candidate, assigned, trace, depth + 1)
            trace.pop()
            del assigned[code]
            if len(solutions) > 1:
                return

    walk(start, {}, [], 0)
    return solutions


def _commit(layout: Layout, observed: dict[int, list[tuple[int, int]]]) -> int:
    learned = 0
    for code, samples in observed.items():
        if layout.known(code) or len(samples) < 3:
            continue
        sizes = Counter(size for _, size in samples)
        (size, hits), = sizes.most_common(1)
        if hits / len(samples) > 0.92:
            layout.fixed[code] = size
            learned += 1
            continue
        deltas = Counter(size - count for count, size in samples)
        (delta, hits), = deltas.most_common(1)
        if hits / len(samples) > 0.92 and delta >= 3:
            layout.variable[code] = delta
            learned += 1
    return learned


def infer(tokens: list[str]):
    spans = anchors(tokens)
    taken = {item[3] for item in spans}
    max_index = max(taken) * 2
    layout = Layout()
    gaps = [(spans[k][1], spans[k + 1][0]) for k in range(len(spans) - 1)]

    for _ in range(10):
        observed: dict[int, list[tuple[int, int]]] = {}
        for budget in (1, 2):
            for start, stop in gaps:
                if start >= stop:
                    continue
                found = _decompose(tokens, start, stop, layout, taken, max_index, budget)
                if len(found) != 1:
                    continue
                for code, count, size in found[0]:
                    observed.setdefault(code, []).append((count, size))
            if observed:
                break
        if _commit(layout, observed) == 0:
            break

    end, _ = scan(tokens, layout, spans[0][0])
    return layout, {"capa": len(spans), "tip": len(layout.fixed) + len(layout.variable)}


def scan(tokens: list[str], layout: Layout, start: int):
    """Akisi yuru; (kayitlar, durma konumu). Kayit = (tip, index, alanlar)."""
    records = []
    pos = start
    limit = len(tokens)
    while pos < limit:
        if not UINT.match(tokens[pos]):
            break
        code = int(tokens[pos])
        if code < 1 or code > MAX_TYPE:
            break
        size = layout.size(tokens, pos)
        if size is None or pos + size > limit:
            break
        if not UINT.match(tokens[pos + 1]):
            break
        records.append((code, int(tokens[pos + 1]), tokens[pos + 2:pos + size]))
        pos += size
    return records, pos


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        sys.exit("kullanim: python xt_sema.py parca.x_t")
    toks = tokenize(sys.argv[1])
    table, info = infer(toks)
    spans = anchors(toks)
    begin = spans[0][0]
    records, stop = scan(toks, table, begin)
    covered = 100.0 * (stop - begin) / (len(toks) - begin)

    print(f"token {len(toks):,} | capa {info['capa']} | cozulen tip {info['tip']}")
    print(f"sabit    : {dict(sorted(table.fixed.items()))}")
    print(f"degisken : {dict(sorted(table.variable.items()))}")
    print(f"\nyuruyus  : {len(records):,} kayit, token {stop:,}/{len(toks):,} (%{covered:.1f})")
    if stop < len(toks):
        print("durus    :", " ".join(toks[stop:stop + 14]))
    print("dagilim  :", dict(sorted(Counter(r[0] for r in records).items())))
