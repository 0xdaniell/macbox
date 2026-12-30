# /// script
# requires-python = ">=3.11"
# ///
from math import cos, exp, hypot, pi, radians, sin
from pathlib import Path

LOOP, FPS, START = 8.0, 60, 4.1
YAW, PITCH = radians(-24), radians(18)
CX, CY = 552, 742
BOX = "36 86 1050 808"
WIDE, HIGH, DEEP = 500, 300, 340
SKY, IRIS, ORCHID = "#0a84ff", "#5e5ce6", "#bf5af2"
AMBER, CORAL, GREEN, INK, WHITE = "#ffb224", "#ff6b3d", "#22c36b", "#0c0d10", "#ffffff"
OPEN, RISE, SINK, SHUT = 0.42, 0.72, 7.0, 7.32

defs = []


def number(value, digits=1):
    text = f"{value:.{digits}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("", "-0") else text


def clamp(p):
    return min(1, max(0, p))


def smooth(p):
    p = clamp(p)
    return p * p * (3 - 2 * p)


def spring(x, speed=11.0, damping=7.0):
    return 0 if x <= 0 else 1 - exp(-damping * x) * (cos(speed * x) + damping / speed * sin(speed * x))


def ring(x, height, speed, damping):
    return 0 if x <= 0 else height * exp(-damping * x) * sin(speed * x)


def between(a, b, p):
    return a + (b - a) * p


def project(x, y, z):
    near = -x * sin(YAW) + z * cos(YAW)
    return x * cos(YAW) + z * sin(YAW), -y * cos(PITCH) + near * sin(PITCH)


def place(x, y, z):
    px, py = project(x, y, z)
    return CX + px, CY + py


FRONT = f"{cos(YAW):.5f} {-sin(YAW) * sin(PITCH):.5f} 0 {cos(PITCH):.5f}"
RIGHT = f"{-sin(YAW):.5f} {-cos(YAW) * sin(PITCH):.5f} 0 {cos(PITCH):.5f}"
FLAT = f"{cos(YAW):.5f} {-sin(YAW) * sin(PITCH):.5f} {sin(YAW):.5f} {cos(YAW) * sin(PITCH):.5f}"


def facing(matrix, at, content):
    return f'<g transform="matrix({matrix} {number(at[0], 2)} {number(at[1], 2)})">{content}</g>'


def simplify(times, values, tolerance):
    keep, stack = {0, len(times) - 1}, [(0, len(times) - 1)]
    while stack:
        a, b = stack.pop()
        worst, at = 1, None
        for i in range(a + 1, b):
            u = (times[i] - times[a]) / (times[b] - times[a])
            miss = max(abs(p + (q - p) * u - v) for p, q, v in zip(values[a], values[b], values[i])) / tolerance
            if miss > worst:
                worst, at = miss, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return sorted(keep)


def track(value, tolerance, write):
    count = round(LOOP * FPS)
    times = [i / count for i in range(count + 1)]
    values = [value((START + i / FPS) % LOOP) for i in range(count)]
    values.append(values[0])
    keep = simplify(times, values, tolerance)
    return (f'dur="{number(LOOP)}s" repeatCount="indefinite" values="{";".join(write(values[i]) for i in keep)}" '
            f'keyTimes="{";".join(number(times[i], 4) for i in keep)}"/>')


def animate(name, value, digits=1, tolerance=0.15):
    return f'<animate attributeName="{name}" ' + track(lambda t: (value(t),), tolerance, lambda v: number(v[0], digits))


def move(kind, value, digits=1, tolerance=0.12):
    return f'<animateTransform attributeName="transform" type="{kind}" ' + track(value, tolerance, lambda v: " ".join(number(x, digits) for x in v))


def shape(points, tolerance=0.15):
    write = lambda v: "M" + "L".join(f"{number(v[i])} {number(v[i + 1])}" for i in range(0, len(v), 2)) + "Z"
    return '<animate attributeName="d" ' + track(lambda t: [c for p in points(t) for c in p], tolerance, write)


def switch(name, value):
    return f'<animate attributeName="{name}" calcMode="discrete" ' + discrete(value)


def discrete(value):
    count = round(LOOP * FPS)
    values = [value((START + i / FPS) % LOOP) for i in range(count)]
    keep = [i for i in range(count) if i == 0 or values[i] != values[i - 1]]
    return (f'dur="{number(LOOP)}s" repeatCount="indefinite" values="{";".join(str(values[i]) for i in keep)}" '
            f'keyTimes="{";".join(number(i / count, 4) for i in keep)}"/>')


def colour(a, b, value):
    a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    write = lambda v: "#" + "".join(f"{round(between(x, y, clamp(v[0]))):02x}" for x, y in zip(a, b))
    return '<animate attributeName="fill" ' + track(lambda t: (value(t),), 0.01, write)


def rect(x, y, w, h, fill, r=0, more="", inside=""):
    tail = f">{inside}</rect>" if inside else "/>"
    return f'<rect x="{number(x)}" y="{number(y)}" width="{number(w)}" height="{number(h)}"' + (f' rx="{number(r)}"' if r else "") + f' fill="{fill}"{more}{tail}'


def path(d, fill, more="", inside=""):
    tail = f">{inside}</path>" if inside else "/>"
    return f'<path d="{d}" fill="{fill}"{more}{tail}'


def line(points):
    return "M" + "L".join(f"{number(x, 2)} {number(y, 2)}" for x, y in points) + "Z"


def gradient(name, stops, more='x2="0" y2="1"', kind="linear"):
    defs.append(f'<{kind}Gradient id="{name}" {more}>' + "".join(
        f'<stop offset="{s[0]}" stop-color="{s[1]}"' + (f' stop-opacity="{s[2]}"' if len(s) > 2 else "") + "/>" for s in stops) + f"</{kind}Gradient>")
    return f"url(#{name})"


def rounded(w, h, r, steps=9):
    points = []
    for cx, cy, first in ((w / 2 - r, h - r, 0), (-w / 2 + r, h - r, 90), (-w / 2 + r, r, 180), (w / 2 - r, r, 270)):
        for i in range(steps + 1):
            a = radians(first + 90 * i / steps)
            points.append((cx + r * cos(a), cy + r * sin(a), a))
    return points


def side(w, h, r, depth):
    points = rounded(w, h, r)
    vx, vy = project(0, 0, -depth)
    ux, uy = project(0, 0, -1)
    spots = [(project(x, y, 0), project(x + cos(a), y + sin(a), 0)) for x, y, a in points]
    flags = []
    for i, ((px, py), _) in enumerate(spots):
        (ax, ay), (bx, by) = spots[i - 1][0], spots[(i + 1) % len(spots)][0]
        flags.append((by - ay) * ux - (bx - ax) * uy < 0)
    if not any(flags) or all(flags):
        raise SystemExit("side: no silhouette")
    result = []
    for i, ((px, py), _) in enumerate(spots):
        before = flags[i - 1]
        if flags[i] and not before:
            result.append((px, py))
        if not flags[i] and before:
            qx, qy = spots[i - 1][0]
            result.append((qx, qy))
        result.append((px + vx, py + vy) if flags[i] else (px, py))
    return result


def opened(t, late=0):
    return spring(t - OPEN - late, 8.5, 7.6) * (t < SHUT + late) + (1 - clamp((t - SHUT - late) / .36) ** 2.2) * (t >= SHUT + late)


def raised(t):
    return spring(t - RISE, 6.8, 6.4) if t < SINK else 1 - smooth((t - SINK) / .46)


def lit(t):
    return smooth((t - 1.22) / .22) - smooth((t - 6.88) / .16)


def squash(t):
    ready = smooth((t - .16) / .2) * (1 - smooth((t - OPEN) / .1))
    return 1 - .035 * ready + ring(t - OPEN, .03, 17, 7) - ring(t - SHUT - .36, .05, 19, 9)


def flap(name, sign, angle):
    late = .05 if sign > 0 else 0

    def corners(t):
        a = radians(angle * opened(t, late))
        reach = WIDE / 2 - 1
        x, y = sign * (WIDE / 2 - reach * cos(a)), HIGH + reach * sin(a)
        return [project(*p) for p in ((sign * WIDE / 2, HIGH, DEEP / 2), (x, y, DEEP / 2), (x, y, -DEEP / 2), (sign * WIDE / 2, HIGH, -DEEP / 2))]

    def turned(t):
        c = corners(t)
        area = sum(c[i][0] * c[(i + 1) % 4][1] - c[(i + 1) % 4][0] * c[i][1] for i in range(4))
        return area * sign < 0
    d = line(corners(START))
    def face(fill, shown):
        look = f' stroke="{fill}" stroke-width="7" stroke-linejoin="round"'
        return f'<g>{switch("visibility", lambda t: "visible" if turned(t) == shown else "hidden")}{path(d, fill, look, shape(corners))}</g>'
    return (path(d, "none", ' stroke="#20232d" stroke-width="13" stroke-linejoin="round"', shape(corners))
            + f'<g transform="translate(0 -2.500)">{face("url(#lid)", False)}{face(f"url(#lining-{name})", True)}</g>')


def fan():
    blades = 7
    blade = "M9 -24C22 -46 22 -74 3 -92C-20 -93 -40 -86 -56 -73C-34 -70 -18 -52 -14 -25Z"
    speed = lambda t: 55 + 330 * smooth((t - .2) / .5) * (1 - smooth((t - 6.9) / 1))
    steps, total = [], 0
    for i in range(round(LOOP * FPS)):
        steps.append(total)
        total += speed(i / FPS) / FPS
    step = 360 / blades
    fit = round(total / step) * step / total
    turn = lambda t: steps[min(len(steps) - 1, round(t * FPS))] * fit
    count = round(LOOP * FPS)
    angles, wrap = [], 0
    for i in range(count + 1):
        t = START + i / FPS
        wrap = total * fit if t >= LOOP else 0
        angles.append(turn(t % LOOP) + wrap - turn(START))
    keep = simplify([i / count for i in range(count + 1)], [(a,) for a in angles], .6)
    spin = (f'<animateTransform attributeName="transform" type="rotate" dur="{number(LOOP)}s" repeatCount="indefinite" '
            f'values="{";".join(number(angles[i]) for i in keep)}" keyTimes="{";".join(number(i / count, 4) for i in keep)}"/>')
    glow = gradient("glow", ((0, "#ffd166"), (1, "#ff8a1f")), 'x2=".6" y2="1"')
    well = gradient("well", ((0, "#0a0b0e"), (1, "#1b1e27")))
    metal = gradient("blade", ((0, "#747b90"), (1, "#3c4152")), 'x2=".7" y2="1"')
    return (f'<circle r="121" fill="#1a1c24"/><circle r="112" fill="none" stroke="{glow}" stroke-width="11"/><circle r="104" fill="{well}"/>'
            f'<g>{spin}' + "".join(path(blade, metal, f' transform="rotate({number(i * step, 3)})"') for i in range(blades)) + "</g>"
            f'<circle r="29" fill="#2b2f3b"/><circle r="29" fill="none" stroke="#8a91a6" stroke-opacity=".5" stroke-width="2"/><circle r="10" fill="{AMBER}"/>')


def case():
    front = gradient("front", ((0, "#565c6e"), (.5, "#3f4453"), (1, "#2b2f3a")), 'x2=".5" y2="1"')
    flank = gradient("flank", ((0, "#2b2e39"), (1, "#15171d")), 'x2=".6" y2="1"')
    gradient("lid", ((0, "#6d748a"), (1, "#4b5162")), 'x2="1" y2="1"')
    w, h = WIDE, HIGH
    corner = lambda x, y, z: project(x, y, z)
    face = line([corner(-w / 2, 0, DEEP / 2), corner(w / 2, 0, DEEP / 2), corner(w / 2, h, DEEP / 2), corner(-w / 2, h, DEEP / 2)])
    wing = line([corner(w / 2, 0, DEEP / 2), corner(w / 2, 0, -DEEP / 2), corner(w / 2, h, -DEEP / 2), corner(w / 2, h, DEEP / 2)])
    round_ = lambda fill: f' stroke="{fill}" stroke-width="12" stroke-linejoin="round"'
    details = f'<g transform="translate(-52 -150)">{fan()}</g>'
    details += (f'<g transform="translate(172 -238)"><circle r="19" fill="#23262f"/><circle r="19" fill="none" stroke="#7d849a" stroke-width="2.500"/>'
                f'<path d="M0 -9V-1M-6.500 -5.500A9 9 0 1 0 6.500 -5.500" fill="none" stroke="{AMBER}" stroke-width="3.500" stroke-linecap="round"/></g>')
    details += "".join(rect(157, y, 30, 13, "#14161b", 3) + rect(161, y + 5, 22, 4, c, 1.5) for y, c in ((-188, "#4d9dff"), (-164, "#4d9dff"), (-140, "#c9cede")))
    details += "".join(rect(150, -84 + i * 15, 44, 6, "#1a1c23", 3) for i in range(4))
    vents = "".join(rect(70 + i * 26, -226, 11, 150, "#0b0c10", 5.5) for i in range(8))
    rim = line([corner(-w / 2, h, DEEP / 2), corner(w / 2, h, DEEP / 2), corner(w / 2, h, -DEEP / 2)])[:-1]
    feet = "".join(f'<ellipse cx="{number(x)}" cy="{number(y + 9)}" rx="26" ry="9" fill="#0b0c10"/>' for x, y in (corner(-w / 2 + 50, 0, DEEP / 2 - 12), corner(w / 2 - 40, 0, DEEP / 2 - 12), corner(w / 2 - 12, 0, -DEEP / 2 + 50)))
    return (feet + path(wing, flank, round_(flank)) + facing(RIGHT, corner(w / 2, 0, DEEP / 2), vents)
            + path(face, front, round_(front)) + facing(FRONT, corner(0, 0, DEEP / 2), details)
            + path(rim, "none", ' stroke="#a4abc0" stroke-width="2.500" stroke-linejoin="round" stroke-opacity=".75" transform="translate(0 -5)"'))


def inside():
    w = WIDE / 2 - 4
    a, b, c, e = (project(x, HIGH, z) for x, z in ((-w, DEEP / 2), (w, DEEP / 2), (w, -DEEP / 2), (-w, -DEEP / 2)))
    defs.append(f'<clipPath id="mouth">{path(line([a, b, c, e]), INK)}</clipPath>')
    down = project(0, -HIGH, 0)[1]
    drop = lambda p: (p[0], p[1] + down)
    back = gradient("back", ((0, IRIS), (.5, "#2b2a78"), (1, "#111127")))
    left = gradient("left", ((0, ORCHID), (.5, "#5b2a86"), (1, "#1a1026")))
    return f'<g clip-path="url(#mouth)">{path(line([e, c, drop(c), drop(e)]), back)}{path(line([a, e, drop(e), drop(a)]), left)}</g>'


MACW, MACH, MACD, CHIN = 446, 282, 22, 62
SCREEN = (-MACW / 2 + 11, -CHIN - MACH + 11, MACW - 22, MACH - 22)


def height(t):
    return HIGH - 8 - 400 * (1 - raised(t))


def mac():
    silver = gradient("silver", ((0, "#ffffff"), (.55, "#c9cdd8"), (1, "#8f95a6")), 'x2="1" y2=".7"')
    stand = gradient("stand", ((0, "#8d93a3"), (.35, "#dfe2ea"), (1, "#eef0f5")))
    wall = gradient("wall", ((0, SKY), (.55, IRIS), (1, ORCHID)), 'x2="1" y2="1"')
    stage = gradient("stage", ((0, "#7d7bff"), (1, "#c07bff")), 'x2="1" y2="0"')
    w = WIDE / 2 - 4
    plate = path(line([project(x, 0, z) for x, z in ((-w, DEEP / 2), (w, DEEP / 2), (w, -DEEP / 2), (-w, -DEEP / 2))]), stage)
    shade = facing(FLAT, project(0, 0, 0), '<ellipse cx="6" cy="10" rx="190" ry="74" fill="url(#under)"/>')
    foot = path(line(slab(150, 104, 10, 26)), silver) + facing(FLAT, project(0, 10, 0), rect(-75, -52, 150, 104, "#eef0f5", 26))
    neck = path(line([project(x, y, -4) for x, y in ((-38, 8), (38, 8), (31, CHIN + 20), (-31, CHIN + 20))]), stand)
    x, y, sw, sh = SCREEN
    defs.append(f'<clipPath id="screen">{rect(x, y, sw, sh, INK, 11)}</clipPath>')
    code = rect(x + 24, y + 30, 236, 186, "#12131c", 12) + rect(x + 24, y + 30, 236, 186, "none", 12, ' stroke="#fff" stroke-opacity=".22" stroke-width="1.500"')
    code += "".join(f'<circle cx="{number(x + 44 + i * 18)}" cy="{number(y + 48)}" r="6" fill="{c}"/>' for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")))
    rows = ((0, 74, "#ff7ab2"), (0, 128, "#e6e8f0"), (22, 104, "#6bdfff"), (22, 142, "#e6e8f0"), (22, 84, "#ffd166"), (0, 56, "#ff7ab2"))
    for i, (indent, long, c) in enumerate(rows):
        typed = lambda t, i=i, long=long: long * clamp((t - 1.35 - i * .26) / .24)
        code += rect(x + 44 + indent, y + 70 + i * 23, typed(START), 10, c, 5, "", animate("width", typed, 1, .6))
    dock = rect(-92, y + sh - 34, 184, 27, "#fff", 9, ' fill-opacity=".32"') + "".join(rect(-85 + i * 25, y + sh - 30, 19, 19, c, 5.5) for i, c in enumerate(("#2aa8ff", WHITE, CORAL, GREEN, "#ffd43b", "#1b1d26", "#ff5fa2")))
    swoosh = path(f"M{x} {y + 190}C{x + 120} {y + 60} {x + 240} {y + 260} {x + sw} {y + 40}V{y + sh}H{x}Z", WHITE, ' fill-opacity=".14"') + path(f"M{x} {y + 250}C{x + 150} {y + 130} {x + 300} {y + 290} {x + sw} {y + 130}V{y + sh}H{x}Z", WHITE, ' fill-opacity=".12"')
    off = f'<g>{animate("opacity", lambda t: 1 - lit(t), 2, .01)}{rect(x, y, sw, sh, "#0b0c12", 11)}</g>'.replace("<g>", f'<g opacity="{number(1 - lit(START), 2)}">')
    face = (rect(-MACW / 2, -CHIN - MACH, MACW, MACH, "#101116", 20) + f'<g clip-path="url(#screen)">{rect(x, y, sw, sh, wall)}{swoosh}{code}{dock}{off}</g>'
            + rect(-MACW / 2 + 1, -CHIN - MACH + 1, MACW - 2, MACH - 2, "none", 19, ' stroke="#fff" stroke-opacity=".55" stroke-width="2"'))
    body = f'<g transform="translate(0 {number(-CHIN * cos(PITCH), 2)})">{path(line(side(MACW, MACH, 20, MACD)), silver)}</g>'
    defs.append(f'<clipPath id="above">{path(line([(-700, -1000), project(-WIDE / 2, HIGH, DEEP / 2 + 60), project(-WIDE / 2, HIGH, DEEP / 2), project(WIDE / 2, HIGH, DEEP / 2), project(WIDE / 2, HIGH, -DEEP / 2), (700, -1000)]), INK)}</clipPath>')
    lift = lambda t: project(0, height(t), 0)
    seen = lambda t: "hidden" if t < OPEN or t > SHUT + .4 else "visible"
    return (f'<g clip-path="url(#above)"><g>{switch("visibility", seen)}{move("translate", lift)}{plate}{shade}{foot}{neck}'
            f'<g transform="translate({" ".join(number(v, 2) for v in project(0, 0, MACD / 2))})">{body}{facing(FRONT, (0, 0), face)}</g></g></g>')


def slab(w, d, h, r):
    top = [project(x, h, y - d / 2) for x, y, a in rounded(w, d, r)]
    low = [project(x, 0, y - d / 2) for x, y, a in rounded(w, d, r)]
    return hull(top + low)


def hull(points):
    points = sorted(set(points))
    def half(ps):
        out = []
        for p in ps:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out
    return half(points)[:-1] + half(points[::-1])[:-1]


PW, PH, PD, PR = 152, 310, 20, 31
GLASS = (-PW / 2 + 8, -PH + 8, PW - 16, PH - 16)


def weather(tap):
    x, y, w, h = GLASS
    night = lambda t: smooth((t - tap) / .55) * (t < 6.95)
    low = gradient("dusk", ((0, "#ffffff", 0), (1, "#ff9d6c", .95)))
    sun = lambda t: (0, between(y + 98, y + 330, night(t)))
    moon = lambda t: (0, between(y - 60, y + 98, spring(t - tap - .12, 8, 6) * (t < 6.95)))
    crescent = "M14 -34A36 36 0 1 0 34 14A30 30 0 0 1 14 -34Z"
    stars = "".join(f'<circle cx="{a}" cy="{number(y + b)}" r="{r}" fill="#fff"/>' for a, b, r in ((-46, 48, 3.5), (44, 40, 3), (-30, 150, 3), (50, 146, 3.5)))
    return (rect(x, y, w, h, "#2f9bff", 0, "", colour("#2f9bff", "#27247c", night)) + rect(x, y + 110, w, h - 110, low, 0, ' opacity=".55"')
            + f'<g opacity="0">{animate("opacity", night, 2, .02)}{stars}</g>'
            + f'<g>{move("translate", sun)}<circle r="37" fill="#ffd43b"/><circle r="50" fill="#ffd43b" opacity=".25"/></g>'
            + f'<g>{move("translate", moon)}{path(crescent, "#fff3c4")}</g>'
            + rect(x + 13, y + 178, w - 26, 92, "#fff", 18, ' fill-opacity=".28"')
            + "".join(rect(x + 26, y + 194 + i * 23, 28, 11, WHITE, 5.5) + rect(x + 64, y + 194 + i * 23, long, 11, c, 5.5) for i, (long, c) in enumerate(((44, "#ffd43b"), (32, "#8fe3ff"), (38, "#ffb38a")))))


def music(tap):
    x, y, w, h = GLASS
    on = lambda t: smooth((t - tap) / .14) * (t < 6.95)
    fill = gradient("music", ((0, "#ff8a4c"), (1, "#f0386b")))
    bars = ""
    for i, (tall, beats) in enumerate(((46, 5), (84, 7), (62, 6), (96, 8), (52, 5))):
        size = lambda t, tall=tall, beats=beats, i=i: 12 + tall * on(t) * (.55 + .45 * sin(beats * (t - tap) * 1.9 + i * 1.7))
        x0 = -52 + i * 23
        bars += rect(x0, y + 100 - size(START) / 2, 13, size(START), WHITE, 6.5, "", animate("height", size, 1, .8) + animate("y", lambda t, size=size: y + 100 - size(t) / 2, 1, .4))
    long = lambda t: 26 + (w - 80) * clamp((t - tap) / 2.2) * (t < 6.95)
    play = f'<g>{animate("opacity", lambda t: 1 - on(t), 2, .02)}{path("M-10 -16.500Q-10 -21 -6 -18.500L19 -3.500Q23 0 19 3.500L-6 18.500Q-10 21 -10 16.500Z", "#f0386b")}</g>'
    pause = f'<g opacity="0">{animate("opacity", on, 2, .02)}{rect(-15, -17, 11, 34, "#f0386b", 4)}{rect(4, -17, 11, 34, "#f0386b", 4)}</g>'
    return (rect(x, y, w, h, fill) + bars + rect(x + 18, y + 182, w - 36, 8, "#fff", 4, ' fill-opacity=".35"')
            + rect(x + 18, y + 182, long(START), 8, WHITE, 4, "", animate("width", long, 1, .6))
            + f'<g transform="translate(0 {number(y + 236)})"><circle r="34" fill="#fff"/>{play}{pause}</g>')


def chat(tap):
    x, y, w, h = GLASS
    def bubble(at, top, wide, high, mine, c):
        grow = lambda t: (spring(t - at, 13, 9) * (t < 6.95) if at else 1,)
        left = x + w - 12 - wide if mine else x + 12
        ox, oy = (left + wide if mine else left), y + top + high
        inner = rect(left - ox, -high, wide, high, c, 15) + "".join(rect(left - ox + 13, -high + 12 + i * 15, (wide - 26) * k, 7, WHITE if mine else "#a9b0bf", 3.5) for i, k in enumerate((1, .62)[:round((high - 12) / 15)]))
        if not at:
            return f'<g transform="translate({number(ox)} {number(oy)})">{inner}</g>'
        return f'<g transform="translate({number(ox)} {number(oy)})"><g transform="scale({number(grow(START)[0], 3)})">{move("scale", grow, 3, .006)}{inner}</g></g>'
    return (rect(x, y, w, h, "#f4f6fa") + rect(x, y, w, 46, WHITE) + bubble(0, 60, 84, 42, False, "#dfe4ec") + bubble(0, 112, 74, 27, True, GREEN)
            + bubble(tap + .1, 150, 92, 42, True, GREEN) + bubble(tap + .75, 202, 66, 27, False, "#dfe4ec")
            + rect(x + 12, y + 246, w - 58, 30, WHITE, 15, ' stroke="#d5dae4" stroke-width="2"') + f'<circle cx="{number(x + w - 28)}" cy="{number(y + 261)}" r="16" fill="{GREEN}"/>'
            + path(f"M{number(x + w - 28)} {number(y + 253)}V{number(y + 269)}M{number(x + w - 35)} {number(y + 260)}L{number(x + w - 28)} {number(y + 253)}L{number(x + w - 21)} {number(y + 260)}", "none", f' stroke="{WHITE}" stroke-width="3.500" stroke-linecap="round" stroke-linejoin="round"'))


HOME = (138, HIGH - 8 + CHIN + 42, MACD / 2 + 1)
FLY = .62
PHONES = (
    dict(name="weather", app=weather, spot=(-268, 0, 268), leave=1.62, back=6.4, tap=5.0, aim=(18, -70), agent=AMBER, size=1),
    dict(name="chat", app=chat, spot=(404, 0, 64), leave=1.98, back=6.2, tap=5.45, aim=(42, -41), agent=IRIS, size=1),
    dict(name="music", app=music, spot=(262, 0, 262), leave=2.34, back=6.0, tap=5.2, aim=(4, -66), agent=SKY, size=1.12),
)


def flight(p, t):
    return clamp((t - p["leave"]) / FLY) if t < p["back"] else 1 - clamp((t - p["back"]) / (FLY - .06))


def route(p, t):
    u = flight(p, t)
    out, along, down = 1 - (1 - u) ** 2.2, smooth(u), u ** 2.1
    x, z = between(HOME[0], p["spot"][0], along), between(HOME[2], p["spot"][2], out)
    y = between(HOME[1], 0, down) + 118 * sin(pi * u) * (1 - .35 * u)
    landed = t - p["leave"] - FLY
    if 0 < landed and t < p["back"]:
        y += abs(ring(landed, 20, 13, 7))
    return x, max(0, y), z


def scale(p, t):
    showing = spring(t - p["leave"] + .26, 14, 10) if t < p["back"] + .2 else 1 - smooth((t - p["back"] - FLY + .04) / .14)
    return max(0, showing) * between(.56, p["size"], smooth(flight(p, t)))


def cursor(p):
    tap = p["tap"]
    ax, ay = p["aim"]
    fx, fy = project(ax, -ay, 0)
    shown = lambda t: (max(0, spring(t - 3.25 - p["leave"] * .12, 12, 8)) * (1 - smooth((t - p["back"] + .3) / .2)),)
    def spot(t):
        near = smooth((t - tap + .5) / .42) - .55 * smooth((t - tap - .3) / .6)
        press = exp(-((t - tap) / .07) ** 2)
        drift = 5 * sin(2 * pi * (t + p["leave"] * 3) / 2)
        return fx + (1 - near) * 58 + 2 - press * 2, fy + (1 - near) * 34 + drift * (1 - near) - press * 4
    push = lambda t: (1 - .16 * exp(-((t - tap) / .07) ** 2),)
    arrow = "M0 0L11 39Q13 44 17 39L23 28L36 25Q42 23 37 19Z"
    pointer = (path(arrow, "#000", ' opacity=".18" transform="translate(4 7)" stroke="#000" stroke-width="7" stroke-linejoin="round"')
               + path(arrow, p["agent"], f' stroke="{WHITE}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"'))
    return f'<g>{move("translate", spot)}<g>{move("scale", shown, 3, .006)}<g>{move("scale", push, 3, .006)}{pointer}</g></g></g>'


def ripple(p):
    tap = p["tap"]
    grow = lambda t: (.2 + 1.1 * (1 - (1 - clamp((t - tap) / .5)) ** 2),)
    fade = lambda t: (t > tap) * .75 * (1 - clamp((t - tap) / .5))
    return (f'<g transform="translate({p["aim"][0]} {p["aim"][1]})"><g opacity="0">{animate("opacity", fade, 2, .02)}<g>{move("scale", grow, 3, .01)}'
            f'<circle r="34" fill="none" stroke="#fff" stroke-width="8"/><circle r="34" fill="{INK}" opacity=".16"/></g></g></g>')


def phone(p):
    x, y, w, h = GLASS
    name = p["name"]
    defs.append(f'<clipPath id="g-{name}">{rect(x, y, w, h, INK, PR - 8)}</clipPath>')
    thick = lambda t: side(PW, PH, PR, PD * smooth(flight(p, t) * 2.2))
    edge = path(line(thick(START)), "url(#rail)", "", shape(thick))
    glare = path(f"M{x} {y}H{x + w * .62}L{x} {y + h * .56}Z", "url(#glare)")
    face = (rect(-PW / 2, -PH, PW, PH, "#0d0e13", PR) + rect(-PW / 2 + 1.5, -PH + 1.5, PW - 3, PH - 3, "none", PR - 1.5, ' stroke="#c4c9d8" stroke-opacity=".8" stroke-width="2.500"')
            + f'<g clip-path="url(#g-{name})">{p["app"](p["tap"])}{ripple(p)}{glare}</g>' + rect(-23, y + 9, 46, 14, "#0d0e13", 7))
    lift = lambda t: place(*route(p, t))
    seen = lambda t: "visible" if p["leave"] - .26 < t < p["back"] + FLY + .12 and scale(p, t) > .07 else "hidden"
    def ground(t):
        rx, ry, rz = route(p, t)
        return place(rx, 0, rz)
    def dark(t):
        return smooth((flight(p, t) - .55) / .45) * clamp(1 - route(p, t)[1] / 300)
    shadow = (f'<g>{move("translate", ground)}<g opacity="1">{animate("opacity", dark, 2, .02)}{facing(FLAT, (0, 0), f"""<ellipse cx="22" cy="-6" rx="{number(PW * .8 * p["size"])}" ry="46" fill="url(#under)"/>""")}</g></g>')
    body = f'<g>{switch("visibility", seen)}{move("translate", lift)}<g>{move("scale", lambda t: (scale(p, t),), 3, .003)}{edge}{facing(FRONT, (0, 0), face)}{cursor(p)}</g></g>'
    return shadow, body


def draw():
    gradient("under", ((0, "#05060a", .55), (.5, "#05060a", .3), (1, "#05060a", 0)), "", "radial")
    gradient("floor", ((0, "#05060a", .5), (.6, "#05060a", .24), (1, "#05060a", 0)), "", "radial")
    gradient("rail", ((0, "#f1f3f8"), (.5, "#a7adbd"), (1, "#5d6374")), 'x2="1" y2="1"')
    gradient("glare", ((0, WHITE, .26), (1, WHITE, .04)), 'x2="1" y2="1"')
    gradient("lining-left", ((0, ORCHID), (1, "#7a4df0")), 'x2="1" y2="0"')
    gradient("lining-right", ((0, "#4f6bff"), (1, "#2aa0ff")), 'x2="1" y2="0"')
    interior, left, right, computer, box = inside(), flap("left", -1, 146), flap("right", 1, 160), mac(), case()
    shadows, bodies = zip(*(phone(p) for p in PHONES))
    ground = facing(FLAT, place(20, 0, -6), '<ellipse rx="372" ry="262" fill="url(#floor)"/>')
    foot = project(0, 0, DEEP / 2)[1]
    press = lambda t: (1 + (1 - squash(t)) * .5, squash(t))
    scene = (f'<g transform="translate({CX} {number(CY + foot)})"><g>{move("scale", press, 4, .0008)}<g transform="translate(0 {number(-foot)})">'
             f'{interior}{left}{computer}{box}{right}</g></g></g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{BOX}" width="{BOX.split()[2]}" height="{BOX.split()[3]}"><defs>{"".join(defs)}</defs>'
            f'{ground}{"".join(shadows)}{scene}{"".join(bodies)}</svg>')


if __name__ == "__main__":
    svg = draw()
    target = Path(__file__).with_name("hero.svg")
    target.write_text(svg)
    print(f"{target}: {len(svg.encode()) // 1000} KB")
