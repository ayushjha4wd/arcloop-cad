"""Drafting: a drawing model (sheet, views, dimensions, GD&T, datums, finish
symbols, notes, title block) rendered to SVG and DXF (ezdxf). Symbols follow
ASME Y14.5-2018 / ISO 1101 conventions."""
from __future__ import annotations

import datetime as _dt
import html
import math
from dataclasses import dataclass, field
from typing import Any

GDT_SYMBOLS = {
    "straightness": "⏤", "flatness": "⏥", "circularity": "○", "cylindricity": "⌭",
    "profile_line": "⌒", "profile_surface": "⌓", "perpendicularity": "⊥", "parallelism": "∥",
    "angularity": "∠", "position": "⌖", "concentricity": "◎", "symmetry": "⌯",
    "circular_runout": "↗", "total_runout": "⌰",
}
SHEETS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594)}


@dataclass
class Dim:
    kind: str                  # linear | diameter | radius | angle | note
    p1: tuple[float, float]
    p2: tuple[float, float]
    offset: float = 10
    text: str = ""
    tol: str = ""              # e.g. "Ø25 k6" or "+0.1/-0" or "±0.05"
    view: str = "front"
    critical: bool = False
    id: str = ""


@dataclass
class GDT:
    symbol: str
    tol: float
    datums: list[str]
    anchor: tuple[float, float]
    view: str = "front"
    diameter_zone: bool = False
    modifier: str = ""         # Ⓜ Ⓛ
    id: str = ""
    target: tuple[float, float] | None = None   # leader end point (view coords)


@dataclass
class Datum:
    letter: str
    anchor: tuple[float, float]
    view: str = "front"
    id: str = ""


@dataclass
class Finish:
    ra: float
    anchor: tuple[float, float]
    view: str = "front"
    process: str = ""
    id: str = ""


@dataclass
class View:
    name: str
    origin: tuple[float, float]    # sheet mm
    scale: float
    hatch: list[list[tuple[float, float]]] = field(default_factory=list)   # closed polygons to hatch (section)
    lines: list[tuple[tuple[float, float], tuple[float, float], str]] = field(default_factory=list)  # (p,q,style)
    circles: list[tuple[tuple[float, float], float, str]] = field(default_factory=list)
    label: str = ""


@dataclass
class Drawing:
    title: str
    part_no: str
    material: str
    sheet: str = "A3"
    scale_label: str = "1:1"
    views: dict[str, View] = field(default_factory=dict)
    dims: list[Dim] = field(default_factory=list)
    gdt: list[GDT] = field(default_factory=list)
    datums: list[Datum] = field(default_factory=list)
    finishes: list[Finish] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    general_tol: str = "ISO 2768-mK"
    standard: str = "ASME Y14.5-2018"
    projection: str = "third-angle"
    revision: str = "A"
    drawn_by: str = "Arcloop CAD Agent"
    _n: int = 0

    def _id(self, p: str) -> str:
        self._n += 1
        return f"{p}{self._n}"

    def add_dim(self, **kw) -> Dim:
        d = Dim(**kw); d.id = d.id or self._id("DIM"); self.dims.append(d); return d

    def add_gdt(self, **kw) -> GDT:
        g = GDT(**kw); g.id = g.id or self._id("GDT"); self.gdt.append(g); return g

    def occupied(self) -> list[tuple[float, float, float, float]]:
        """Sheet-mm rectangles used by views (+label), notes and title block."""
        W, H = SHEETS[self.sheet]
        rects = [(W - 192, H - 46, W - 8, H - 8), (12, 12, 160, 24 + 4.6 * len(self.notes))]
        for v in self.views.values():
            pts = [p for l in v.lines for p in l[:2]] + [(c[0][0] + sx * c[1], c[0][1] + sy * c[1]) for c in v.circles
                                                          for sx in (-1, 1) for sy in (-1, 1)]
            pts += [p for r in v.hatch for lp in r for p in lp]
            if not pts:
                continue
            xs = [v.origin[0] + p[0] * v.scale for p in pts]
            ys = [v.origin[1] - p[1] * v.scale for p in pts]
            rects.append((min(xs) - 14, min(ys) - 14, max(xs) + 26, max(ys) + 22))
        return rects

    def free_spot(self, w: float, h: float) -> tuple[float, float] | None:
        """Top-left sheet position for a w×h block that overlaps nothing (scan right→left, bottom→top)."""
        W, H = SHEETS[self.sheet]
        occ = self.occupied()
        y = H - 50 - h
        while y >= 14:
            x = W - 14 - w
            while x >= 14:
                if all(x + w < a or x > c or y + h < b or y > d for a, b, c, d in occ):
                    return x, y
                x -= 4
            y -= 4
        return None

    def _assign_ids(self) -> None:
        for d in self.datums:
            if not d.id:
                d.id = self._id("DAT")
        for f in self.finishes:
            if not f.id:
                f.id = self._id("RA")

    def find(self, aid: str):
        self._assign_ids()
        for coll in (self.dims, self.gdt, self.datums, self.finishes):
            for a in coll:
                if a.id == aid:
                    return a
        return None

    def move(self, aid: str, dx_sheet: float, dy_sheet: float) -> dict:
        a = self.find(aid)
        if a is None:
            raise KeyError(aid)
        v = self.views[a.view]
        du, dv = dx_sheet / v.scale, -dy_sheet / v.scale
        if hasattr(a, "p1"):                     # dimension: move text/leader end (keep feature attachment)
            if a.kind == "note":
                a.p2 = (a.p2[0] + du, a.p2[1] + dv)
            elif a.kind == "linear_h":
                a.offset -= dy_sheet
            else:
                a.offset += dx_sheet
        else:
            a.anchor = (a.anchor[0] + du, a.anchor[1] + dv)
        return {"id": aid, "moved": [dx_sheet, dy_sheet]}

    def edit(self, aid: str, **kw) -> dict:
        if aid.startswith("NOTE"):
            i = int(aid[4:]) - 1
            self.notes[i] = kw.get("text", self.notes[i])
            return {"id": aid, "text": self.notes[i]}
        a = self.find(aid)
        if a is None:
            raise KeyError(aid)
        for k, v in kw.items():
            if k in ("tolerance", "tol") and hasattr(a, "symbol"):
                a.tol = float(v)
            elif hasattr(a, k):
                setattr(a, k, type(getattr(a, k))(v) if getattr(a, k) is not None and not isinstance(getattr(a, k), (list, tuple)) else v)
        return {"id": aid, **{k: getattr(a, k, None) for k in kw}}

    def delete(self, aid: str) -> None:
        if aid.startswith("NOTE"):
            self.notes.pop(int(aid[4:]) - 1)
            return
        for coll in (self.dims, self.gdt, self.datums, self.finishes):
            for a in list(coll):
                if a.id == aid:
                    coll.remove(a)
                    return
        raise KeyError(aid)

    def summary(self) -> dict:
        return {"title": self.title, "sheet": self.sheet, "views": list(self.views), "dimensions": len(self.dims),
                "gdt_frames": [{"id": g.id, "symbol": g.symbol, "tol": g.tol, "datums": g.datums} for g in self.gdt],
                "datums": [d.letter for d in self.datums], "finishes": [f.ra for f in self.finishes],
                "notes": self.notes, "standard": self.standard, "general_tolerance": self.general_tol}

    # ------------------------------------------------------------------ SVG
    def to_svg(self) -> str:
        W, H = SHEETS[self.sheet]
        o: list[str] = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" '
                        f'viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
                        '<defs><marker id="ar" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="4" '
                        'markerHeight="4" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z"/></marker></defs>',
                        f'<rect width="{W}" height="{H}" fill="white"/>',
                        f'<rect x="10" y="10" width="{W - 20}" height="{H - 20}" fill="none" stroke="#000" stroke-width="0.7"/>']
        sty = {"visible": 'stroke="#000" stroke-width="0.5"', "hidden": 'stroke="#000" stroke-width="0.3" stroke-dasharray="2,1"',
               "center": 'stroke="#000" stroke-width="0.2" stroke-dasharray="6,1.5,1,1.5"', "thin": 'stroke="#000" stroke-width="0.2"',
               "hatch": 'stroke="#000" stroke-width="0.15"'}
        for v in self.views.values():
            T = lambda p, v=v: (v.origin[0] + p[0] * v.scale, v.origin[1] - p[1] * v.scale)
            for p, q, s in v.lines:
                a, b = T(p), T(q)
                o.append(f'<line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" {sty.get(s, sty["visible"])}/>')
            for c, r, s in v.circles:
                a = T(c)
                o.append(f'<circle cx="{a[0]:.3f}" cy="{a[1]:.3f}" r="{r * v.scale:.3f}" fill="none" {sty.get(s, sty["visible"])}/>')
            if v.label:
                o.append(f'<text x="{v.origin[0]:.1f}" y="{v.origin[1] + 0:.1f}" font-size="3.5" dy="0" '
                         f'transform="translate(0,{self._view_label_dy(v):.1f})">{html.escape(v.label)}</text>')
        self._assign_ids()
        for v in self.views.values():
            for region in v.hatch:
                o += _hatch_svg(region, v)
        for d in self.dims:
            o.append(f'<g data-id="{d.id}" class="ann">'); o += self._svg_dim(d); o.append("</g>")
        for g in self.gdt:
            o.append(f'<g data-id="{g.id}" class="ann">'); o += self._svg_gdt(g); o.append("</g>")
        for d in self.datums:
            v = self.views[d.view]; x, y = v.origin[0] + d.anchor[0] * v.scale, v.origin[1] - d.anchor[1] * v.scale
            o.append(f'<g data-id="{d.id}" class="ann">')
            o.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{x:.2f}" y2="{y + 8:.2f}" stroke="#000" stroke-width="0.3"/>'
                     f'<path d="M{x - 2:.2f},{y:.2f} L{x + 2:.2f},{y:.2f} L{x:.2f},{y + 2.5:.2f} z" fill="#000"/>'
                     f'<rect x="{x - 3:.2f}" y="{y + 8:.2f}" width="6" height="6" fill="white" stroke="#000" stroke-width="0.35"/>'
                     f'<text x="{x:.2f}" y="{y + 12.6:.2f}" font-size="4" text-anchor="middle">{d.letter}</text></g>')
        for f in self.finishes:
            v = self.views[f.view]; x, y = v.origin[0] + f.anchor[0] * v.scale, v.origin[1] - f.anchor[1] * v.scale
            o.append(f'<g data-id="{f.id}" class="ann"><path d="M{x - 3:.2f},{y - 5:.2f} L{x:.2f},{y:.2f} L{x + 6:.2f},{y - 10:.2f}" fill="none" stroke="#000" stroke-width="0.3"/>'
                     f'<text x="{x + 1:.2f}" y="{y - 10.5:.2f}" font-size="2.6">Ra {f.ra:g}</text></g>')
        o += self._svg_title(W, H)
        ny = 22
        o.append(f'<text x="16" y="{ny}" font-size="3.2" font-weight="bold">NOTES:</text>')
        for i, n in enumerate(self.notes, 1):
            o.append(f'<text data-id="NOTE{i}" class="ann" x="16" y="{ny + 4.6 * i}" font-size="2.8">{i}. {html.escape(n)}</text>')
        o.append("</svg>")
        return "\n".join(o)

    def _view_label_dy(self, v: View) -> float:
        ys = [p[1] for l in v.lines for p in l[:2]] or [0]
        rs = [c[1] for c in v.circles] or [0]
        return 16 + max(abs(min(ys)), max(rs)) * v.scale

    def _svg_dim(self, d: Dim) -> list[str]:
        v = self.views[d.view]
        T = lambda p: (v.origin[0] + p[0] * v.scale, v.origin[1] - p[1] * v.scale)
        a, b = T(d.p1), T(d.p2)
        label = html.escape((d.text + (" " + d.tol if d.tol else "")).strip())
        col = "#b00020" if d.critical else "#000"
        if d.kind == "linear_h":
            y = min(a[1], b[1]) - d.offset
            return [f'<line x1="{a[0]:.2f}" y1="{a[1] - 1:.2f}" x2="{a[0]:.2f}" y2="{y - 1.5:.2f}" stroke="#000" stroke-width="0.18"/>',
                    f'<line x1="{b[0]:.2f}" y1="{b[1] - 1:.2f}" x2="{b[0]:.2f}" y2="{y - 1.5:.2f}" stroke="#000" stroke-width="0.18"/>',
                    f'<line x1="{a[0]:.2f}" y1="{y:.2f}" x2="{b[0]:.2f}" y2="{y:.2f}" stroke="{col}" stroke-width="0.25" marker-start="url(#ar)" marker-end="url(#ar)"/>',
                    f'<text x="{(a[0] + b[0]) / 2:.2f}" y="{y - 1:.2f}" font-size="2.8" text-anchor="middle" fill="{col}">{label}</text>']
        if d.kind in ("linear_v", "diameter"):
            x = max(a[0], b[0]) + d.offset
            return [f'<line x1="{a[0] + 1:.2f}" y1="{a[1]:.2f}" x2="{x + 1.5:.2f}" y2="{a[1]:.2f}" stroke="#000" stroke-width="0.18"/>',
                    f'<line x1="{b[0] + 1:.2f}" y1="{b[1]:.2f}" x2="{x + 1.5:.2f}" y2="{b[1]:.2f}" stroke="#000" stroke-width="0.18"/>',
                    f'<line x1="{x:.2f}" y1="{a[1]:.2f}" x2="{x:.2f}" y2="{b[1]:.2f}" stroke="{col}" stroke-width="0.25" marker-start="url(#ar)" marker-end="url(#ar)"/>',
                    f'<text x="{x - 1:.2f}" y="{(a[1] + b[1]) / 2:.2f}" font-size="2.8" text-anchor="middle" fill="{col}" '
                    f'transform="rotate(-90 {x - 1:.2f} {(a[1] + b[1]) / 2:.2f})">{label}</text>']
        # note / leader
        return [f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke="#000" stroke-width="0.2" marker-start="url(#ar)"/>',
                f'<text x="{b[0] + 1:.2f}" y="{b[1] - 0.8:.2f}" font-size="2.8" fill="{col}">{label}</text>']

    def _svg_gdt(self, g: GDT) -> list[str]:
        v = self.views[g.view]
        x, y = v.origin[0] + g.anchor[0] * v.scale, v.origin[1] - g.anchor[1] * v.scale
        tol_txt = ("Ø" if g.diameter_zone else "") + f"{g.tol:g}" + {"Ⓜ": " (M)", "Ⓛ": " (L)"}.get(g.modifier, g.modifier)
        cells = ["", tol_txt] + g.datums
        widths = [7, max(12, 2.0 * len(tol_txt) + 4)] + [max(6, 2.6 * len(d) + 3) for d in g.datums]
        o = []
        if g.target is not None:
            tx, ty = v.origin[0] + g.target[0] * v.scale, v.origin[1] - g.target[1] * v.scale
            o.append(f'<path d="M{x:.2f},{y + 3:.2f} L{x - 4:.2f},{y + 3:.2f} L{tx:.2f},{ty:.2f}" fill="none" '
                     f'stroke="#000" stroke-width="0.2" marker-end="url(#ar)"/>')
        cx = x
        for i, (c, w) in enumerate(zip(cells, widths)):
            o.append(f'<rect x="{cx:.2f}" y="{y:.2f}" width="{w:.2f}" height="6" fill="white" stroke="#000" stroke-width="0.3"/>')
            if i == 0:
                o.append(_gdt_glyph(g.symbol, cx + w / 2, y + 3))
            else:
                o.append(f'<text x="{cx + w / 2:.2f}" y="{y + 4.3:.2f}" font-size="3.3" text-anchor="middle">{html.escape(c)}</text>')
            cx += w
        return o

    def _svg_title(self, W, H) -> list[str]:
        x0, y0, w, h = W - 190, H - 42, 180, 32
        rows = [("TITLE", self.title), ("PART NO.", self.part_no), ("MATERIAL", self.material),
                ("SCALE", self.scale_label), ("SHEET", self.sheet), ("REV", self.revision),
                ("STANDARD", self.standard), ("GEN. TOL.", self.general_tol),
                ("PROJECTION", self.projection), ("UNITS", "mm"),
                ("DRAWN", self.drawn_by), ("DATE", _dt.date.today().isoformat())]
        o = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="white" stroke="#000" stroke-width="0.5"/>']
        cw, rh = w / 4, h / 6
        for i, (k, val) in enumerate(rows):
            c, r = (i % 2) * 2, i // 2
            xx, yy = x0 + c * cw, y0 + r * rh
            o.append(f'<rect x="{xx:.1f}" y="{yy:.1f}" width="{cw * 2:.1f}" height="{rh:.1f}" fill="none" stroke="#000" stroke-width="0.2"/>'
                     f'<text x="{xx + 1:.1f}" y="{yy + 3.6:.1f}" font-size="2">{k}</text>'
                     f'<text x="{xx + 18:.1f}" y="{yy + 3.8:.1f}" font-size="2.8" font-weight="bold">{html.escape(str(val))[:40]}</text>')
        o.append(f'<text x="{x0 + w - 2}" y="{y0 - 2}" font-size="3" text-anchor="end">ARCLOOP</text>')
        return o

    # ------------------------------------------------------------------ DXF
    def to_dxf(self, path: str) -> str:
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
        doc = ezdxf.new("R2018", setup=True)
        for name, color, lt in (("VISIBLE", 7, "CONTINUOUS"), ("HIDDEN", 8, "DASHED"), ("CENTER", 1, "CENTER"),
                                ("DIM", 3, "CONTINUOUS"), ("GDT", 5, "CONTINUOUS"), ("TITLE", 7, "CONTINUOUS")):
            doc.layers.add(name, color=color, linetype=lt)
        msp = doc.modelspace()
        W, H = SHEETS[self.sheet]
        layer = {"visible": "VISIBLE", "hidden": "HIDDEN", "center": "CENTER", "thin": "DIM", "hatch": "DIM"}
        F = lambda v, p: (v.origin[0] + p[0] * v.scale, H - (v.origin[1] - p[1] * v.scale))
        msp.add_lwpolyline([(10, 10), (W - 10, 10), (W - 10, H - 10), (10, H - 10)], close=True, dxfattribs={"layer": "TITLE"})
        for v in self.views.values():
            for p, q, s in v.lines:
                msp.add_line(F(v, p), F(v, q), dxfattribs={"layer": layer.get(s, "VISIBLE")})
            for c, r, s in v.circles:
                msp.add_circle(F(v, c), r * v.scale, dxfattribs={"layer": layer.get(s, "VISIBLE")})
        for d in self.dims:
            v = self.views[d.view]
            a, b = F(v, d.p1), F(v, d.p2)
            txt = (d.text + (" " + d.tol if d.tol else "")).strip().replace("Ø", "%%c")
            if d.kind == "linear_h":
                dim = msp.add_linear_dim(base=(a[0], max(a[1], b[1]) + d.offset), p1=a, p2=b, text=txt,
                                         dimstyle="EZDXF", dxfattribs={"layer": "DIM"})
                dim.render()
            elif d.kind in ("linear_v", "diameter"):
                dim = msp.add_linear_dim(base=(max(a[0], b[0]) + d.offset, a[1]), p1=a, p2=b, angle=90, text=txt,
                                         dimstyle="EZDXF", dxfattribs={"layer": "DIM"})
                dim.render()
            else:
                msp.add_line(a, b, dxfattribs={"layer": "DIM"})
                msp.add_text(txt, height=2.5, dxfattribs={"layer": "DIM"}).set_placement((b[0] + 1, b[1]))
        for g in self.gdt:
            v = self.views[g.view]
            x, y = F(v, g.anchor)
            cells = [g.symbol.upper()[:4], ("%%c" if g.diameter_zone else "") + f"{g.tol:g}{g.modifier}"] + g.datums
            widths = [8, 14] + [6] * len(g.datums)
            cx = x
            for c, w in zip(cells, widths):
                msp.add_lwpolyline([(cx, y), (cx + w, y), (cx + w, y - 6), (cx, y - 6)], close=True, dxfattribs={"layer": "GDT"})
                msp.add_text(c, height=2.5, dxfattribs={"layer": "GDT"}).set_placement(
                    (cx + w / 2, y - 3), align=TextEntityAlignment.MIDDLE_CENTER)
                cx += w
        for dt in self.datums:
            v = self.views[dt.view]
            x, y = F(v, dt.anchor)
            msp.add_lwpolyline([(x - 3, y - 8), (x + 3, y - 8), (x + 3, y - 14), (x - 3, y - 14)], close=True, dxfattribs={"layer": "GDT"})
            msp.add_line((x, y), (x, y - 8), dxfattribs={"layer": "GDT"})
            msp.add_text(dt.letter, height=3, dxfattribs={"layer": "GDT"}).set_placement((x, y - 11), align=TextEntityAlignment.MIDDLE_CENTER)
        for i, n in enumerate(self.notes, 1):
            msp.add_text(f"{i}. {n}", height=2.5, dxfattribs={"layer": "TITLE"}).set_placement((16, H - 22 - 4.6 * i))
        x0, y0 = W - 190, 10
        msp.add_lwpolyline([(x0, y0), (x0 + 180, y0), (x0 + 180, y0 + 32), (x0, y0 + 32)], close=True, dxfattribs={"layer": "TITLE"})
        for i, (k, val) in enumerate([("TITLE", self.title), ("PART NO", self.part_no), ("MATERIAL", self.material),
                                      ("SCALE", self.scale_label), ("STANDARD", self.standard), ("GEN TOL", self.general_tol)]):
            msp.add_text(f"{k}: {val}", height=2.5, dxfattribs={"layer": "TITLE"}).set_placement((x0 + 3, y0 + 28 - 4.8 * i))
        doc.saveas(path)
        return path


def _hatch_svg(region, v: View, pitch: float = 2.0) -> list[str]:
    """45° section hatching clipped to a region (outer loop + holes, even-odd scanline)."""
    import math as _m
    loops = [[(v.origin[0] + x * v.scale, v.origin[1] - y * v.scale) for x, y in lp] for lp in region]
    o = ['<path d="' + " ".join("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in P) + " Z" for P in loops)
         + '" fill="none" stroke="#000" stroke-width="0.5"/>']
    c, s = _m.cos(_m.pi / 4), _m.sin(_m.pi / 4)
    Rs = [[(x * c + y * s, -x * s + y * c) for x, y in P] for P in loops]
    ys = [p[1] for R in Rs for p in R]
    y = min(ys) + pitch / 2
    while y < max(ys):
        xs = []
        for R in Rs:
            for i in range(len(R)):
                (x1, y1), (x2, y2) = R[i - 1], R[i]
                if (y1 > y) != (y2 > y):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for a, b in zip(xs[0::2], xs[1::2]):  # noqa: B905
            p, q = (a * c - y * s, a * s + y * c), (b * c - y * s, b * s + y * c)
            o.append(f'<line x1="{p[0]:.2f}" y1="{p[1]:.2f}" x2="{q[0]:.2f}" y2="{q[1]:.2f}" stroke="#000" stroke-width="0.15"/>')
        y += pitch
    return o


def _gdt_glyph(sym: str, cx: float, cy: float) -> str:
    st = 'fill="none" stroke="#000" stroke-width="0.3"'
    P = lambda d: f'<path d="{d}" {st}/>'
    C = lambda r, dx=0.0: f'<circle cx="{cx + dx:.2f}" cy="{cy:.2f}" r="{r}" {st}/>'
    if sym == "position":
        return C(1.6) + P(f"M{cx - 2.4},{cy} H{cx + 2.4} M{cx},{cy - 2.4} V{cy + 2.4}")
    if sym == "circularity":
        return C(1.9)
    if sym == "concentricity":
        return C(2.0) + C(1.0)
    if sym == "cylindricity":
        return C(1.5) + P(f"M{cx - 2.6},{cy + 2.2} L{cx - 0.6},{cy - 2.2} M{cx + 0.6},{cy + 2.2} L{cx + 2.6},{cy - 2.2}")
    if sym == "flatness":
        return P(f"M{cx - 2.6},{cy + 1.2} L{cx - 1.2},{cy - 1.2} L{cx + 2.6},{cy - 1.2} L{cx + 1.2},{cy + 1.2} Z")
    if sym == "straightness":
        return P(f"M{cx - 2.5},{cy} H{cx + 2.5}")
    if sym == "perpendicularity":
        return P(f"M{cx - 2.4},{cy + 2} H{cx + 2.4} M{cx},{cy + 2} V{cy - 2.2}")
    if sym == "parallelism":
        return P(f"M{cx - 2.2},{cy + 2} L{cx - 0.4},{cy - 2} M{cx + 0.4},{cy + 2} L{cx + 2.2},{cy - 2}")
    if sym == "angularity":
        return P(f"M{cx + 2.4},{cy + 2} H{cx - 2.4} L{cx + 2},{cy - 2}")
    if sym == "symmetry":
        return P(f"M{cx - 2.6},{cy} H{cx + 2.6} M{cx - 1.6},{cy - 1.4} H{cx + 1.6} M{cx - 1.6},{cy + 1.4} H{cx + 1.6}")
    if sym == "circular_runout":
        return P(f"M{cx - 1.6},{cy + 2.2} L{cx + 1.6},{cy - 2}") + P(f"M{cx + 0.2},{cy - 1.9} L{cx + 1.6},{cy - 2} L{cx + 1.3},{cy - 0.6}")
    if sym == "total_runout":
        return (P(f"M{cx - 2.6},{cy + 2.2} H{cx + 1.8} M{cx - 2.4},{cy + 2.2} L{cx - 0.8},{cy - 2} M{cx},{cy + 2.2} L{cx + 1.6},{cy - 2}")
                + P(f"M{cx - 1.9},{cy - 1.7} L{cx - 0.8},{cy - 2} L{cx - 0.8},{cy - 0.8}")
                + P(f"M{cx + 0.5},{cy - 1.7} L{cx + 1.6},{cy - 2} L{cx + 1.6},{cy - 0.8}"))
    if sym == "profile_line":
        return P(f"M{cx - 2.4},{cy + 1.4} A2.4,2.4 0 0 1 {cx + 2.4},{cy + 1.4}")
    if sym == "profile_surface":
        return P(f"M{cx - 2.4},{cy + 1.4} A2.4,2.4 0 0 1 {cx + 2.4},{cy + 1.4} Z")
    return f'<text x="{cx}" y="{cy + 1.2}" font-size="3" text-anchor="middle">?</text>'


class _Band:
    """Places callouts in non-overlapping rows (sheet-mm), used for GD&T frames and leader notes."""

    def __init__(self, y0_view: float, step_view: float, min_dx_view: float) -> None:
        self.y0, self.step, self.dx = y0_view, step_view, min_dx_view
        self.rows: list[list[float]] = []

    def place(self, x: float) -> float:
        for i, row in enumerate(self.rows):
            if all(abs(x - r) >= self.dx for r in row):
                row.append(x)
                return self.y0 - i * self.step
        self.rows.append([x])
        return self.y0 - (len(self.rows) - 1) * self.step


# ====================================================================== generators
def shaft_drawing(doc, analysis: dict | None = None, fits: dict | None = None, sheet: str = "A3") -> Drawing:
    """Fully-dimensioned shaft drawing with datums on bearing journals, runout,
    cylindricity, finishes, keyway section and notes."""
    segs = doc.shaft_segments()
    if not segs:
        raise ValueError("document has no shaft feature")
    L = segs[-1]["x1"]
    Dmax = max(s["diameter"] for s in segs)
    W, H = SHEETS[sheet]
    avail = W - 120
    scale = min(avail / L, (H - 120) / (Dmax * 2.6), 4)
    scale = max([s for s in (0.2, 0.25, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5) if s <= scale] or [scale])
    dw = Drawing(title=doc.name, part_no=doc.meta.get("part_no", "ARC-" + doc.name.upper()[:8]),
                 material=doc.material, sheet=sheet, scale_label=f"{scale:g}:1" if scale >= 1 else f"1:{1 / scale:g}")
    ox = (W - L * scale) / 2 - 10
    oy = H / 2 - 5
    v = View("front", (ox, oy), scale, label="FRONT VIEW")
    fits = fits or doc.meta.get("fits", {})
    # profile
    prev = 0.0
    for s in segs:
        r = s["diameter"] / 2
        v.lines += [((s["x0"], r), (s["x1"], r), "visible"), ((s["x0"], -r), (s["x1"], -r), "visible")]
        v.lines.append(((s["x0"], max(prev, r)), (s["x0"], -max(prev, r)), "visible"))
        prev = r
    v.lines.append(((L, prev), (L, -prev), "visible"))
    v.lines.append(((-4, 0), (L + 4, 0), "center"))
    for f in doc.features:
        if f.type == "keyway" and not f.suppressed:
            p = f.params
            v.lines += [((p["x"], p["width"] / 2), (p["x"] + p["length"], p["width"] / 2), "visible"),
                        ((p["x"], -p["width"] / 2), (p["x"] + p["length"], -p["width"] / 2), "visible")]
            v.circles += []
        if f.type == "groove" and not f.suppressed:
            p = f.params
            d = next(s["diameter"] for s in segs if s["x0"] <= p["x"] <= s["x1"])
            for sgn in (1, -1):
                v.lines += [((p["x"] - p["width"] / 2, sgn * d / 2), (p["x"] - p["width"] / 2, sgn * (d / 2 - p["depth"])), "visible"),
                            ((p["x"] + p["width"] / 2, sgn * d / 2), (p["x"] + p["width"] / 2, sgn * (d / 2 - p["depth"])), "visible"),
                            ((p["x"] - p["width"] / 2, sgn * (d / 2 - p["depth"])), (p["x"] + p["width"] / 2, sgn * (d / 2 - p["depth"])), "visible")]
        if f.type == "chamfer" and not f.suppressed:
            c = f.params["size"]
            for xe, s in ((0, segs[0]), (L, segs[-1])):
                r = s["diameter"] / 2
                sg = 1 if xe == 0 else -1
                for sy in (1, -1):
                    v.lines.append(((xe, sy * (r - c)), (xe + sg * c, sy * r), "visible"))
    dw.views["front"] = v
    # dimensions — diameters
    journals = doc.meta.get("bearing_journals", [])
    for i, s in enumerate(segs):
        key = f"S{i + 1}"
        fit = fits.get(key)
        tol = ""
        if fit:
            tol = f"{fit['shaft']} ({fit['shaft_dev_um'][1] / 1000:+.3f}/{fit['shaft_dev_um'][0] / 1000:+.3f})"
        xm = (s["x0"] + s["x1"]) / 2
        dw.add_dim(kind="diameter", p1=(xm, s["diameter"] / 2), p2=(xm, -s["diameter"] / 2), offset=0,
                   text=f"Ø{s['diameter']:g}", tol=tol, critical=bool(fit))
    # lengths — baseline from left end (datum face), staggered
    for i, s in enumerate(segs):
        dw.add_dim(kind="linear_h", p1=(0, Dmax / 2), p2=(s["x1"], Dmax / 2), offset=8 + 7 * i,
                   text=f"{s['x1']:g}")
    band_g = _Band(-(Dmax / 2) - 30 / scale, 9 / scale, 46 / scale)      # GD&T frames below the part
    band_n = _Band(-(Dmax / 2) - 62 / scale, 7 / scale, 60 / scale)      # leader notes further below

    def note(target, text):
        y = band_n.place(target[0])
        dw.add_dim(kind="note", p1=target, p2=(target[0] + 6 / scale, y), text=text)

    def frame(sym, tol, datums, target):
        y = band_g.place(target[0])
        dw.add_gdt(symbol=sym, tol=tol, datums=datums, anchor=(target[0] + 4 / scale, y + 3 / scale), target=target)

    for f in doc.features:
        if f.type == "keyway" and not f.suppressed:
            p = f.params
            dkw = next(s_["diameter"] for s_ in segs if s_["x0"] <= p["x"] + p["length"] / 2 <= s_["x1"])
            dw.add_dim(kind="linear_h", p1=(p["x"], -dkw / 2), p2=(p["x"] + p["length"], -dkw / 2),
                       offset=-7, text=f"{p['length']:g}")
            note((p["x"] + p["length"] * 0.75, -p["width"] / 2), f"KEYWAY {p['width']:g}N9 × {p['depth']:g} DP (DIN 6885)")
        if f.type == "groove" and not f.suppressed:
            p = f.params
            dg = next(s["diameter"] for s in segs if s["x0"] <= p["x"] <= s["x1"])
            note((p["x"], -dg / 2 + p["depth"]), f"GROOVE {p['width']:g}H13 × Ø{dg - 2 * p['depth']:g} (DIN 471)")
        if f.type == "chamfer":
            note((0.3, -segs[0]["diameter"] / 2 + 0.3), f"{f.params['size']:g}×45° BOTH ENDS")
    # datums + GD&T on bearing journals
    letters = ["A", "B"]
    for j, idx in enumerate(journals[:2]):
        s = segs[idx]
        xm = (s["x0"] + s["x1"]) / 2
        dw.datums.append(Datum(letters[j], (xm, -s["diameter"] / 2)))
    datum_ref = ["A-B"] if len(journals) >= 2 else (["A"] if journals else [])
    for idx in journals:
        s = segs[idx]
        xm = (s["x0"] + s["x1"]) / 2
        frame("cylindricity", 0.005 if s["diameter"] <= 30 else 0.008, [], (s["x0"] + 0.25 * s["length"], -s["diameter"] / 2))
        dw.finishes.append(Finish(0.4, (xm, s["diameter"] / 2), process="ground"))
    for i, s in enumerate(segs):
        if i in journals:
            continue
        xm = (s["x0"] + s["x1"]) / 2
        if fits.get(f"S{i + 1}"):
            frame("circular_runout", 0.01, datum_ref, (s["x0"] + 0.3 * s["length"], -s["diameter"] / 2))
            dw.finishes.append(Finish(0.8, (xm, s["diameter"] / 2)))
    for idx in journals:
        nxt = idx + 1 if idx + 1 < len(segs) and segs[idx + 1]["diameter"] > segs[idx]["diameter"] else (
            idx - 1 if idx > 0 and segs[idx - 1]["diameter"] > segs[idx]["diameter"] else None)
        if nxt is not None:
            x = segs[idx]["x1"] if nxt > idx else segs[idx]["x0"]
            frame("total_runout", 0.008, datum_ref, (x, -(segs[idx]["diameter"] + segs[nxt]["diameter"]) / 4))
    # section view of keyway
    kws = [f for f in doc.features if f.type == "keyway" and not f.suppressed]
    if kws:
        p = kws[0].params
        d = next(s["diameter"] for s in segs if s["x0"] <= p["x"] + p["length"] / 2 <= s["x1"])
        sv = View("section", (W - 60, oy - 50), scale, label="SECTION X-X")
        sv.circles.append(((0, 0), d / 2, "visible"))
        hw, t = p["width"] / 2, d / 2 - p["depth"]
        sv.lines += [((-hw, t), (hw, t), "visible"), ((-hw, t), (-hw, math.sqrt(max(d * d / 4 - hw * hw, 0))), "visible"),
                     ((hw, t), (hw, math.sqrt(max(d * d / 4 - hw * hw, 0))), "visible"),
                     ((-d / 2 - 3, 0), (d / 2 + 3, 0), "center"), ((0, -d / 2 - 3), (0, d / 2 + 3), "center")]
        dw.views["section"] = sv
        dw.add_dim(kind="linear_v", p1=(hw, t), p2=(hw, -d / 2), offset=6, text=f"{t + d / 2:g}", view="section",
                   tol="0/-0.2")
        dw.add_gdt(symbol="symmetry", tol=0.02, datums=datum_ref, anchor=(-d / 2 - 4 / scale, d / 2 + 14 / scale),
                   view="section", target=(0, d / 2))
    # notes
    rpm = (analysis or {}).get("inputs", {}).get("rpm") or doc.meta.get("requirements", {}).get("rpm")
    dw.notes = [
        f"MATERIAL: {doc.material.replace('_', ' ')}" + (f" — {doc.meta.get('heat_treatment')}" if doc.meta.get("heat_treatment") else ""),
        f"UNTOLERANCED DIMENSIONS PER {dw.general_tol}. INTERPRET PER {dw.standard}.",
        "REMOVE ALL BURRS AND SHARP EDGES 0.2×45° MAX UNLESS SPECIFIED.",
        "UNDIMENSIONED FILLETS R" + f"{doc.meta.get('fillet_r', 0.8):g}" + " — NO UNDERCUT ON BEARING SHOULDERS.",
        "SURFACE ROUGHNESS Ra 1.6 µm UNLESS SPECIFIED (ISO 1302).",
    ]
    if rpm:
        g = doc.meta.get("balance_grade", 2.5)
        dw.notes.append(f"DYNAMICALLY BALANCE TO ISO 21940-11 G{g:g} AT {int(rpm)} RPM (TWO PLANES).")
    if doc.meta.get("nde"):
        dw.notes.append(doc.meta["nde"])
    return dw


def prismatic_drawing(doc, sheet: str = "A3") -> Drawing:
    """Front/top/right views by projecting B-rep edges (OCC) or bbox+features."""
    W, H = SHEETS[sheet]
    props = doc.properties()
    Lx, Ly, Lz = props["bbox"]
    scale = min((W - 160) / (Lx + Ly + 40), (H - 110) / (Ly + Lz + 40), 4)
    scale = max([s for s in (0.2, 0.25, 0.5, 1, 1.5, 2, 2.5, 3, 4) if s <= scale] or [scale])
    dw = Drawing(title=doc.name, part_no=doc.meta.get("part_no", "ARC-" + doc.name.upper()[:8]), material=doc.material,
                 sheet=sheet, scale_label=f"{scale:g}:1" if scale >= 1 else f"1:{1 / scale:g}")
    top_o = (60 + Lx * scale / 2 + 20, 40 + Ly * scale / 2 + 20)
    front_o = (top_o[0], top_o[1] + (Ly / 2 + Lz + 25) * scale + 10)
    right_o = (top_o[0] + (Lx / 2 + Ly / 2 + 25) * scale + 15, front_o[1])
    views = {"top": View("top", top_o, scale, label="TOP VIEW"), "front": View("front", front_o, scale, label="FRONT VIEW"),
             "right": View("right", right_o, scale, label="RIGHT VIEW")}
    edges = _projected_edges(doc)
    for name, (i, j) in {"top": (0, 1), "front": (0, 2), "right": (1, 2)}.items():
        for poly in edges:
            pts = [(p[i], p[j]) for p in poly]
            for a, b in zip(pts[:-1], pts[1:]):
                if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 1e-6:
                    views[name].lines.append((a, b, "visible"))
    dw.views = views
    dw.add_dim(kind="linear_h", p1=(-Lx / 2, Ly / 2), p2=(Lx / 2, Ly / 2), offset=8, text=f"{Lx:g}", view="top")
    dw.add_dim(kind="linear_v", p1=(Lx / 2, Ly / 2), p2=(Lx / 2, -Ly / 2), offset=8, text=f"{Ly:g}", view="top")
    dw.add_dim(kind="linear_v", p1=(Lx / 2, Lz), p2=(Lx / 2, 0), offset=8, text=f"{Lz:g}", view="front")
    dw.datums += [Datum("A", (0, 0), "front"), Datum("B", (-Lx / 2, 0), "top"), Datum("C", (0, -Ly / 2), "top")]
    dw.add_gdt(symbol="flatness", tol=0.05, datums=[], anchor=(-Lx / 2, -14), view="front")
    holes = [f for f in doc.features if f.type in ("hole", "hole_pattern") and not f.suppressed]
    for f in holes:
        p = f.params
        if f.type == "hole":
            views["top"].circles.append(((p["x"], p["y"]), p["diameter"] / 2, "visible"))
            views["top"].lines += [((p["x"] - p["diameter"] / 2 - 2, p["y"]), (p["x"] + p["diameter"] / 2 + 2, p["y"]), "center"),
                                   ((p["x"], p["y"] - p["diameter"] / 2 - 2), (p["x"], p["y"] + p["diameter"] / 2 + 2), "center")]
            depth = "THRU" if p.get("through") else f"↧{p['depth']:g}"
            dw.add_dim(kind="note", p1=(p["x"] + p["diameter"] / 2 * 0.7, p["y"] + p["diameter"] / 2 * 0.7),
                       p2=(p["x"] + p["diameter"] + 10, p["y"] + p["diameter"] + 10), view="top",
                       text=f"Ø{p['diameter']:g} {p.get('fit', 'H7') if p.get('fit') else ''} {depth}".replace("  ", " "))
            dw.add_gdt(symbol="position", tol=p.get("position_tol", 0.1), datums=["A", "B", "C"],
                       anchor=(p["x"] + p["diameter"] + 10, p["y"] + p["diameter"] + 4), view="top", diameter_zone=True,
                       modifier="Ⓜ")
            dw.add_dim(kind="linear_h", p1=(-Lx / 2, -Ly / 2), p2=(p["x"], -Ly / 2), offset=-14, text=f"{p['x'] + Lx / 2:g}", view="top")
        else:
            n = int(p["count"])
            for k in range(n):
                a = 2 * math.pi * k / n
                views["top"].circles.append(((p["cx"] + p["pcd"] / 2 * math.cos(a), p["cy"] + p["pcd"] / 2 * math.sin(a)),
                                             p["diameter"] / 2, "visible"))
            views["top"].circles.append(((p["cx"], p["cy"]), p["pcd"] / 2, "center"))
            dw.add_dim(kind="note", p1=(p["cx"] + p["pcd"] / 2, p["cy"]), p2=(p["cx"] + p["pcd"] / 2 + 14, p["cy"] + 16),
                       view="top", text=f"{n}× Ø{p['diameter']:g} EQ SP ON PCD Ø{p['pcd']:g}")
            dw.add_gdt(symbol="position", tol=0.15, datums=["A", "B", "C"], anchor=(p["cx"] + p["pcd"] / 2 + 14, p["cy"] + 10),
                       view="top", diameter_zone=True, modifier="Ⓜ")
    dw.notes = [f"MATERIAL: {doc.material.replace('_', ' ')}", f"UNTOLERANCED DIMENSIONS PER {dw.general_tol}.",
                f"DIMENSIONS AND TOLERANCES PER {dw.standard}.", "BREAK SHARP EDGES 0.3 MAX.",
                "SURFACE ROUGHNESS Ra 3.2 µm UNLESS SPECIFIED."]
    return dw


def _projected_edges(doc) -> list[list[tuple[float, float, float]]]:
    shape = doc.shape()
    try:
        out = []
        for e in shape.val().Edges():
            pts = [e.positionAt(t) for t in ([0, 1] if e.geomType() == "LINE" else [i / 24 for i in range(25)])]
            out.append([(p.x, p.y, p.z) for p in pts])
        return out
    except AttributeError:
        v, f = doc.mesh()
        return [[tuple(v[a]), tuple(v[b])] for a, b, _ in f[::7]]
