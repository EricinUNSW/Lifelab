"""Evolution, deterministic soup generation and periodic-object certificates."""
import ctypes
import hashlib
import itertools
import math
import re
import struct
import threading
import zlib
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"
NEAR = [(x, y) for x in range(-2, 3) for y in range(-2, 3) if (x or y)]


def box(cells):
    xs, ys = zip(*cells)
    return min(xs), min(ys), max(xs), max(ys)


def normalize(cells):
    if not cells:
        return ()
    x, y, _, _ = box(cells)
    return tuple(sorted((a-x, b-y) for a, b in cells))


def variants(cells):
    for swap, sx, sy in itertools.product((False, True), (1, -1), (1, -1)):
        yield normalize([(sx*(y if swap else x), sy*(x if swap else y)) for x, y in cells])


def soup(seed, index, arm):
    size, symmetry, density = arm
    key = f"lifescout-v1:{seed}:{index}".encode("ascii")
    random = hashlib.shake_256(key).digest(size*size)
    result = set()
    for y in range(size):
        for x in range(size):
            if random[y*size+x] < density:
                result.add((x, y))
                if symmetry == "mirror":
                    result.add((size-1-x, y))
    return result


def rle(cells, anchored=False):
    if not cells:
        return "x = 0, y = 0, rule = B3/S23\n!\n"
    left, top, right, bottom = box(cells)
    if anchored:
        if min(left, top) < 0:
            raise ValueError("anchored RLE expects nonnegative coordinates")
        left = top = 0
    tokens = []
    for y in range(top, bottom+1):
        row = ["o" if (x, y) in cells else "b" for x in range(left, right+1)]
        for char, run in itertools.groupby("".join(row).rstrip("b")):
            count = sum(1 for _ in run)
            tokens.append((str(count) if count > 1 else "") + char)
        tokens.append("$")
    tokens[-1] = "!"
    lines = [""]
    for token in tokens:
        if len(lines[-1])+len(token) > 70:
            lines.append("")
        lines[-1] += token
    return f"x = {right-left+1}, y = {bottom-top+1}, rule = B3/S23\n" + "\n".join(lines) + "\n"


@lru_cache(maxsize=None)
def get_backend(name):
    if name == "lifelib":
        import lifelib
        tree = lifelib.load_rules("b3s23").lifetree(memory=128)
        lock = threading.Lock()

        def advance(cells, steps):
            left, top, _, _ = box(cells)
            with lock:
                return {(int(x)+left, int(y)+top)
                        for x, y in tree.pattern(rle(cells))[steps].coords()}
        return advance

    required = {"avx2": {"avx2"}, "avx512": {"avx2", "avx512f", "avx512bw", "avx512vl"},
                "portable": set(), "scalar": set()}
    if name not in required:
        raise ValueError("unknown backend")
    if required[name]:
        flags = [set(line.split()[1:]) for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("flags")]
        if not flags or any(not required[name] <= cpu for cpu in flags):
            raise ValueError(f"CPU does not expose {name}")
    library = ctypes.CDLL(str(ROOT / "build" / (name + ".so")))
    evolve = library.evolve
    evolve.argtypes = (ctypes.POINTER(ctypes.c_uint8), ctypes.c_int, ctypes.c_int, ctypes.c_int)
    evolve.restype = None

    def advance(cells, steps):
        left, top, right, bottom = box(cells)
        margin = steps + 1
        width, height = right-left+1+2*margin, bottom-top+1+2*margin
        origin_x, origin_y = left-margin, top-margin
        grid = bytearray(width*height)
        for x, y in cells:
            grid[(y-origin_y)*width + x-origin_x] = 1
        evolve((ctypes.c_uint8 * len(grid)).from_buffer(grid), width, height, steps)
        result = set()
        for match in re.finditer(b"\x01", grid):
            y, x = divmod(match.start(), width)
            result.add((x+origin_x, y+origin_y))
        return result
    return advance


def step(cells):
    """Sparse B3/S23, used for temporal certificates and short object phases."""
    neighbors = {}
    for x, y in cells:
        for a, b in ((x-1,y-1),(x,y-1),(x+1,y-1),(x-1,y),(x+1,y),
                     (x-1,y+1),(x,y+1),(x+1,y+1)):
            neighbors[a,b] = neighbors.get((a,b), 0) + 1
    return {p for p, n in neighbors.items() if n == 3 or (n == 2 and p in cells)}


def components(cells):
    remaining = set(cells)
    while remaining:
        first = remaining.pop()
        part = [first]
        for x, y in part:
            for a, b in NEAR:
                p = x+a, y+b
                if p in remaining:
                    remaining.remove(p)
                    part.append(p)
        yield set(part)


def encode(cells):
    _, _, right, bottom = box(cells)
    strips = []
    for y in range(0, bottom+1, 5):
        row = "".join(DIGITS[sum(1 << bit for bit in range(5) if (x, y+bit) in cells)]
                      for x in range(right+1)).rstrip("0")
        # Canonical apgcode is only emitted for the traditional <=40 box.
        strips.append(re.sub("0{2,39}", lambda m: {2: "w", 3: "x"}.get(
            len(m[0]), "y"+DIGITS[len(m[0])-4]), row))
    return "z".join(strips)


def identify(cells, max_period):
    shape = normalize(cells)
    a, b, _, _ = box(cells)
    phases = []
    for _ in range(max_period):
        phases.append(cells)
        cells = step(cells)
        if not cells or len(cells) > 512:
            return None
        if normalize(cells) == shape:
            x, y, _, _ = box(cells)
            return phases, (x-a, y-b)
    return None


def canonical(certificate):
    phases, move = certificate
    period = len(phases)
    prefix = (f"xq{period}" if move != (0, 0) else
              f"xs{len(phases[0])}" if period == 1 else f"xp{period}")
    smallest = None
    for current in phases:
        for form in variants(current):
            _, _, right, bottom = box(form)
            if max(right, bottom) < 40:
                text = encode(set(form))
                option = len(text), text, form
                if smallest is None or option < smallest:
                    smallest = option
    if smallest is None:
        return None
    return prefix+"_"+smallest[1], period, rle(set(smallest[2]))


def separated(first, second):
    """For each residue modulo the common period, prove a permanent >=3 gap."""
    p, (dx, dy) = first
    q, (ex, ey) = second
    cycle = math.lcm(len(p), len(q))
    vx, vy = ex*(cycle//len(q))-dx*(cycle//len(p)), ey*(cycle//len(q))-dy*(cycle//len(p))
    for t in range(cycle):
        k, i = divmod(t, len(p))
        l, j = divmod(t, len(q))
        a, b, c, d = box(p[i])
        e, f, g, h = box(q[j])
        sx, sy = ex*l-dx*k, ey*l-dy*k
        if not ((e+sx-c >= 3 and vx >= 0) or (a-g-sx >= 3 and vx <= 0)
                or (f+sy-d >= 3 and vy >= 0) or (b-h-sy >= 3 and vy <= 0)):
            return False
    return True


def search(seed, index, arm, config):
    cells = soup(seed, index, arm)
    advance = get_backend(config["backend"])
    generation = 0
    for target in config["checkpoints"]:
        while cells and generation < target:
            a, b, c, d = box(cells)
            if max(c-a+1, d-b+1) > config["max_span"] or len(cells) > config["max_cells"]:
                return generation, [], rle(cells), "resource_limit"
            steps = min(16, target-generation)
            cells = advance(cells, steps)
            generation += steps
        if not cells:
            return generation, [], None, "extinct"
        proofs = []
        for part in components(cells):
            proof = identify(part, config["max_period"]) if len(part) <= 512 else None
            if proof is None:
                break
            proofs.append(proof)
        else:
            if all(separated(p, q) for p, q in itertools.combinations(proofs, 2)):
                objects = [canonical(proof) for proof in proofs]
                if all(obj is not None for obj in objects):
                    return generation, sorted(objects), None, "certified"
    return generation, [], rle(cells), "unresolved"


def png(cells):
    left, top, right, bottom = box(cells)
    scale = min(12, max(1, 540 // max(right-left+3, bottom-top+3)))
    width, height = (right-left+3)*scale, (bottom-top+3)*scale
    background, grid, live = b"\x14\x1a\x26", b"\x21\x2a\x38", b"\x60\xe3\xb5"
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            if (x//scale+left-1, y//scale+top-1) in cells and (scale < 3 or x%scale and y%scale):
                rows.extend(live)
            else:
                rows.extend(grid if scale > 3 and (x%scale == 0 or y%scale == 0) else background)

    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name+data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width,height,8,2,0,0,0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def read_rle(content):
    body = "".join(line.strip() for line in content.splitlines()
                   if not line.lstrip().startswith(("#", "x")))
    cells = set()
    x = y = 0
    for digits, char in re.findall(r"(\d*)([bo$!])", body):
        n = int(digits or 1)
        if char == "!":
            break
        if char == "$":
            x = 0
            y += n
        else:
            if char == "o":
                cells.update((a, y) for a in range(x, x+n))
            x += n
    return cells
