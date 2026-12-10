"""Draws the profile header: an animated pixel-art forest clearing with a cabin,
a lake, a dock with someone fishing and a wooden sign, plus signpost buttons.

    python scripts/scene.py        (needs Pillow)

Everything is painted as palette indices on a small logical canvas and scaled
up with nearest neighbour, so the output only ever contains the colours of the
palette below. Sprites are small pixel maps (string grids with a colour key);
bigger things (tree canopies, the cabin, the sign) are assembled from them.
Light comes from the top left, so shadows fall to the bottom right.
"""
import math
from pathlib import Path

from PIL import Image

W, H, SCALE = 320, 160, 3          # logical canvas, scaled up for the GIF
FRAMES, MS = 96, 100               # one loop: 96 frames of 100 ms
CYCLE = 48                         # short repeating motions (smoke, swell) fit the loop twice
BUTTON_SCALE = 4
OUT = Path(__file__).resolve().parent.parent / "assets"
T = 255                            # "transparent" inside sprites
TAU = 2 * math.pi

# --- Palette -----------------------------------------------------------------
# Each ramp runs dark to light and shifts hue on the way: shadows lean blue or
# purple, highlights lean yellow. Shading something means stepping along its ramp.
RAMPS = {
    "ink": ["#16121f"],
    "gr": ["#17373a", "#1f5142", "#2f7044", "#4a8f45", "#6aad47", "#8fc64e", "#bfe066"],  # grass
    "lf": ["#0f2630", "#153c3a", "#1c5541", "#267347", "#3c964b", "#6dba52", "#a6d965"],  # broadleaf
    "lm": ["#142f2e", "#20492f", "#346b30", "#528c35", "#7cae40", "#a8c94f", "#d3e37c"],  # lime leaf
    "pn": ["#0c2030", "#12343f", "#194b4b", "#256856", "#3d8a63", "#6aaf74"],             # pine
    "pk": ["#3b1f3f", "#6d2f55", "#a8456d", "#dd6f8f", "#f4a3b4", "#fbd3d0", "#fff0e8"],  # blossom
    "wd": ["#2a1a2c", "#4a2b36", "#6f4039", "#955b3d", "#ba7d49", "#d9a366", "#f0cd95"],  # wood
    "dt": ["#5f4238", "#86634a", "#ad865a", "#cda873", "#e6cd98"],                        # dirt, sand
    "st": ["#2b2d42", "#484d63", "#6f778a", "#9aa3ab", "#c9cec6", "#eef0e2"],             # stone
    "wt": ["#1b2c62", "#1e4686", "#226aa8", "#2e8fc0", "#55b6cf", "#93dcd9", "#d7f6ea"],  # water
    "rl": ["#17425a", "#1d5a60", "#2c7867"],                                              # leaves in water
    "rp": ["#4f5693", "#756ea6", "#9a8ab8"],                                              # blossom in water
    "rf": ["#45203b", "#742c41", "#a53f42", "#cd6047", "#e88d5c"],                        # roof, reds
    "ye": ["#c77b30", "#f0b541", "#ffe27d", "#fff7c8"],                                   # warm light
    "pu": ["#544592", "#8a7ad2", "#c3b6f0"],                                              # violets
    "sk": ["#e9ad85"],                                                                    # skin
    "sm": ["#aab4c8", "#d3dae4", "#f4f6f4"],                                              # smoke
}
PAL, C, R = [], {}, {}
DARK, LIGHT = list(range(256)), list(range(256))   # one step down or up a ramp
for _name, _ramp in RAMPS.items():
    R[_name] = []
    for _i, _hex in enumerate(_ramp):
        _n = len(PAL)
        C[f"{_name}{_i}"] = _n
        R[_name].append(_n)
        if _i:
            DARK[_n], LIGHT[_n - 1] = _n - 1, _n
        PAL.append(tuple(int(_hex[j:j + 2], 16) for j in (1, 3, 5)))
INK = C["ink0"]
DARK2 = [DARK[DARK[i]] for i in range(256)]
SHADE = [None, DARK, DARK2, [DARK[c] for c in DARK2]]


def nearest(rgb, names):
    return min((C[n] for n in names), key=lambda i: sum((a - b) ** 2 for a, b in zip(PAL[i], rgb)))


# What a colour looks like mirrored in the lake: half itself, half deep water.
REFLECT = [nearest([(a + b) / 2 for a, b in zip(rgb, PAL[C["wt1"]])],
                   ("rp0", "rp1", "rp2") if i in R["pk"][2:] else ("wt0", "wt1", "wt2", "rl0", "rl1", "rl2"))
           for i, rgb in enumerate(PAL)] + [0] * (256 - len(PAL))


def K(spec):
    """'o:ink0 d:wd1' -> {'o': index, 'd': index}"""
    return {k: C[v] for k, v in (p.split(":") for p in spec.split())}


# --- Small helpers -----------------------------------------------------------
def hsh(*vals):
    """Deterministic pseudo random number in 0..1 from integers."""
    n = 0x9E3779B9
    for v in vals:
        n = ((n ^ (int(v) & 0xFFFFFFFF)) * 0x85EBCA6B) & 0xFFFFFFFF
        n ^= n >> 13
    n = (n * 0xC2B2AE35) & 0xFFFFFFFF
    return (n ^ (n >> 16)) / 4294967296.0


def vnoise(x, y, seed=0):
    xi, yi = math.floor(x), math.floor(y)
    fx, fy = x - xi, y - yi
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = hsh(xi, yi, seed), hsh(xi + 1, yi, seed)
    c, d = hsh(xi, yi + 1, seed), hsh(xi + 1, yi + 1, seed)
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy


def fbm(x, y, seed=0):
    return (vnoise(x, y, seed) * 2 + vnoise(x * 2.1, y * 2.1, seed + 1)) / 3


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Sprite:
    """A grid of palette indices with an anchor point. The canvas is one too."""

    def __init__(self, w, h, ax=0, ay=0, fill=T):
        self.w, self.h, self.ax, self.ay = w, h, ax, ay
        self.px = bytearray([fill]) * (w * h)

    def get(self, x, y):
        return self.px[y * self.w + x] if 0 <= x < self.w and 0 <= y < self.h else T

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y * self.w + x] = c

    def copy(self):
        s = Sprite(self.w, self.h, self.ax, self.ay)
        s.px[:] = self.px
        return s

    def blit(self, src, x, y, lut=None):
        """Draw src with its anchor at (x, y), optionally through a colour table."""
        x0, y0 = x - src.ax, y - src.ay
        w, px, spx = self.w, self.px, src.px
        for sy in range(max(0, -y0), min(src.h, self.h - y0)):
            row, drow = sy * src.w, (y0 + sy) * w + x0
            for sx in range(max(0, -x0), min(src.w, w - x0)):
                c = spx[row + sx]
                if c != T:
                    px[drow + sx] = lut[c] if lut else c

    def flip(self):
        s = Sprite(self.w, self.h, self.w - 1 - self.ax, self.ay)
        for y in range(self.h):
            s.px[y * self.w:(y + 1) * self.w] = self.px[y * self.w:(y + 1) * self.w][::-1]
        return s

    def lean(self, rows):
        """Copy with the top rows pushed one pixel right: a tiny sway."""
        s = Sprite(self.w + 1, self.h, self.ax, self.ay)
        for y in range(self.h):
            for x in range(self.w):
                c = self.px[y * self.w + x]
                if c != T:
                    s.px[y * s.w + x + (1 if y < rows else 0)] = c
        return s

    def outlined(self, c):
        s = Sprite(self.w + 2, self.h + 2, self.ax + 1, self.ay + 1)
        for y in range(s.h):
            for x in range(s.w):
                own = self.get(x - 1, y - 1)
                if own != T:
                    s.px[y * s.w + x] = own
                elif any(self.get(x - 1 + dx, y - 1 + dy) != T for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    s.px[y * s.w + x] = c
        return s


def art(text, key, anchor="bc"):
    """Build a sprite from a string grid. '.' is transparent."""
    rows = text.split()
    w, h = max(map(len, rows)), len(rows)
    s = Sprite(w, h)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != ".":
                s.px[y * w + x] = key[ch]
    s.ax, s.ay = {"bc": (w // 2, h - 1), "tl": (0, 0), "c": (w // 2, h // 2)}[anchor]
    return s


# --- Pixel fonts -------------------------------------------------------------
SMALL = {k: v.split("/") for k, v in {   # 5x7, used for the website and buttons
    "A": ".###./#...#/#...#/#####/#...#/#...#/#...#", "B": "####./#...#/#...#/####./#...#/#...#/####.",
    "C": ".###./#...#/#..../#..../#..../#...#/.###.", "D": "####./#...#/#...#/#...#/#...#/#...#/####.",
    "E": "#####/#..../#..../####./#..../#..../#####", "F": "#####/#..../#..../####./#..../#..../#....",
    "G": ".###./#...#/#..../#.###/#...#/#...#/.###.", "H": "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    "I": "###/.#./.#./.#./.#./.#./###", "J": "..###/...#./...#./...#./...#./#..#./.##..",
    "K": "#...#/#..#./#.#../##.../#.#../#..#./#...#", "L": "#..../#..../#..../#..../#..../#..../#####",
    "M": "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#", "N": "#...#/##..#/##..#/#.#.#/#..##/#..##/#...#",
    "O": ".###./#...#/#...#/#...#/#...#/#...#/.###.", "P": "####./#...#/#...#/####./#..../#..../#....",
    "Q": ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#", "R": "####./#...#/#...#/####./#.#../#..#./#...#",
    "S": ".####/#..../#..../.###./....#/....#/####.", "T": "#####/..#../..#../..#../..#../..#../..#..",
    "U": "#...#/#...#/#...#/#...#/#...#/#...#/.###.", "V": "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    "W": "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#", "X": "#...#/#...#/.#.#./..#../.#.#./#...#/#...#",
    "Y": "#...#/#...#/.#.#./..#../..#../..#../..#..", "Z": "#####/....#/...#./..#../.#.../#..../#####",
    "-": ".../.../.../###/.../.../...", ".": "..../..../..../..../..../.##./.##.", " ": "../../../../../../..",
}.items()}
BIG = {k: v.split("/") for k, v in {     # 7x9 with two pixel strokes, for the name
    "A": "..###../.#####./###.###/##...##/##...##/#######/#######/##...##/##...##",
    "L": "##...../##...../##...../##...../##...../##...../##...../#######/#######",
    "F": "#######/#######/##...../##...../######./######./##...../##...../##.....",
    "O": ".#####./#######/##...##/##...##/##...##/##...##/##...##/#######/.#####.",
    "N": "##...##/###..##/###..##/####.##/##.####/##..###/##..###/##...##/##...##",
    "S": ".#####./#######/##...##/###..../.#####./....###/##...##/#######/.#####.",
    "K": "##...##/##..###/##.###./#####../####.../#####../##.###./##..###/##...##",
    "I": "####/####/.##./.##./.##./.##./.##./####/####",
    "M": "##...##/###.###/#######/#######/##.#.##/##.#.##/##...##/##...##/##...##",
    " ": "..././././././././...",
}.items()}


def text_width(s, font):
    return sum(len(font[ch][0]) + 1 for ch in s) - 1


def draw_text(dst, s, x, y, font, colour):
    for ch in s:
        for j, row in enumerate(font[ch]):
            for i, bit in enumerate(row):
                if bit == "#":
                    dst.put(x + i, y + j, colour)
        x += len(font[ch][0]) + 1


# --- Sprites: foliage --------------------------------------------------------
# Leaf clumps are tone maps (1 dark .. 5 highlight) rather than colours, so one
# set of clumps can be recoloured for every species and shaded per position.
TONES = {str(i): i for i in range(1, 6)}
CLUMPS = {
    "B": art("""
        ....45544....
        ..455554444..
        .45554444433.
        4555444433333
        5544443333322
        4444333332222
        .433333222221
        .33332222211.
        ..322.2211.1.
        ...2...11....""", TONES, "c"),
    "M": art("""
        ...4554...
        .45554443.
        4554444333
        5544433322
        4443333222
        .333222221
        ..3222211.
        ...2..11..""", TONES, "c"),
    "S": art("""
        ..4554..
        .4554433
        45443332
        44333222
        .3322221
        ..22.11.""", TONES, "c"),
    "T": art("""
        .454.
        45433
        43322
        .321.""", TONES, "c"),
    # second cut of each size, so neighbouring clumps are not carbon copies
    "B2": art("""
        ...4554455...
        .45555444444.
        4555444443333
        5544444333333
        4444433333222
        4443333332222
        .33333322222.
        .33322222211.
        ..22221.211..
        ....2....1...""", TONES, "c"),
    "M2": art("""
        ..45544...
        .455544433
        4554444333
        5444433332
        .444333222
        .333322221
        ..222221..
        ...1.21...""", TONES, "c"),
    "S2": art("""
        .4554...
        45544433
        54443332
        .4333222
        .3322221
        ...2211.""", TONES, "c"),
}
# Canopies: where each clump sits, relative to the canopy centre.
LAYOUTS = {
    "oak": [(-2, -12, "M"), (7, -10, "S"),
            (-10, -8, "M"), (1, -7, "B"), (11, -5, "M"),
            (-14, -2, "M"), (-5, -2, "B"), (6, -1, "B"), (15, 1, "S"),
            (-11, 4, "B"), (0, 4, "B"), (11, 5, "M"),
            (-7, 9, "M"), (2, 10, "M"), (10, 10, "S")],
    "elm": [(-1, -9, "M"), (-7, -5, "M"), (4, -5, "M"), (-9, 0, "M"), (0, 0, "B"),
            (9, 1, "S"), (-5, 5, "M"), (4, 6, "M")],
    "blossom": [(1, -9, "M"), (-6, -6, "M"), (7, -5, "S"), (-10, -1, "S"), (-1, -1, "B"),
                (9, 0, "M"), (-6, 4, "M"), (3, 5, "M"), (11, 5, "T")],
    "bush": [(-6, -1, "S"), (1, -3, "M"), (8, 0, "S"), (0, 2, "S")],
    "shrub": [(-3, 0, "S"), (3, 1, "S")],
}
LAYOUTS["oak2"] = [(-x, y, n) for x, y, n in LAYOUTS["oak"]]
LAYOUTS["elm2"] = [(-x, y, n) for x, y, n in LAYOUTS["elm"]]
LAYOUTS["oak3"] = [(-4, -11, "M"), (5, -11, "M"),
                   (-12, -6, "M"), (-3, -6, "B"), (8, -6, "B"), (16, -3, "S"),
                   (-16, -1, "S"), (-8, -1, "B"), (3, 0, "B"), (12, 1, "M"),
                   (-12, 5, "M"), (-3, 6, "B"), (7, 6, "M"), (14, 7, "S"),
                   (-6, 10, "S"), (3, 11, "M")]
TRUNKS = {
    "big": art("""
        ...odmmddo..
        ...odmmddo..
        ...olmmddo..
        ...ollmmdo..
        ...ohlmmdo..
        ...ollmddo..
        ...ohlmmdo..
        ...ollmmdo..
        ...ohlmmddo.
        ..ohllmmddo.
        .ohllmmmmddo
        ohlloolmoddo
        .oo..ooo.oo.""", K("o:wd0 d:wd1 m:wd2 l:wd3 h:wd4")),
    "small": art("""
        ..odmdo.
        ..olmdo.
        ..olmdo.
        ..ohmdo.
        ..olmdo.
        ..ohmdo.
        .ohlmddo
        ohlomddo
        .oo.ooo.""", K("o:wd0 d:wd1 m:wd2 l:wd3 h:wd4")),
    "pine": art("""
        .odmo.
        .olmo.
        .olmo.
        ohlmdo
        .oooo.""", K("o:wd0 d:wd1 m:wd2 l:wd3 h:wd4")),
}
TREE_KINDS = {   # layout, leaf ramp, trunk, height of the canopy centre above the roots
    "oak": ("oak", "lf", "big", 23),
    "oak2": ("oak2", "lf", "big", 23),
    "oak3": ("oak3", "lf", "big", 22),
    "elm": ("elm", "lm", "small", 17),
    "elm2": ("elm2", "lm", "small", 17),
    "blossom": ("blossom", "pk", "small", 17),
    "bush": ("bush", "lf", None, 5),
    "shrub": ("shrub", "lm", None, 3),
    "rose": ("bush", "lf", None, 5),
    "berry": ("shrub", "lf", None, 3),
}
BLOOMS = {"rose": ("pk4", "pk5"), "berry": ("rf3", "rf4")}   # dots of colour scattered over a bush
BUSHES = [k for k, v in TREE_KINDS.items() if v[2] is None]


def build_canopy(layout, ramp, sway=0):
    """Stack leaf clumps top to bottom so the lower ones overlap the upper ones."""
    pad = 3
    x0 = min(x - CLUMPS[n].w // 2 for x, y, n in layout) - pad
    y0 = min(y - CLUMPS[n].h // 2 for x, y, n in layout) - pad
    w = max(x + CLUMPS[n].w // 2 for x, y, n in layout) + pad + 2 - x0
    h = max(y + CLUMPS[n].h // 2 for x, y, n in layout) + pad + 1 - y0
    rx = max(abs(x) for x, y, n in layout) + 5.0
    ys = [y for x, y, n in layout]
    ry = max(abs(y) for y in ys) + 4.0
    tone = [0] * (w * h)
    for cx, cy, name in sorted(layout, key=lambda c: (c[1], c[0])):
        st = CLUMPS.get(name + "2", CLUMPS[name]) if (cx + cy) % 3 == 0 else CLUMPS[name]
        rel = (cy - min(ys)) / max(1, max(ys) - min(ys))
        push = 1 if (sway >= 1 and rel < 0.4) or (sway >= 2 and rel < 0.75) else 0
        off = round(-(cx / rx * 0.75 + cy / ry * 0.95) * 1.2)   # lit top left, dark bottom right
        left, top = cx - st.w // 2 - x0 + push, cy - st.h // 2 - y0
        for sy in range(st.h):
            for sx in range(st.w):
                t = st.px[sy * st.w + sx]
                if t == T:
                    continue
                i = (top + sy) * w + left + sx
                if (sy == 0 or st.px[(sy - 1) * st.w + sx] == T) and tone[i - w] > 1:
                    tone[i - w] -= 1                      # crevice above this clump
                tone[i] = clamp(t + off, 1, 6)
    s = Sprite(w, h, -x0, -y0)
    for i, t in enumerate(tone):
        if t:
            s.px[i] = ramp[t]
    return s.outlined(ramp[0])


def build_tree(kind, sway=0):
    layout, ramp, trunk, lift = TREE_KINDS[kind]
    can = build_canopy(LAYOUTS[layout], R[ramp], sway)
    s = Sprite(can.w + 6, lift + can.ay + 3, can.w // 2 + 3, lift + can.ay + 1)
    if trunk:
        s.blit(TRUNKS[trunk], s.ax, s.ay)
    s.blit(can, s.ax, s.ay - lift)
    for n in range(40 if kind in BLOOMS else 0):
        x, y = 3 + int(hsh(n, 97) * (s.w - 6)), 2 + int(hsh(n, 98) * (s.h - 5))
        if (x + y * 2) % 4 == 0 and s.get(x, y) in R[ramp][3:] and s.get(x + 1, y) in R[ramp][2:]:
            s.put(x, y, C[BLOOMS[kind][1]])
            s.put(x + 1, y, C[BLOOMS[kind][0]])
            s.put(x, y + 1, C[BLOOMS[kind][0]])
    if trunk:   # the canopy shades the top of the trunk
        for x in range(s.w):
            depth = 0
            for y in range(s.h):
                c = s.px[y * s.w + x]
                if c in R[ramp]:
                    depth = 4
                elif depth and c in R["wd"][1:]:
                    s.px[y * s.w + x] = DARK[c] if depth < 3 else DARK2[c]
                    depth -= 1
    return s


def build_pine(tiers, sway=0):
    """Tiered conifer: stacked skirts, each lit from the left with a toothed, sunlit hem."""
    ramp = R["pn"]
    spec = [(0, 5, 9), (2, 8, 9), (3, 10, 9), (4, 12, 10), (5, 14, 10)][:tiers]   # top and hem half width, height
    tops, y = [], 2
    for a, b, th in spec:
        tops.append(y)
        y += th - 2
    w, h = spec[-1][1] * 2 + 7, y + 6
    cx = w // 2
    tone = [0] * (w * h)
    for k in range(tiers - 1, -1, -1):          # bottom skirt first, upper ones overlap
        a, b, th = spec[k]
        push = 1 if (sway >= 1 and k == 0) or (sway >= 2 and k <= 1) else 0
        for r in range(th):
            hw = round(a + (b - a) * r / (th - 1.0))
            for dx in range(-hw, hw + 1):
                if r == th - 1 and (hw - abs(dx)) % 3:
                    continue                     # teeth along the hem
                u = dx / (hw + 0.5)
                t = 4 if u < -0.3 else 3 if u < 0.2 else 2 if u < 0.62 else 1
                if r >= th - 2 and u < 0.1:
                    t += 1                       # the hem catches the light
                elif 1 < r < th - 3 and (dx - r) % 5 == 0 and r % 3 == 1 and t > 1:
                    t -= 1                       # gaps between boughs
                tone[(tops[k] + r) * w + cx + dx + push] = t
        if k:                                    # shadow cast on this skirt by the one above
            hem = tops[k - 1] + spec[k - 1][2] - 1
            for dx in range(-spec[k - 1][1] - 1, spec[k - 1][1] + 3):
                for d in (0, 1, 2):
                    i = (hem + d) * w + cx + dx
                    below_tooth = tone[i - w] and d == 0 and (spec[k - 1][1] - abs(dx)) % 3 == 0
                    if tone[i] and not below_tooth:
                        tone[i] = 1 if d < 2 else max(1, tone[i] - 1)
    s = Sprite(w, h, cx, h - 1)
    s.blit(TRUNKS["pine"], cx, h - 1)
    for i, t in enumerate(tone):
        if t:
            s.px[i] = ramp[t]
    for i in range(w, w * h - w):                # outline only the foliage
        if s.px[i] == T and (tone[i - 1] or tone[i + 1] or tone[i - w] or tone[i + w]):
            s.px[i] = ramp[0]
    return s


# --- Sprites: props ----------------------------------------------------------
STONE = K("o:st0 d:st1 m:st2 l:st3 h:st4 w:st5 g:lf4 G:lf5")
ROCKS = [
    art("""
        ...oooo....
        ..ohhhlo...
        .ohwhllmoo.
        .ohllllmmdo
        ohlllmmmddo
        olmmmmmdddo
        .odddddddo.
        ..ooooooo..""", STONE),
    art("""
        ..ooo..
        .ohhlo.
        ohllmdo
        olmmddo
        .ooooo.""", STONE),
    art("""
        .oooo..
        oGGhlo.
        ogGlmdo
        olmmddo
        .ooooo.""", STONE),
    art("""
        .hl.
        hlmd
        .dd.""", STONE),
]
FLOWERS = {
    "daisy": art(".w. wyw .w. .s.", K("w:st5 y:ye1 s:gr2")),
    "tulip": art(".P. pPp .p. .s.", K("P:pk5 p:pk3 s:gr2")),
    "bell": art("uU Uu .s", K("u:pu1 U:pu2 s:gr2")),
    "butter": art("yY .s", K("y:ye1 Y:ye2 s:gr2")),
    "poppy": art(".r. rRr .s.", K("r:rf3 R:rf4 s:gr2")),
}
MUSHROOM = art("""
    .RRr.
    RwRrr
    rrrwr
    .dcd.
    ..c..""", K("R:rf3 r:rf2 w:st5 d:rf0 c:st4"))
GRASS = K("h:gr6 l:gr5 m:gr3 d:gr2")
TUFTS = [
    art("""
        l...l
        .l.l.
        .lml.
        ..d..""", GRASS),
    art("""
        .l.
        l.l
        .m.""", GRASS),
    art("""
        ..h....
        h.l..l.
        l.lm.l.
        .mldlm.""", GRASS),
]
TALL_GRASS = art("""
    ..h.....h..
    h.l..h..l.h
    l.lm.l.ml.l
    lmlm.lmml.l
    mlmmlmmlmlm
    mmmdmmdmmmm
    .ddd.ddd.d.""", GRASS)
REEDS = art("""
    ..b......
    ..b...b..
    ..B...b..
    ..s...B..
    ..s.l.s..
    l.s.l.s.l
    l.sl..s.l
    .lsl..sl.
    .lsl.lsl.
    ..s...s..""", K("b:wd2 B:wd1 s:gr3 l:gr4"))
LILY = [
    art("""
        ..ooooo..
        .oLLlllo.
        oLLlll.lo
        ollllllmo
        .ommmmmo.
        ..ooooo..""", K("o:rl0 l:gr4 L:gr5 m:gr3"), "c"),
    art("""
        .oooo.
        oLlllo
        ollmo.
        .ooo..""", K("o:rl0 l:gr4 L:gr5 m:gr3"), "c"),
]
LILY_FLOWER = art(".P. PwP .p.", K("P:pk5 w:pk6 p:pk3"), "c")
STUMP = art("""
    ..ooooooo..
    .ohhhhhhlo.
    ohhllllhhlo
    ohlhmmhlhlo
    olhhllhhllo
    omllllllmdo
    omdmlmdmddo
    omdmlmdmddo
    oomdmlmddoo
    .oo.ooo.oo.""", K("o:wd0 d:wd1 m:wd2 l:wd4 h:wd5"))
WOODPILE = art("""
    ....oooo.oooo....
    ...ohhhlohhhlo...
    ...ohmmlohmmlo...
    ...ollldollldo...
    .oooooooooooooo..
    ohhhlohhhlohhhlo.
    ohmmlohmmlohmmlo.
    ollldollldollldo.
    .oooo.oooo.oooo..""", K("o:wd0 d:wd2 m:wd3 l:wd4 h:wd6"))
BARREL = art("""
    .ooooo.
    ohhhhlo
    olmmmdo
    obbbbbo
    ohlmmdo
    ohlmmdo
    obbbbbo
    olmmddo
    .ooooo.""", K("o:wd0 d:wd1 m:wd3 l:wd4 h:wd5 b:st2"))
BUCKET = art("""
    ooooo
    owWmo
    olmdo
    olmdo
    .ooo.""", K("o:st0 d:st1 m:st2 l:st4 w:wt5 W:wt4"))
STEP_STONE = art("""
    .hhhh.
    hllllm
    lllmmd
    .dddd.""", K("h:st4 l:st3 m:st2 d:st1"))
CROPS = [   # one kind per row of the vegetable patch, far row first
    art("""
        .s..
        lsl.
        rsLl
        lslr
        .sl.
        lsr.
        .s..""", K("s:wd4 l:lf4 L:lf5 r:rf3")),
    art("""
        .lLl.
        lLLml
        lmmmd
        .ddd.""", K("l:lm4 L:lm5 m:lm3 d:lm1")),
    art("""
        l.l
        .L.
        lml
        .c.""", K("l:gr5 L:gr6 m:gr3 c:ye0")),
    art("""
        ..g..
        .oOo.
        oOYoO
        .ooo.""", K("g:lf4 o:ye0 O:ye1 Y:ye2")),
]
FERN = art("""
    ...l.....
    .l.ll..l.
    .ll.l.ll.
    l.lmlml.l
    .lmmdmml.
    ..mdddm..""", K("l:lf5 m:lf3 d:lf1"))

# --- Sprites: cabin parts ----------------------------------------------------
DOOR = art("""
    ooooooooooooo
    oFFFFFFFFFFFo
    oFhbbbbbbbsFo
    oFhbsssssbsFo
    oFhbsyYYsbsFo
    oFhbsyyysbsFo
    oFhbsssssbsFo
    oFhbbbbbbbsFo
    oFhbsssssbsFo
    oFhbsbbbbhsFo
    oFhbsbbbbhkFo
    oFhbsbbbbhsFo
    oFhbsbbbbhsFo
    oFhbshhhhhsFo
    oFhbbbbbbbsFo
    oFhbbbbbbbsFo
    oFsssssssssFo""", K("o:ink0 F:wd5 h:pn5 b:pn4 s:pn2 y:ye2 Y:ye3 k:ye1"), "tl")
WINDOW = art("""
    .ooooooooooo.
    .oCCCCCCCCCo.
    .oCYYymyyyCo.
    .oCYyymyyyCo.
    .oCyyymyyqCo.
    .oCmmmmmmmCo.
    .oCyyymyyqCo.
    .oCyyqmyqqCo.
    .oCGpGGyGpCo.
    oSSSSSSSSSSSo
    oBBBBBBBBBBBo
    .ooooooooooo.""", K("o:ink0 C:wd6 Y:ye3 y:ye2 q:ye1 m:wd3 S:wd5 B:wd3 G:gr4 p:pk4"), "tl")
LANTERN = art("""
    ooo.
    .o..
    ooo.
    oYo.
    oyo.
    ooo.""", K("o:ink0 Y:ye3 y:ye1"), "tl")
MOSS = art("""
    .lL.
    mlll""", K("l:lf4 L:lf5 m:lf3"), "tl")

# --- Sprites: creatures ------------------------------------------------------
FISHER = art("""
    ...oooo....
    ..ohhhho...
    ..oRRRRo...
    obbbbbbbbo.
    .ookssso...
    ..okssEo...
    ..oksss.o..
    .occccaao..
    .oCcccssw..
    .oppppppo..
    .oPPPPppo..
    ..oooooppo.
    ......oppo.
    ......oBBo.
    .......oo..""", K("o:ink0 h:ye2 R:rf2 b:ye1 k:wd1 s:sk0 E:ink0 c:wt2 C:wt1 a:wt3 w:wd3 p:st2 P:st1 B:wd2"), "tl")
BIRD_SIT = art("""
    .BBB..
    kBeBB.
    .cBBBB
    .ccBBt
    ..f.f.""", K("B:ye1 e:ink0 k:rf3 c:ye2 t:ye0 f:wd1"))
CAT = [art(a, K("o:ink0 O:ye1 d:ye0 e:ink0 W:st5")) for a in ("""
    .....o.o.
    ....oOoOo
    ....oOOeo
    .o.oOOOOo
    oOodOOOo.
    odOdOOWo.
    .oodOOWo.
    ..ooooo..""", """
    .....o.o.
    ....oOoOo
    ....oOOeo
    ...oOOOOo
    oo.odOOo.
    oOOdOOWo.
    .oodOOWo.
    ..ooooo..""")]
BIRD_FLY = [art(a, K("w:st5 g:st3 b:st1"), "c") for a in (   # wings up, level, down
    "w.....w .gw.wg. ..wbw..",
    "....... gwwbwwg .......",
    "....... ..wbw.. gw...wg",
)]
FISH = [   # rising, level, diving
    art("""
        ...oe
        ..oOs
        .oOs.
        toO..
        tt...""", K("o:rf3 O:ye1 s:ye2 e:ink0 t:rf2"), "c"),
    art("""
        t..ooo.
        ttoOOOe
        t..sss.""", K("o:rf3 O:ye1 s:ye2 e:ink0 t:rf2"), "c"),
    art("""
        tt...
        toO..
        .oOs.
        ..oOs
        ...oe""", K("o:rf3 O:ye1 s:ye2 e:ink0 t:rf2"), "c"),
]
SMOKE = [art(a, K("H:sm2 M:sm1 m:sm0"), "c") for a in (   # a puff from birth to wisp
    ".H. HHM .M.",
    ".HH.. HHHM. HHMMm .MMm.",
    "..HHH.. .HHHHM. HHHHMMm HHMMMMm .MMMmm. ..mm...",
    "..HHH.HH. .HHHHHHMM HHHHMMMMm HHMMMMMmm .HMMMmmm. ..MMmm.m. ...m.....",
    "..HH..H.. .HH.HM.M. H.HMM.Mm. .HM.MMm.m ..MM.m.m. .m..m....",
    "..H...M.. .H..M.... ...M..m.. .M...m...",
    ".H..... ....M.. .m.....",
)]
SMOKE_AGES = (0.08, 0.2, 0.38, 0.56, 0.74, 0.9)      # when a puff moves on to its next shape


# --- Built sprites: cabin, dock, sign ----------------------------------------
def build_cabin():
    """Log cabin seen from the front: shingled roof, stone chimney and base."""
    s = Sprite(68, 68, 0, 64)
    rf, wd, st = R["rf"], R["wd"], R["st"]
    ridge, eave, wall0, wall1, left, right = 12, 37, 40, 59, 6, 61

    def roof_x(y):
        k = round(4 * (y - ridge) / (eave - ridge))
        return left - k, right + k

    for y in range(ridge, eave + 1):                       # roof
        x0, x1 = roof_x(y)
        row, ly = divmod(y - ridge - 2, 4)
        for x in range(x0, x1 + 1):
            if y < ridge + 2:
                c = rf[4] if y == ridge else rf[3]         # ridge cap
            else:
                shift = 3 if row % 2 else 0
                sx, sid = (x + shift) % 6, (x + shift) // 6
                v = hsh(sid, row, 7)
                body = rf[3] if v > 0.2 else rf[2]
                if ly == 0 and sx not in (2, 3):
                    c = rf[1]                              # scalloped shadow of the row above
                elif sx == 0:
                    c = rf[1] if ly == 3 else DARK[body]   # gap between shingles
                elif ly == 3 and sx == 5:
                    c = rf[1]                              # rounded corner
                elif ly == 3 and v > 0.5:
                    c = rf[4]                              # sun on the thick lower edge
                else:
                    c = body
            s.put(x, y, c)
        for x, c in ((x0, wd[5]), (x0 + 1, wd[4]), (x1 - 1, wd[3]), (x1, wd[2]), (x0 - 1, INK), (x1 + 1, INK)):
            s.put(x, y, c)                                 # barge boards
    for x in range(roof_x(ridge)[0], roof_x(ridge)[1] + 1):
        s.put(x, ridge - 1, INK)
    for mx, my in ((5, 31), (9, 34), (14, 35), (4, 35), (24, 35), (38, 23)):
        s.blit(MOSS, mx, my)
    x0, x1 = roof_x(eave)                                  # fascia under the eave
    for x in range(x0 - 1, x1 + 2):
        edge = x in (x0 - 1, x1 + 1)
        s.put(x, eave + 1, INK if edge else wd[5])
        s.put(x, eave + 2, INK if edge else wd[3])
        if x < left or x > right:
            s.put(x, eave + 3, INK)

    for y in range(wall0, wall1 + 1):                      # log wall
        row, ly = divmod(y - wall0, 4)
        joint = left + 5 + int(hsh(row, 11) * 44)
        knot = left + 5 + int(hsh(row, 12) * 44)
        for x in range(left, right + 1):
            c = (wd[5], wd[4], wd[4], wd[2])[ly]
            if ly < 3 and x == joint:
                c = wd[3]
            if ly == 1 and x in (knot, knot + 1):
                c = wd[3]
            if y - wall0 < 2:
                c = DARK2[c]                               # shadow of the eave
            elif y - wall0 < 4:
                c = DARK[c]
            s.put(x, y, c)
        ends = row % 2 == 0                                # crossed log ends at the corners
        for side, sgn in ((left, -1), (right, 1)):
            if ends and ly < 3:
                s.put(side + sgn, y, wd[5] if ly == 0 else wd[4])
                s.put(side + sgn * 2, y, wd[4] if ly == 0 else wd[3])
                s.put(side + sgn * 3, y, INK)
            elif ends:
                s.put(side + sgn, y, INK)
                s.put(side + sgn * 2, y, INK)
            else:
                s.put(side + sgn, y, INK)
    for y in range(60, 64):                                # stone footing
        for x in range(left - 1, right + 2):
            sx = (x + (2 if y >= 62 else 0)) % 5
            c = st[1] if sx == 0 else st[3] if y % 2 == 0 else st[2]
            s.put(x, y, c)
        s.put(left - 2, y, INK)
        s.put(right + 2, y, INK)
    for x in range(left - 1, right + 2):
        s.put(x, 64, INK)

    s.blit(DOOR, 28, 43)
    s.blit(WINDOW, 10, 44)
    s.blit(WINDOW, 46, 44)
    s.blit(LANTERN, 42, 44)
    for y in range(60, 66):                                # door step
        for x in range(25, 44):
            edge = x in (25, 43) or y == 65
            s.put(x, y, INK if edge else st[4] if y == 60 else st[3] if y < 63 else st[1])

    for y in range(5, 24):                                 # chimney
        for x in range(46, 56):
            row, ly = divmod(y - 5, 3)
            sx = (x - 46 + (2 if row % 2 else 0)) % 5
            c = st[2]
            if ly == 0 or sx == 0:
                c = st[1]
            elif ly == 1 and sx in (1, 2):
                c = st[3]
            if x <= 47 and c != st[1]:
                c = st[4] if c == st[3] else st[3]
            if x >= 54:
                c = DARK[c]
            s.put(x, y, c)
        s.put(45, y, INK)
        s.put(56, y, INK)
    for x in range(46, 56):
        s.put(x, 24, rf[0])
    for y in range(1, 6):                                  # chimney cap
        for x in range(43, 59):
            edge = x in (43, 58) or y in (1, 5)
            c = INK if edge else st[4] if y == 2 else st[3] if y == 3 else st[1]
            if y == 2 and 48 <= x <= 53:
                c = st[0]                                  # the flue
            s.put(x, y, c)
    for y in range(9, 34):                                 # chimney shadow on the roof
        for x in range(57, 58 + min(6, (y - 9) // 2)):
            c = s.get(x, y)
            if c in rf and y - 24 < (x - 56) * 2:
                s.put(x, y, DARK[c])
    return s


CABIN_SMOKE = (51, -64)      # chimney mouth relative to the cabin anchor
CABIN_LANTERN = (43, -17)


def build_dock(planks=12):
    """Jetty seen from above and in front: deck, plank ends, a beam and legs in the water."""
    wd = R["wd"]
    w = planks * 4 + 1
    s = Sprite(w, 22, 0, 5)
    for i in range(planks):
        far = 5 + (1 if hsh(i, 91) < 0.2 else 0)           # uneven plank lengths
        near = 13 + (1 if hsh(i, 92) < 0.3 else 0)
        worn = hsh(i, 93) < 0.3
        for y in range(far, near + 1):
            for k in range(4):
                if y == near:
                    c = wd[1] if k == 3 else wd[2]         # plank ends facing us
                elif k == 3:
                    c = wd[2]                              # gap
                else:
                    c = wd[(4 if worn else 5) if k == 0 else (3 if worn else 4)]
                    if y == far:
                        c = LIGHT[c]
                    if k == 1 and y in (far + 1, near - 2):
                        c = wd[2]                          # nails
                s.put(i * 4 + k, y, c)
    for x in range(w):                                     # beam under the near edge
        if s.get(x, 14) == T:
            s.put(x, 14, wd[2])
        s.put(x, 15, wd[1])
    for x in range(1, w, 12):                              # legs
        x = min(x, w - 4)
        for y in range(13, 21):
            for k, c in enumerate((wd[4], wd[3], wd[1])):
                s.put(x + k, y, LIGHT[c] if y == 13 else c)
    for x, top in ((w - 5, 0), (17, 2)):                   # mooring posts on the far side
        for y in range(top, 7):
            for k, c in enumerate((wd[5], wd[4], wd[2])):
                s.put(x + k, y, LIGHT[c] if y == top else R["dt"][4 - k] if y == top + 2 else c)
    return s.outlined(wd[0])


def plank(s, x, y, w, h, tones, seed, grain=0.55):
    """A wooden board with a bevel and a little grain. tones = (base, light, dark, top, bottom)."""
    base, light, dark, top, bottom = tones
    for j in range(h):
        streaky = hsh(j, seed) < grain
        for i in range(w):
            if i in (0, w - 1) and j in (0, h - 1):
                continue
            if i in (0, w - 1) or j in (0, h - 1):
                c = R["wd"][0]
            elif j == 1 or i == 1:
                c = top
            elif j == h - 2 or i == w - 2:
                c = bottom
            else:
                c = base
                g = hsh((i + int(hsh(j, seed, 1) * 9)) // 9, j, seed)
                if streaky and (i + int(hsh(j, seed, 1) * 9)) % 9 < 6:
                    c = dark if g < 0.3 else light if g > 0.72 else base
            s.put(x + i, y + j, c)


def build_sign():
    """Name board on two posts with the website on a plank hanging underneath."""
    wd = R["wd"]
    title, url = "ALFONSO KIM", "ALFONSO-KIM.XYZ"
    tw, uw = text_width(title, BIG), text_width(url, SMALL)
    aw, ah, bw, bh = tw + 28, 17, uw + 16, 13
    w = max(aw, bw) + 2
    top, gap, foot = 3, 2, 5
    h = top + ah + gap + bh + foot
    s = Sprite(w, h, w // 2, h - 1)
    ax, bx, by = (w - aw) // 2, (w - bw) // 2, top + ah + gap
    posts = (ax + 3, ax + aw - 9)
    for px in posts:
        for y in range(h):
            for i, c in enumerate((wd[0], wd[5], wd[4], wd[3], wd[2], wd[0])):
                if y == 0:
                    c = wd[0] if 0 < i < 5 else T
                elif y == 1 and 0 < i < 5:
                    c = wd[6] if i < 3 else wd[5]
                if c != T:
                    s.put(px + i, y, c)
    plank(s, ax, top, aw, ah, (wd[2], wd[3], wd[1], wd[4], wd[1]), 3)
    plank(s, bx, by, bw, bh, (wd[5], wd[5], wd[4], wd[6], wd[3]), 5, 0.4)
    for px in (bx + 12, bx + bw - 13):                     # chain links
        for y in range(top + ah, by + 1):
            s.put(px, y, C["st1"] if (y - top - ah) % 2 else C["st3"])
    tx, ty = ax + (aw - tw) // 2, top + 4
    draw_text(s, title, tx + 1, ty + 1, BIG, wd[0])        # drop shadow, then the letters
    draw_text(s, title, tx, ty, BIG, wd[6])
    for y in (ty, ty + 1):                                 # lit top edge of the letters
        for x in range(tx, tx + tw):
            if s.get(x, y) == wd[6] and (y == ty or s.get(x, y - 1) != wd[6]):
                s.put(x, y, C["ye3"])
    ux, uy = bx + (bw - uw) // 2, by + 3
    draw_text(s, url, ux, uy + 1, SMALL, wd[6])            # carved: light lip under the dark cut
    draw_text(s, url, ux, uy, SMALL, wd[0])
    for px in posts:                                       # nail heads over the posts
        for ny in (top + 3, top + ah - 5):
            s.put(px + 2, ny, C["st4"])
            s.put(px + 3, ny, C["st2"])
            s.put(px + 2, ny + 1, wd[0])
            s.put(px + 3, ny + 1, wd[0])
    return s


def build_button(label):
    """Arrow shaped signpost plank on a short post planted in a tuft of grass."""
    wd = R["wd"]
    tw = text_width(label, SMALL)
    pw, ph, tip, top = tw + 14, 15, 7, 2
    s = Sprite(pw + tip + 1, 27)
    cx = pw // 2
    for y in range(24):                                    # post, poking out above the plank
        for i, c in enumerate((wd[0], wd[5], wd[4], wd[3], wd[2], wd[0])):
            if y == 0:
                c = wd[0] if 0 < i < 5 else T
            elif y == 1 and 0 < i < 5:
                c = LIGHT[c]
            elif y in (top + ph, top + ph + 1) and 0 < i < 5:
                c = DARK[c]                                # shadow of the plank
            if c != T:
                s.put(cx - 3 + i, y, c)
    plank(s, 0, top, pw, ph, (wd[4], wd[4], wd[3], wd[6], wd[2]), len(label), 0.4)
    for y in range(ph):                                    # arrow tip
        reach = tip - abs(y - ph // 2)
        for i in range(reach + 1):
            edge = i == reach or y in (0, ph - 1)
            c = wd[0] if edge else wd[6] if y == 1 or (i == reach - 1 and y < ph // 2) else wd[2] if y == ph - 2 or i == reach - 1 else wd[4]
            s.put(pw - 1 + i, top + y, c)
    tx = (pw - tw) // 2 + 2
    draw_text(s, label, tx, top + 5, SMALL, wd[6])         # carved: light lip under the dark cut
    draw_text(s, label, tx, top + 4, SMALL, wd[0])
    for ny in (top + 3, top + ph - 5):                     # nail heads
        s.put(3, ny, C["st4"])
        s.put(4, ny, C["st2"])
        s.put(3, ny + 1, wd[1])
        s.put(4, ny + 1, wd[1])
    s.blit(TALL_GRASS, cx, 26)
    s.blit(FLOWERS["daisy"], cx - 7, 26)
    s.blit(TUFTS[0], cx + 7, 26)
    return s


# --- World layout ------------------------------------------------------------
# Every position is in logical pixels. "Ground y" is the row something stands on.
CABIN_AT = (54, 92)                  # left edge, ground y
SIGN_AT = (160, 157)                 # centre, ground y
DOCK_AT = (168, 88)                  # left edge, far side of the deck
FLOAT_AT = (238, 92)
LAKE = [(240, 84, 60, 28), (212, 77, 34, 19), (268, 95, 30, 17)]   # overlapping ellipses: centre, radii
GARDEN = (40, 107, 30, 18)           # vegetable patch: x, y, width, height
PATH_MAIN = [(87, 93), (88, 102), (83, 113), (80, 126), (85, 142), (94, 164)]
PATH_DOCK = [(88, 103), (108, 107), (132, 104), (154, 97), (174, 93)]
TREES = [   # kind, x, ground y, shade steps
    # far row along the top, darker for depth
    ("oak", -4, 22, 1), ("pine5", 22, 26, 1), ("oak3", 44, 20, 1), ("pine4", 72, 24, 1), ("oak2", 96, 20, 1),
    ("oak", 124, 24, 1), ("pine5", 150, 26, 1), ("oak3", 176, 21, 1), ("pine4", 204, 25, 1), ("oak2", 228, 20, 1),
    ("oak3", 256, 23, 1), ("pine5", 282, 26, 1), ("oak", 308, 21, 1), ("oak2", 330, 24, 1),
    # near row along the top
    ("oak2", 8, 46, 0), ("pine4", 34, 42, 0), ("pine5", 62, 38, 0), ("oak3", 100, 36, 0), ("elm", 134, 44, 0),
    ("pine4", 160, 40, 0), ("oak", 186, 43, 0), ("elm2", 214, 44, 0), ("pine5", 242, 47, 0), ("blossom", 266, 44, 0),
    ("oak3", 292, 47, 0), ("pine4", 316, 52, 0),
    # left and right edges
    ("elm2", 4, 74, 0), ("oak", 22, 96, 0), ("pine5", -2, 116, 1), ("elm", 16, 134, 0),
    ("oak2", 322, 78, 1), ("elm", 310, 104, 0), ("pine5", 324, 128, 1), ("blossom", 298, 136, 0),
    # foreground, mostly below the frame and darker, to frame the clearing
    ("pine4", -6, 162, 1), ("oak3", 28, 172, 1), ("oak", 60, 182, 1), ("oak2", 236, 184, 1),
    ("oak3", 268, 176, 1), ("oak", 300, 186, 1), ("pine5", 324, 168, 1),
    # bushes
    ("rose", 45, 99, 0), ("shrub", 128, 60, 0), ("bush", 148, 66, 0), ("berry", 300, 120, 0),
    ("rose", 226, 134, 0), ("shrub", 70, 146, 0), ("bush", 284, 60, 0),
]
FERNS = [(40, 62), (150, 52), (228, 54), (30, 124), (304, 126), (10, 100), (118, 58), (256, 140), (88, 150)]
PROPS = [(STUMP, 142, 90), (WOODPILE, 131, 96), (BARREL, 123, 92)]
STEPPING_STONES = [(86, 99), (90, 105), (85, 111)]
ROCK_SPOTS = [(0, 108, 114), (1, 196, 113), (2, 288, 118), (1, 34, 128), (3, 104, 66), (3, 218, 122),   # sprite, x, y
              (1, 302, 96), (3, 74, 128), (0, 250, 128), (3, 180, 112), (2, 152, 74), (3, 62, 134)]
FLOWER_BEDS = [("daisy", 132, 72, 7), ("tulip", 150, 114, 6), ("bell", 70, 100, 4), ("poppy", 154, 86, 4),   # kind, x, y, count
               ("butter", 232, 124, 7), ("daisy", 282, 126, 5), ("tulip", 44, 134, 4), ("bell", 166, 60, 5),
               ("butter", 108, 118, 5), ("poppy", 262, 122, 4), ("daisy", 96, 140, 4), ("bell", 204, 132, 4)]
MUSHROOM_SPOTS = [(30, 108), (298, 62), (12, 142), (306, 146), (176, 50)]
TALL_GRASS_SPOTS = [(186, 106), (200, 112), (176, 100), (296, 110), (232, 116), (286, 68), (192, 62)]
REED_SPOTS = [(276, 64), (292, 84), (214, 110), (264, 114)]
LILY_PADS = [(272, 102, 0, 1), (281, 98, 1, 0), (254, 105, 1, 0), (284, 74, 0, 0),   # x, y, sprite, flower
             (252, 66, 1, 1), (205, 104, 0, 0), (222, 70, 1, 0)]
GLINTS = [(216, 72), (250, 80), (232, 101), (274, 90), (198, 86), (262, 106)]   # sunlit patches of water
DASHES = [(-7, -2, 5), (1, -1, 4), (-3, 1, 6), (5, 2, 3), (-9, 3, 3)]           # each patch: x, y, length
FISH_JUMPS = [(22, 262, 85, 1), (71, 280, 98, -1)]                              # first frame, x, water y, direction
BUTTERFLIES = [(132, 68, 16, 7, "st5"), (150, 108, 12, 6, "ye2"), (236, 120, 14, 5, "pk4")]   # centre, reach, colour
FIREFLIES = [(20, 66), (300, 70), (40, 118), (286, 132), (70, 150), (250, 148),
             (14, 100), (306, 100), (120, 52), (200, 50), (52, 140), (270, 138)]
BIRDS = [(2, -8, 74, 4.4, -2.0), (5, -12, 84, 4.3, -2.3), (52, 328, 70, -4.6, -2.0)]   # first frame, x, y, speed
BUTTONS = [("MY WEBSITE", "website"), ("PSEUDOSPACE", "pseudospace"),
           ("AGENT POKEDEX", "pokedex"), ("MENU BAR BAR", "menubarbar")]


def in_lake(x, y):
    v = max(1 - ((x - cx) / rx) ** 2 - ((y - cy) / ry) ** 2 for cx, cy, rx, ry in LAKE)
    return v + (fbm(x / 13.0, y / 9.0, 5) - 0.5) * 0.5 > 0      # noise makes the shore irregular


def smooth(points, steps=6):
    """Catmull-Rom spline through the points."""
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(steps):
            t = s / steps
            out.append(tuple(0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                                    + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)))
    return out + [points[-1]]


def seg_dist(px, py, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    t = clamp(((px - a[0]) * vx + (py - a[1]) * vy) / (vx * vx + vy * vy + 1e-9), 0, 1)
    return math.hypot(px - a[0] - vx * t, py - a[1] - vy * t)


def spread(seeds, passable):
    """Chebyshev distance from the seed pixels, flooding through passable ones."""
    dist = [0] * (W * H)
    frontier, d = list(seeds), 0
    seen = bytearray(W * H)
    for i in frontier:
        seen[i] = 1
    while frontier:
        d += 1
        nxt = []
        for i in frontier:
            x, y = i % W, i // W
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < W and 0 <= ny < H:
                        j = ny * W + nx
                        if not seen[j] and passable[j]:
                            seen[j] = 1
                            dist[j] = d
                            nxt.append(j)
        frontier = nxt
    return dist


def water_band(depth, shaded):
    """Water colour for a depth: pale shallows to a dark middle. The far bank shades the water under it."""
    wt = R["wt"]
    c = wt[4] if depth < 2.2 else wt[3] if depth < 7.5 else wt[2] if depth < 19 else wt[1]
    return DARK[c] if shaded and c != wt[1] else c


def gust(x, f, phase=0.0):
    """Wind strength 0..2 at column x: gusts roll left to right, four per loop."""
    s = math.sin(TAU * f / 24.0 - x / 46.0 + phase)
    return 2 if s > 0.8 else 1 if s > 0.45 else 0


_leaning = {}


def leaning(spr, rows):
    """Cached Sprite.lean, for things that sway every frame."""
    key = (id(spr), rows)
    if key not in _leaning:
        _leaning[key] = spr.lean(rows)
    return _leaning[key]


class Scene:
    """The static world: the painted ground, its masks and the things standing on it."""

    def __init__(self):
        self.tree_cache = {}
        self.water = bytearray(1 if in_lake(i % W, i // W) else 0 for i in range(W * H))
        land = bytearray(0 if v else 1 for v in self.water)
        self.depth = spread([i for i in range(W * H) if land[i]], self.water)     # steps from the shore
        self.inland = spread([i for i in range(W * H) if self.water[i]], land)    # steps from the water
        self.path = self.measure_path()
        self.shadow = bytearray(W * H)       # 0 none, 1 soft edge, 2 full shadow
        self.density = [0.0] * (W * H)       # how deep in the woods a pixel is
        self.objects = []                    # (ground y, draw(frame, f)), drawn back to front
        self.reflectors = []                 # (sprite for frame f, x, y of the mirror line)
        self.plant_trees()
        self.place_buildings()
        self.ground = self.paint_ground()
        self.objects.sort(key=lambda o: o[0])

    # ---- measuring ----
    def measure_path(self):
        """How far inside the dirt path each pixel is (negative outside)."""
        inside = [-9.0] * (W * H)
        for pts, radius in ((smooth(PATH_MAIN), 5.6), (smooth(PATH_DOCK), 3.8)):
            for a, b in zip(pts, pts[1:]):
                for y in range(int(min(a[1], b[1]) - 9), int(max(a[1], b[1]) + 10)):
                    for x in range(int(min(a[0], b[0]) - 9), int(max(a[0], b[0]) + 10)):
                        if 0 <= x < W and 0 <= y < H:
                            r = radius + (fbm(x / 7.0, y / 7.0, 31) - 0.5) * 3.2     # wobbly edges
                            inside[y * W + x] = max(inside[y * W + x], r - seg_dist(x, y, a, b))
        return inside

    def is_grass(self, x, y, margin=0):
        """True where small ground details may go: not water, shore, path or garden."""
        if not (0 <= x < W and 0 <= y < H):
            return False
        i = y * W + x
        gx, gy, gw, gh = GARDEN
        if gx - 2 <= x < gx + gw + 2 and gy - 2 <= y < gy + gh + 3:
            return False
        return not self.water[i] and self.inland[i] > 2 + margin and self.path[i] < -1 - margin

    def tree_sprite(self, kind, sway):
        key = (kind, sway)
        if key not in self.tree_cache:
            self.tree_cache[key] = build_pine(int(kind[4]), sway) if kind.startswith("pine") else build_tree(kind, sway)
        return self.tree_cache[key]

    # ---- shadows ----
    def cast(self, cx, cy, rx, ry, level=1):
        """Elliptical drop shadow."""
        for y in range(int(cy - ry), int(cy + ry) + 1):
            for x in range(int(cx - rx), int(cx + rx) + 1):
                if 0 <= x < W and 0 <= y < H and ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                    self.shadow[y * W + x] = max(self.shadow[y * W + x], level)

    def cast_rect(self, x0, y0, x1, y1, level=1):
        self.cast_poly([(x0, y0), (x1 + 1, y0), (x1 + 1, y1 + 1), (x0, y1 + 1)], level)

    def cast_poly(self, pts, level=1):
        """Shadow in the shape of a polygon (even-odd scanline fill)."""
        for y in range(max(0, int(min(p[1] for p in pts))), min(H, int(max(p[1] for p in pts)) + 1)):
            xs = sorted(a[0] + (y + 0.5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                        for a, b in zip(pts, pts[1:] + pts[:1]) if (a[1] <= y + 0.5) != (b[1] <= y + 0.5))
            for x0, x1 in zip(xs[::2], xs[1::2]):
                for x in range(max(0, round(x0)), min(W, round(x1))):
                    self.shadow[y * W + x] = max(self.shadow[y * W + x], level)

    # ---- things standing on the ground ----
    def stand(self, spr, x, y, sway_rows=0, phase=0.0):
        """Stand a sprite on the ground at (x, y). With sway_rows its top leans in the wind."""
        def draw(fr, f):
            fr.blit(leaning(spr, sway_rows) if sway_rows and gust(x, f, phase) else spr, x, y)
        self.objects.append((y, draw))

    def plant_trees(self):
        for n, (kind, x, y, shade) in enumerate(TREES):
            self.plant(kind, x, y, shade, phase=hsh(n, 5) * 1.5)

    def plant(self, kind, x, y, shade, phase):
        spr = self.tree_sprite(kind, 0)
        small = kind in BUSHES
        sways = kind not in ("shrub", "berry")

        def sprite_at(f):
            return self.tree_sprite(kind, gust(x, f, phase) if sways else 0)
        self.objects.append((y, lambda fr, f: fr.blit(sprite_at(f), x, y, SHADE[shade])))
        self.cast(x + spr.w * 0.12, y + 1, spr.w * (0.42 if small else 0.46), 3.4 if small else 6)        # soft edge
        self.cast(x + spr.w * 0.1, y + 1, spr.w * (0.34 if small else 0.37), 2.2 if small else 4.3, 2)   # core
        if small:
            return
        reach = 30.0 if kind.startswith("oak") else 24.0     # the ground darkens around every trunk
        for py in range(max(0, y - 16), min(H, y + 18)):
            for px in range(max(0, int(x - reach)), min(W, int(x + reach + 6))):
                d = ((px - x - 3) / reach) ** 2 + ((py - y - 1) / 15.0) ** 2
                if d < 1:
                    self.density[py * W + px] += 1 - d
        shore = next((yy for yy in range(y, min(H, y + 26)) if self.water[yy * W + x]), None)
        if shore and y < 60:                                 # trees behind the lake are mirrored in it
            self.reflectors.append((sprite_at, x, shore + 2))

    def place_buildings(self):
        cabin, (cx, cy) = build_cabin(), CABIN_AT
        self.stand(cabin, cx, cy)
        self.cast_poly([(cx + 63, cy - 27), (cx + 77, cy - 17), (cx + 77, cy + 5), (cx + 12, cy + 5),
                        (cx + 6, cy + 1), (cx + 63, cy + 1)], 2)   # falls right and towards us, away from the light
        self.cast_poly([(cx + 63, cy - 29), (cx + 78, cy - 18), (cx + 78, cy + 6), (cx + 11, cy + 6), (cx + 4, cy + 1)])

        self.sign, (sx, sy) = build_sign(), SIGN_AT
        half = self.sign.w // 2
        self.stand(self.sign, sx, sy)
        for px in (sx - half + 7, sx + half - 7):            # grass grown up around the posts
            self.stand(TUFTS[2], px, sy + 1, sway_rows=2, phase=1.0)
        self.cast_rect(sx - half + 6, sy - 1, sx + half + 7, sy + 1, 2)
        self.cast_rect(sx - half + 5, sy - 2, sx + half + 8, sy + 2)

        self.dock, (dx, dy) = build_dock(), DOCK_AT
        self.objects.append((dy + 6, lambda fr, f: fr.blit(self.dock, dx, dy)))   # sorted by its near edge
        self.cast_rect(dx + 3, dy + 11, dx + self.dock.w + 1, dy + 14)

        for x, y in FERNS:
            self.stand(FERN, x, y, sway_rows=3, phase=2.0)
            self.cast(x + 2, y, 5, 1.8, 2)
        for spr, x, y in PROPS:
            self.stand(spr, x, y)
            self.cast(x + 3, y, spr.w * 0.6, 2.5, 2)

    # ---- the ground painting ----
    def paint_ground(self):
        g = Sprite(W, H, fill=C["gr4"])
        self.paint_grass(g)
        self.paint_path(g)
        self.paint_garden(g)
        self.paint_lake(g)
        self.water_base = bytearray(g.px)                    # the water before anything floats on it
        self.scatter_details(g)
        for i, level in enumerate(self.shadow):              # finally lay the shadows over it all
            if level:
                g.px[i] = SHADE[level][g.px[i]]
                self.water_base[i] = SHADE[level][self.water_base[i]]
        self.grow_tufts()
        return g

    def paint_grass(self, g):
        """Sunlit clearing, darker under the trees, with small blade marks for texture."""
        gr, px = R["gr"], g.px
        for y in range(H):
            for x in range(W):
                yy = min(H - 1, y + (x & 1))                 # odd columns sit lower: edges grow grassy teeth
                woods = self.density[yy * W + x]
                den = woods + (fbm(x / 9.0, yy / 7.0, 3) - 0.5) * 0.35
                tone = 4
                if den > 2.3:
                    tone = 1
                elif den > 1.25:
                    tone = 2
                elif den > 0.45:
                    tone = 3
                elif fbm(x / 30.0, yy / 18.0, 17) > 0.47 and woods < 0.16:
                    tone = 5                                 # pools of sunlight
                px[y * W + x] = gr[tone]
        for cy in range(0, H, 5):                            # blade marks: at most one per cell
            for cx in range(0, W, 6):
                v = hsh(cx, cy, 21)
                x, y = cx + int(hsh(cx, cy, 22) * 5), cy + int(hsh(cx, cy, 23) * 4)
                if v > 0.62 or not self.is_grass(x, y, -1):
                    continue
                base = px[y * W + x]
                c = LIGHT[base] if v < 0.42 else DARK[base]
                shape = (((0, 0), (1, 1), (2, 0)) if v < 0.2 else ((0, 1), (1, 0)) if v < 0.42
                         else ((0, 0), (1, 0)) if v < 0.52 else ((0, 0), (0, 1)))
                for ox, oy in shape:
                    if 0 <= x + ox < W and 0 <= y + oy < H and px[(y + oy) * W + x + ox] == base:
                        px[(y + oy) * W + x + ox] = c

    def paint_path(self, g):
        """Trodden dirt, sunk a little: the edge nearest the light is in shadow."""
        dt, px = R["dt"], g.px
        for y in range(H):
            for x in range(W):
                i = y * W + x
                d = self.path[i]
                if d < 0 or self.water[i]:
                    continue
                c = dt[3]
                n = fbm(x / 5.0, y / 4.0, 41)
                if n > 0.63:
                    c = dt[2]
                elif n < 0.3 and d > 2:
                    c = dt[4]
                up = self.path[i - W] if y else 9
                lf = self.path[i - 1] if x else 9
                if d < 1.2 and (up < 0 or lf < 0):
                    c = dt[0]
                elif d < 2.4 and (self.path[max(0, i - 2 * W)] < 0 or lf < 0):
                    c = dt[1]
                elif d < 1.0:
                    c = dt[2]
                px[i] = c
        for y in range(1, H - 1):                            # pebbles
            for x in range(1, W - 1):
                i = y * W + x
                if self.path[i] > 1.5 and not self.water[i] and hsh(x, y, 44) < 0.022:
                    px[i] = C["st4"] if hsh(x, y, 45) < 0.5 else dt[4]
                    px[i + W] = dt[1]
        for x, y in STEPPING_STONES:
            g.blit(STEP_STONE, x, y)

    def paint_garden(self, g):
        """Vegetable patch: furrowed soil and four rows of crops."""
        dt = R["dt"]
        gx, gy, gw, gh = GARDEN
        for j in range(gh):
            for i in range(gw):
                edge = i in (0, gw - 1) or j in (0, gh - 1)
                if not (i in (0, gw - 1) and j in (0, gh - 1)):
                    c = dt[0] if edge else (dt[2], dt[1], dt[1], dt[0])[(j - 1) % 4]
                    g.put(gx + i, gy + j, dt[2] if c == dt[1] and hsh(i, j, 95) < 0.1 else c)
        for row, crop in enumerate(CROPS):
            for k in range(4):
                g.blit(crop, gx + 5 + k * 7 + (row % 2) * 2, gy + 3 + row * 4)

    def paint_lake(self, g):
        """Water in depth bands, an earth bank along the far shore and a thin beach on the near ones."""
        gr, dt, wt, px = R["gr"], R["dt"], R["wt"], g.px
        self.open_water = bytearray(W * H)                   # water that effects may draw on
        self.swell = []                                      # (pixel, depth, under the bank, phase)
        for x in range(W):
            run = 0                                          # water pixels since the far bank
            for y in range(H):
                i = y * W + x
                if not self.water[i]:
                    run = 0
                    d = self.inland[i]
                    if y + 1 < H and self.water[i + W]:
                        px[i] = gr[2]                        # grass lip over the far bank
                    elif d <= 3 and not any(self.water[min(H - 1, y + k) * W + x] for k in (2, 3, 4)):
                        if d < 3:
                            px[i] = dt[4] if d == 1 else dt[3]
                        elif hsh(x // 3, y, 51) < 0.55:
                            px[i] = dt[2]
                    continue
                run += 1
                d = self.depth[i] + (fbm(x / 11.0, y / 3.0, 52) - 0.5) * 5 + (hsh(x // 6 + y * 3, y, 52) - 0.5) * 1.3
                if run <= 2:
                    c = C["wd1"] if run == 1 or hsh(x // 3, y, 53) < 0.35 else dt[0]   # the bank itself
                elif run == 3:
                    c = wt[0]
                elif run <= 5:
                    c = wt[1] if hsh(x // 4, y, 54) < 0.75 else wt[2]
                else:
                    c = water_band(d, run <= 8)
                    self.open_water[i] = 1
                    self.swell.append((i, d, run <= 8, int(x * 0.4 + y * 0.9) % CYCLE))
                px[i] = c

    def scatter_details(self, g):
        """Rocks, flower beds, mushrooms and fallen petals."""
        for kind, x, y in ROCK_SPOTS:
            g.blit(ROCKS[kind], x, y)
            self.cast(x + 2, y, ROCKS[kind].w * 0.6, 1.6, 2)
        for n, (kind, bx, by, count) in enumerate(FLOWER_BEDS):      # flowers grow in clusters, never as confetti
            for k in range(count):
                a, r = hsh(n, k, 61) * TAU, 2 + hsh(n, k, 62) * 7
                x, y = int(bx + math.cos(a) * r), int(by + math.sin(a) * r * 0.5)
                if self.is_grass(x, y, 1):
                    g.blit(FLOWERS[kind], x, y)
                    if hsh(n, k, 63) < 0.6:
                        g.put(x + 2, y, R["gr"][2])
        for x, y in MUSHROOM_SPOTS:
            if self.is_grass(x, y):
                g.blit(MUSHROOM, x, y)
        for n, (kind, tx, ty, shade) in enumerate(TREES):
            for k in range(22 if kind == "blossom" else 0):
                a, r = hsh(n, k, 64) * TAU, 0.3 + hsh(n, k, 65) * 0.7
                x, y = int(tx + 3 + math.cos(a) * r * 19), int(ty + 2 + math.sin(a) * r * 7)
                if self.is_grass(x, y, -2):
                    g.put(x, y, C["pk5"] if hsh(n, k, 66) < 0.5 else C["pk4"])

    def grow_tufts(self):
        """Grass tufts, tall grass and reeds: redrawn every frame because they sway."""
        self.tufts = []                                      # (x, y, sprite, gust phase)
        for n in range(150):
            x, y = int(hsh(n, 71) * W), int(hsh(n, 72) * H)
            if self.is_grass(x, y, 2) and self.density[y * W + x] < 1.0:
                self.tufts.append((x, y, TUFTS[int(hsh(n, 73) * 3)], hsh(n, 74) * 3))
        self.tufts += [(x, y, TALL_GRASS, hsh(x, y) * 3) for x, y in TALL_GRASS_SPOTS]
        self.tufts += [(x, y, REEDS, hsh(x, y) * 3) for x, y in REED_SPOTS]
        self.tufts.sort(key=lambda t: t[1])


# --- Animation ---------------------------------------------------------------
# Every motion repeats after FRAMES frames (most after a divisor of it), so the GIF loops seamlessly.
SWELL = [0.9 * math.sin(TAU * k / CYCLE) for k in range(CYCLE)]


def reflect(S, fr, spr, x, base, f):
    """Mirror a sprite into the water below the row `base`, squashed and wobbling."""
    px = fr.px
    for r in range(1, 40):
        sy = spr.ay - 7 - int(r / 0.6)                       # skip the foot of the trunk
        y = base + r
        if sy < 0 or y >= H:
            break
        if r > 12 and (y + f // 6) % 2:
            continue                                         # the far end breaks up into stripes
        wob = round(0.9 * math.sin(y * 1.1 + TAU * f / 24.0))
        for sx in range(spr.w):
            c = spr.px[sy * spr.w + sx]
            xx = x - spr.ax + sx + wob
            if c != T and 0 <= xx < W and S.open_water[y * W + xx]:
                px[y * W + xx] = REFLECT[c]


def ring(S, fr, cx, cy, r, c):
    """Dashed elliptical ripple."""
    for k in range(24):
        if k % 3 == 2:
            continue
        a = TAU * k / 24
        x, y = round(cx + math.cos(a) * r * 1.7), round(cy + math.sin(a) * r * 0.7)
        if 0 <= x < W and 0 <= y < H and S.open_water[y * W + x]:
            fr.px[y * W + x] = c


def draw_water(S, fr, f):
    px, wt = fr.px, R["wt"]
    for i, depth, shaded, phase in S.swell:                  # a slow swell shifts the depth bands
        c = water_band(depth + SWELL[(f + phase) % CYCLE], shaded)
        if S.shadow[i]:
            c = SHADE[S.shadow[i]][c]
        px[i] = S.water_base[i] = c
    for sprite_at, x, base in S.reflectors:
        reflect(S, fr, sprite_at(f), x, base, f)

    for n, (gx, gy) in enumerate(GLINTS):                    # sunlight: clusters of shimmering dashes
        for m, (ox, oy, ln) in enumerate(DASHES):
            k = n * 3 + m
            length = ln + (0, 1, 2, 1)[(f // 4 + k) % 4]
            x0 = gx + ox + (0, 1, 1, 0)[(f // 6 + k) % 4]
            for xx in range(x0, x0 + length):
                i = (gy + oy) * W + xx
                if S.open_water[i] and S.depth[i] > 3:
                    tip = xx in (x0, x0 + length - 1)
                    px[i] = LIGHT[S.water_base[i]] if tip else LIGHT[LIGHT[S.water_base[i]]]
    for n in range(26):                                      # and a few loose ripples
        x, y = 180 + int(hsh(n, 81) * 120), 62 + int(hsh(n, 82) * 50)
        k = int(hsh(n, 83) * 4)
        length = 2 + int(hsh(n, 84) * 3) + (0, 1, 2, 1)[(f // 4 + k) % 4]
        x0 = x - length // 2 + (f // 12 + k) % 2
        for xx in range(x0, x0 + length):
            i = y * W + xx
            if 0 <= xx < W and S.open_water[i] and S.depth[i] > 3:
                px[i] = LIGHT[S.water_base[i]]

    for i in range(W * H):                                   # foam lapping at the shore
        if S.open_water[i] and S.depth[i] <= 2:
            x, y = i % W, i // W
            high = (f // 6 + int(hsh(x // 5, y // 3, 85) * 4)) % 4 < 2
            if S.depth[i] == 1:
                px[i] = wt[6] if high else wt[5]
            elif high and hsh(x, y, 86) < 0.7:
                px[i] = wt[5]
    for n in range(12):                                      # sparkles: a dot that flares into a cross
        x, y = 190 + int(hsh(n, 87) * 100), 66 + int(hsh(n, 88) * 40)
        t = (f - int(hsh(n, 89) * CYCLE)) % CYCLE
        if t < 5 and S.open_water[y * W + x]:
            px[y * W + x] = wt[6]
            if t in (1, 2, 3):
                for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if S.open_water[(y + oy) * W + x + ox]:
                        px[(y + oy) * W + x + ox] = wt[6] if t == 2 else wt[5]

    fx, fy = FLOAT_AT                                        # rings spreading from the float
    for off in (0, 12):
        t = ((f + off) % 24) / 24.0
        if t > 0.08:
            ring(S, fr, fx, fy + 1, 1 + t * 6, wt[5] if t < 0.55 else wt[4])
    for start, jx, jy, way in FISH_JUMPS:
        t = (f - start) / 11.0
        for when, sx in ((start, jx), (start + 11, jx + 16 * way)):   # a splash going out and coming in
            age = f - when
            if 0 <= age < 9:
                ring(S, fr, sx, jy, 1.5 + age * 0.7, wt[6] if age < 4 else wt[4])
                if age < 3:
                    for ox, oy in ((-2, -2 - age), (2, -3 - age), (0, -4 - age)):
                        fr.put(sx + ox, jy + oy, wt[6])
        if 0 < t < 1:
            pose = FISH[0 if t < 0.38 else 1 if t < 0.62 else 2]
            fr.blit(pose if way > 0 else pose.flip(), round(jx + t * 16 * way), round(jy - 1 - math.sin(t * math.pi) * 12))
    for x, y, kind, flower in LILY_PADS:
        if S.open_water[y * W + x]:
            fr.blit(LILY[kind], x, y)
            if flower:
                fr.blit(LILY_FLOWER, x, y - 2)


def draw_fisher(S, fr, f):
    """The angler at the end of the jetty, the cat, and the float out on the water."""
    dx, dy = DOCK_AT
    fx, fy = FLOAT_AT
    px, py = dx + S.dock.w - 8, dy - 7                       # top left of the figure
    bite = 36 <= f % CYCLE <= 39                             # a nibble now and then
    fy += (1 if f % 12 < 6 else 0) + (1 if bite else 0)      # the float bobs, and dips on a bite
    hand, tip = (px + 8, py + 8), (px + 23, py - 5 + (1 if bite else 0))
    for k in range(15):                                      # rod, with a slight bow
        t = k / 14
        fr.put(round(hand[0] + (tip[0] - hand[0]) * t), round(hand[1] + (tip[1] - hand[1]) * t - math.sin(t * math.pi) * 1.5),
               C["wd3"] if k < 9 else C["wd5"])
    for k in range(1, 20):                                   # line
        t = k / 20.0
        fr.put(round(tip[0] + (fx - tip[0]) * t ** 1.4), round(tip[1] + (fy - 2 - tip[1]) * t ** 0.8), C["st5"])
    fr.blit(FISHER, px, py)
    fr.blit(BUCKET, px - 9, dy + 6)
    fr.blit(CAT[1 if (f // 6) % 4 == 0 else 0], dx + 26, dy + 4)   # the cat waits for the catch, tail flicking
    fr.put(fx, fy - 2, INK)
    for ox in (0, 1):
        fr.put(fx + ox, fy - 1, C["rf3"])
        fr.put(fx + ox, fy, C["st5"])


def draw_smoke(fr, f):
    """Chimney smoke: puffs rise, swell, drift off on the wind and thin out. Also the lantern's flicker."""
    cx, cy = CABIN_AT
    if f % 16 not in (3, 4, 11):
        lx, ly = cx + CABIN_LANTERN[0], cy + CABIN_LANTERN[1]
        for ox, oy in ((-2, 0), (2, 0), (0, 3), (-2, 1), (2, 1), (-2, 2), (2, 2), (1, 3), (-1, 3)):
            i = (ly + oy) * W + lx + ox
            fr.px[i] = LIGHT[fr.px[i]]
    sx, sy = cx + CABIN_SMOKE[0], cy + CABIN_SMOKE[1]
    for t, k in sorted(((((f + k * 6) % CYCLE) / CYCLE, k) for k in range(8)), reverse=True):   # oldest first
        x = sx + 1 + t * 6 + t * t * 20 + (k % 2 * 2 - 1) * t * 2
        y = sy - 2 - t * 23 + (k % 3 - 1) * t * 2
        fr.blit(SMOKE[sum(t > a for a in SMOKE_AGES)], round(x), round(y))


def draw_insects(fr, f):
    """Butterflies, petals drifting off the blossom trees, fireflies in the shade."""
    for n, (bx, by, ax, ay, col) in enumerate(BUTTERFLIES):
        a = TAU * f / FRAMES
        x, y = round(bx + math.sin(a + n) * ax + math.sin(3 * a) * 3), round(by + math.sin(2 * a + n * 2) * ay)
        for ox in (-1, 1):
            fr.put(x + ox, y, C[col])
            if (f + n) % 4 < 2:                              # wings up
                fr.put(x + ox, y - 1, C[col])
        fr.put(x, y, INK)
    for n, (kind, tx, ty, shade) in enumerate(TREES):
        for k in range(3 if kind == "blossom" else 0):
            t = ((f + k * 16 + n * 5) % CYCLE) / CYCLE
            x, y = round(tx - 8 + k * 7 + t * 9 + math.sin(t * TAU + k) * 2.5), round(ty - 22 + t * 26)
            if 0 <= x < W and 0 <= y < H:
                fr.put(x, y, C["pk5"] if t < 0.8 else C["pk4"])
    for n, (hx, hy) in enumerate(FIREFLIES):
        a = TAU * f / FRAMES + n * 1.7
        x, y = round(hx + math.sin(a) * 7 + math.sin(2 * a) * 3), round(hy + math.cos(a) * 4)
        glow = (f + n * 7) % 16
        if glow < 9 and 0 < x < W - 1 and 0 < y < H - 1:
            fr.put(x, y, C["ye3"])
            if 2 <= glow <= 6:
                for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    fr.put(x + ox, y + oy, C["ye1"])


def draw_birds(S, fr, f):
    """Birds crossing high over the clearing, and one that lives on the sign."""
    for n, (start, x0, y0, vx, vy) in enumerate(BIRDS):
        t = f - start
        x, y = round(x0 + vx * t), round(y0 + vy * t + math.sin(t * 0.5) * 1.5)
        if 0 <= t and -8 < x < W + 8 and -6 < y < H:
            for ox in range(-2, 3):                          # its shadow on whatever is below
                i = (y + 12) * W + x + ox + 7
                if 0 <= x + ox + 7 < W and 0 <= y + 12 < H:
                    fr.px[i] = DARK[fr.px[i]]
            fr.blit(BIRD_FLY[(0, 1, 2, 1)[(f + n) % 4]], x, y)
    bx, by = SIGN_AT[0] + S.sign.w // 2 - 12, SIGN_AT[1] - S.sign.h + 3
    hop = 1 if f in (14, 15, 30, 31, 62, 63, 80, 81) else 0
    fr.blit(BIRD_SIT.flip() if 18 <= f < 34 or 66 <= f < 82 else BIRD_SIT, bx, by - hop)


def render(S, f):
    """Frame f: ground, water, swaying grass, everything standing (back to front), then the air."""
    fr = S.ground.copy()
    draw_water(S, fr, f)
    for x, y, spr, phase in S.tufts:
        lut = SHADE[S.shadow[y * W + x]] if 0 <= y < H else None
        fr.blit(leaning(spr, 2) if gust(x, f, phase + 1.0) else spr, x, y, lut)
    fisher_drawn = False
    for base, draw in S.objects:
        if not fisher_drawn and base > DOCK_AT[1] + 6:       # the angler sits on the jetty, so right after it
            draw_fisher(S, fr, f)
            fisher_drawn = True
        draw(fr, f)
    draw_smoke(fr, f)
    draw_insects(fr, f)
    draw_birds(S, fr, f)
    return fr


# --- Output ------------------------------------------------------------------
def to_image(spr, scale):
    img = Image.frombytes("P", (spr.w, spr.h), bytes(spr.px))
    flat = [v for rgb in PAL for v in rgb]
    img.putpalette(flat + [0] * (768 - len(flat)))
    return img.resize((spr.w * scale, spr.h * scale), Image.NEAREST)


def save_gif(frames, path):
    """Write the loop. After the first frame only the pixels that changed are stored."""
    images = [to_image(frames[0], SCALE)]
    for prev, cur in zip(frames, frames[1:]):
        delta = Sprite(W, H)
        delta.px[:] = bytes(c if c != p else T for c, p in zip(cur.px, prev.px))
        images.append(to_image(delta, SCALE))
    images[0].save(path, save_all=True, append_images=images[1:], duration=MS, loop=0,
                   optimize=False, disposal=1, transparency=T)


def main():
    OUT.mkdir(exist_ok=True)
    scene = Scene()
    gif = OUT / "clearing.gif"
    save_gif([render(scene, f) for f in range(FRAMES)], gif)
    for label, name in BUTTONS:
        to_image(build_button(label), BUTTON_SCALE).save(OUT / f"btn-{name}.png", transparency=T)
    print(f"wrote {gif} ({gif.stat().st_size // 1024} KB, {W * SCALE}x{H * SCALE}, {FRAMES} frames) and {len(BUTTONS)} buttons")


if __name__ == "__main__":
    main()
