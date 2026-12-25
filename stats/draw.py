"""Drawing shared by the panels: type set as outlines, in paper, black and red."""
import base64, io
from pathlib import Path
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
PAPER, INK, WHITE, MUTE, GREY, RED, DEEP = "#e9ecef", "#101214", "#f4f6f8", "#98a1ab", "#515961", "#ff4a3d", "#c22a1e"

_file = TTFont(HERE / "anybody.woff2")
_file.flavor = None
_bytes = io.BytesIO()
_file.save(_bytes)
_face = hb.Face(_bytes.getvalue())
_fonts = {}
GRAIN = base64.b64encode((HERE / "grain.png").read_bytes()).decode()


def num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if "." in f"{v:.1f}" else f"{v:.1f}"


class Pen(BasePen):
    """Writes every segment in full, so one letter at two widths can be interpolated."""

    def __init__(self):
        super().__init__(None)
        self.d = ""

    def _add(self, c, *pts):
        self.d += c + " ".join(f"{num(x)} {num(y)}" for x, y in pts)

    def _moveTo(self, p):
        self._add("M", p)

    def _lineTo(self, p):
        self._add("L", p)

    def _qCurveToOne(self, a, b):
        self._add("Q", a, b)

    def _curveToOne(self, a, b, c):
        self._add("C", a, b, c)

    def _closePath(self):
        self.d += "Z"


def font(wdth, wght):
    key = round(wdth, 2), wght
    if key not in _fonts:
        _fonts[key] = hb.Font(_face)
        _fonts[key].set_variations({"wdth": key[0], "wght": wght})
    return _fonts[key]


def shape(s, wdth, wght):
    buf = hb.Buffer()
    buf.add_str(s)
    buf.guess_segment_properties()
    hb.shape(font(wdth, wght), buf, {"kern": True, "liga": False})
    return [(i.codepoint, p.x_advance, p.x_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def outline(s, x, y, size, wdth, wght):
    """Path data and bounds for one kerned line of text."""
    f, k, pen, box, cx = font(wdth, wght), size / _face.upem, Pen(), BoundsPen(None), 0
    for gid, advance, offset in shape(s, wdth, wght):
        t = (k, 0, 0, -k, x + (cx + offset) * k, y)
        f.draw_glyph_with_pen(gid, TransformPen(pen, t))
        f.draw_glyph_with_pen(gid, TransformPen(box, t))
        cx += advance
    return pen.d, box.bounds


def text(s, x, y, size, fill, wdth, wght, anchor="start"):
    """Returns the SVG and the x where the text ends."""
    _, b = outline(s, 0, 0, size, wdth, wght)
    w = b[2] - b[0]
    d, b = outline(s, x - b[0] - {"start": 0, "middle": w / 2, "end": w}[anchor], y, size, wdth, wght)
    return f'<path d="{d}" fill="{fill}"/>', b[2]


def width(s, size, wdth, wght):
    _, b = outline(s, 0, 0, size, wdth, wght)
    return b[2] - b[0]


def fitted(s, x, y, size, measure, want, wght=900):
    """One path per letter, each at its own width, the line exactly `measure` long."""
    k, kern = size / _face.upem, [a - font(100, wght).get_glyph_h_advance(g) for g, a, _ in shape(s, 100, wght)]
    gids = [g for g, _, _ in shape(s, 100, wght)]
    at = lambda shift: [min(150, max(50, shift + w)) for w in want]
    length = lambda ws: sum(font(w, wght).get_glyph_h_advance(g) + q for g, w, q in zip(gids, ws, kern)) * k
    lo, hi = -120, 150
    for _ in range(18):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if length(at(mid)) < measure else (lo, mid)
    out, cx = [], x
    for g, w, q in zip(gids, at(lo), kern):
        f, pen = font(w, wght), Pen()
        f.draw_glyph_with_pen(g, TransformPen(pen, (k, 0, 0, -k, cx, y)))
        out.append(pen.d)
        cx += (f.get_glyph_h_advance(g) + q) * k
    return out


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" {extra}/>'


def svg(w, h, title, ground, body, css=""):
    """A panel with grain printed into it. Motion stops for people who ask for less of it."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f"<title>{title}</title>"
            + (f"<style>{css}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>" if css else "")
            + f'<defs><pattern id="grain" width="100" height="100" patternUnits="userSpaceOnUse">'
              f'<image width="100" height="100" href="data:image/png;base64,{GRAIN}"/></pattern></defs>'
            + rect(-4, -4, w + 8, h + 8, ground) + body
            + rect(-4, -4, w + 8, h + 8, "url(#grain)", f'opacity="{.8 if ground == PAPER else .38}"') + "</svg>\n")
