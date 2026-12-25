"""Draw the panels. Run it after editing one; stats/update.py redraws the contests every night."""
import json, math
from draw import *

ASSETS = HERE.parent / "assets"
OUT = "cubic-bezier(.2,.7,.2,1)"
IN_OUT = "cubic-bezier(.65,0,.35,1)"
ARROW = '<path transform="translate({} {}) scale({})" d="M2 18 17 3M3 3H17V17" fill="none" stroke="{}" stroke-width="4.5"/>'


def name(s, x, y, size, measure, plate=False, delay=0):
    """Lettering that fills its line. Every ten seconds a wave passes through and widens each letter in turn."""
    frames, steps = [], 14
    for k in range(steps + 1):
        c = -.35 + 1.7 * k / steps
        frames.append(fitted(s, x, y, size, measure, [85 * math.exp(-((((i + .5) / len(s)) - c) / .2) ** 2) for i in range(len(s))]))
    rest = fitted(s, x, y, size, measure, [0] * len(s))
    css, ink = "", ""
    for i in range(len(s)):
        css += f"#l{i}{{animation:w{i} 10s {delay + 1.4}s linear infinite}}@keyframes w{i}{{0%,28%,100%{{d:path('{rest[i]}')}}"
        css += "".join(f"{28 * k / steps:.0f}%{{d:path('{frames[k][i]}')}}" for k in range(1, steps)) + "}"
        ink += f'<path id="l{i}" d="{rest[i]}"/>'
    css += (f".ink{{animation:print 1.1s {delay + .4}s {IN_OUT} backwards}}.red{{animation:print 1s {delay}s {IN_OUT} backwards}}"
            "@keyframes print{from{clip-path:polygon(-5% -40%,-3% -40%,-7% 150%,-9% 150%)}to{clip-path:polygon(-5% -40%,109% -40%,105% 150%,-9% 150%)}}")
    o = f'<defs><g id="n">{ink}</g></defs>'
    if plate:
        o += f'<g class="red"><use href="#n" x="{size*.011:.1f}" y="{size*.009:.1f}" fill="{RED}"/></g>'
    return o + f'<g class="ink"><use href="#n" fill="{INK}"/></g>', css


def first():
    o, css = name("Aryan", 30, 212, 262, 560)
    for i, line in enumerate(("Flutter, TypeScript, and", "a language called XIV")):
        o += text(line, 640, 174 + i * 36, 31, INK, 80, 640)[0]
    return svg(1000, 286, "Aryan", PAPER, o, css)


def last():
    o, css = name("TRIVEDI", 30, 262, 352, 938, True, .2)
    return svg(1000, 296, "Trivedi", PAPER, o, css)


def link(label):
    # GitHub sets lines 24px tall, so anything under 9% of the width leaves gaps on a phone.
    o, x = text(label, 30, 52, 31, INK, 76, 620)
    return svg(333, 92, label, PAPER, o + rect(30, 60, x - 30, 2, INK))


def row(title, note, w=1000):
    """A project's line, which links to its code. A narrower one leaves room for a demo() beside it."""
    o = rect(0, 0, w, 2, INK) + text(title, 30, 61, 48, INK, 56, 620)[0] + text(note, 330, 55, 24, INK, 74, 540)[0]
    return svg(w, 92, title, PAPER, o)


def demo():
    o, x = text("View live demo", 20, 55, 27, INK, 76, 700)
    return svg(220, 92, "View live demo", PAPER, rect(0, 0, 220, 2, INK) + o + rect(20, 62, x - 20, 2, INK))


def download():
    o, x = text("Download the app", 30, 50, 31, WHITE, 76, 700)
    return svg(1000, 92, "Download the app", INK, o + rect(30, 58, x - 30, 2, WHITE))


def opened(title, note, art, css, h=330):
    o = text(title, 30, 108, 92, WHITE, 84, 860)[0] + text(note, 30, 166, 24, WHITE, 74, 540)[0]
    return svg(1000, h, title, INK, o + ARROW.format(30, h - 66, 1.5, WHITE) + art, css)


def vibez():
    o = ""
    for i in range(23):
        h = 2.5 * (78 - i * 9 if i < 3 else 34 + 30 * (.5 + .5 * math.sin(i * 1.7)) + i % 4 * 7)
        low, beat = .28 + .3 * (.5 + .5 * math.sin(i * 2.4)), .55 + i * 7 % 5 * .13
        o += rect(540 + i * 18.2, 292 - h, 11.2, h, RED if i < 3 else WHITE,
                  'class="b k"' if i < 3 else f'class="b" style="--l:{low:.2f};animation-duration:{beat:.2f}s"')
    css = (".b{transform-box:fill-box;transform-origin:50% 100%;animation:b .6s ease-in-out infinite alternate}"
           ".k{animation:k .5s ease-out infinite}@keyframes b{to{transform:scaleY(var(--l))}}@keyframes k{to{transform:scaleY(.4)}}")
    return opened("Vibez", "Music rooms with a DJ, in sync", o, css)


def xiv():
    """program/main.xiv from the XIV repository, as committed."""
    lines = [[("(@nullable)", MUTE)], [("func", RED), ("<int> main() {", WHITE)],
             [("    let", RED), (" a<int> = 10;", WHITE)], [("    let", RED), (" b<int> = 20;", WHITE)],
             [("    let", RED), (" str<string> = ", WHITE), ('"hello world"', MUTE), (";", WHITE)],
             [("    for", RED), ("(a=10;a < 20; a++) {", WHITE)], [("        printf(a);", WHITE)], [("    }", WHITE)],
             [("    return", RED), (" a+b;", WHITE)], [("}", WHITE)]]
    o, css, at, total = "", "", 0, sum(len("".join(p for p, _ in l).strip()) for l in lines)
    for i, parts in enumerate(lines):
        n = len("".join(p for p, _ in parts))
        spans = "".join('<tspan fill="{}">{}</tspan>'.format(c, p.replace("<", "&lt;").replace(" ", "\u00a0")) for p, c in parts)
        o += f'<text class="c" x="540" y="{47 + i * 27}" style="animation-duration:{n * .03:.2f}s;animation-delay:{.4 + at * .03:.2f}s;animation-timing-function:steps({n})">{spans}</text>'
        at += len("".join(p for p, _ in parts).strip())
    css = ("text{font:17.5px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}.c{animation:type 1s backwards}"
           "@keyframes type{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0)}}")
    return opened("XIV", "My own language, in C++", o, css)


def contests(badge, rating):
    lines = [[f"{badge} on LeetCode at ", f"*{rating}", ". Three stars"], ["on CodeChef at ", "*1643", ". All India rank ", "*34"],
             ["in the Naukri Engineer\u2019s Ring of Honour 2025,"], ["and college champion in ", "*round 1", " of"],
             ["the 2026 one. ", "*53rd", " of more than 8,000"], ["in GSSoC 2025."]]
    o, css, n = "", "", 0
    gap = {True: 11, False: 0}
    for i, line in enumerate(lines):
        x, y = 170, 62 + i * 62
        for j, part in enumerate(line):
            if part[0] != "*":
                s = part.strip()
                x += 11 if part[0] == " " else 0
                t, x = text(s, x, y, 51, WHITE, 72, 520)
                o += t
                x += 11 if part[-1] == " " else 0
                continue
            s = part[1:]
            (_, b), (thin, _) = outline(s, 0, 0, 51, 138, 860), outline(s, 0, 0, 51, 50, 860)
            wide, _ = outline(s, x - b[0], y, 51, 138, 860)
            thin, _ = outline(s, x - b[0], y, 51, 50, 860)
            css += f"#n{n}{{animation:n{n} .9s {.5 + n * .25:.2f}s {OUT} backwards}}@keyframes n{n}{{from{{d:path('{thin}')}}to{{d:path('{wide}')}}}}"
            o += f'<path id="n{n}" d="{wide}" fill="{WHITE}"/>'
            x += b[2] - b[0] + 3
            n += 1
    return svg(1000, 430, "Contests", INK, o, css)


def languages():
    """Every language gets its share of the line."""
    share = [("Dart", 64), ("TypeScript", 22), ("Kotlin", 5.3), ("JavaScript", 4.1), ("7 more", 4.6)]
    o, x, css = text("In my public repos", 30, 66, 36, INK, 80, 800)[0], 30, ""
    for i, (label, pc) in enumerate(share):
        w = 940 * pc / 100
        fill = (INK, RED, GREY, MUTE, "#c3c9cf")[i]
        o += f'<g class="s" style="animation-delay:{.3 + i * .16:.2f}s">' + rect(x, 96, w - 4, 130, fill)
        if i < 2:
            size = 100 if i == 0 else 40
            o += text(label, x + 16, 208, size, WHITE if i == 0 else INK, 92 if i == 0 else 70, 860 if i == 0 else 760)[0]
            o += text(f"{pc}%", x + w - 20, 132, 30 if i == 0 else 26, WHITE if i == 0 else INK, 84, 760, "end")[0]
        o += "</g>"
        x += w
    x = 970
    for label, pc in reversed(share[2:]):
        t = f"{label} {pc}%" if label != "7 more" else label
        o += text(t, x, 262, 22, INK, 74, 600, "end")[0]
        w = width(t, 22, 74, 600)
        o += rect(x - w - 20, 247, 13, 13, {"Kotlin": GREY, "JavaScript": MUTE, "7 more": "#c3c9cf"}[label])
        x -= w + 44
    css = f".s{{animation:s .6s {OUT} backwards}}@keyframes s{{from{{clip-path:inset(0 100% 0 0)}}to{{clip-path:inset(0)}}}}"
    return svg(1000, 296, "Languages", PAPER, o, css)


if __name__ == "__main__":
    contest = json.loads((HERE / "data.json").read_text())["contest"]
    out = {"first": first(), "last": last(), "vibez": vibez(), "xiv": xiv(), "contests": contests(**contest), "languages": languages(),
           "marginalia": row("Marginalia", "A book reader you can ask questions, offline"),
           "archive": row("The Archive", "A blog for prose and poetry", 780),
           "synapse": row("Synapse", "A prompt, then an outline, then a draft", 780),
           "demo": demo(), "download": download()}
    out |= {f"link-{s.lower()}": link(s) for s in ("Website", "Resume", "LinkedIn", "LeetCode", "Instagram", "Email")}
    for key, image in out.items():
        (ASSETS / f"{key}.svg").write_text(image)
        print(key, len(image) // 1024, "KB")
