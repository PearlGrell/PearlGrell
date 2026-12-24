"""Refresh the activity calendar, trophies and open source panels.

Reads public GitHub and LeetCode data, merges it into stats/data.json and redraws
three SVGs. Run with --offline to redraw from data.json without fetching.
"""
import datetime as dt, io, json, math, os, re, sys, urllib.parse, urllib.request
from collections import Counter
from pathlib import Path
import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

USER = "PearlGrell"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data.json"

INK, PANEL, EMPTY, LINE = "#101214", "#1a1d21", "#2a2f35", "#343a41"
WHITE, MUTE, RED, GOLD = "#f4f6f8", "#98a1ab", "#ff4a3d", "#ffb81c"

# Projects shown by name in the open source panel. Anything else counts under "more".
PROJECTS = {
    "yash159357/blyft": "Brevity",
    "may-tas/texteditingapp": "TextEditingApp",
    "techierahul17/urhired": "URHired",
    "palisadoesfoundation/talawa-admin": "Talawa Admin",
    "naveenkumar30838/housify": "Housify",
}

# Ranks and titles follow github.com/ryo-ma/github-profile-trophy (MIT).
RANKS = ["SSS", "SS", "S", "AAA", "AA", "A", "B"]
WORDS = ["God", "Deep", "Super", "Ultra", "Hyper", "High", "Middle"]
LIMITS = {
    "commits": ("Commits", "Committer", [4000, 2000, 1000, 500, 200, 100, 10]),
    "prs": ("PullRequest", "Puller", [1000, 500, 200, 100, 50, 20, 10]),
    "issues": ("Issues", "Issuer", [1000, 500, 200, 100, 50, 20, 10]),
    "repos": ("Repositories", "Repo Creator", [50, 45, 40, 35, 30, 20, 10]),
}


# ---------- fetching ----------

def request(url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    head = {"User-Agent": "profile-stats", "Content-Type": "application/json", **(headers or {})}
    with urllib.request.urlopen(urllib.request.Request(url, data, head), timeout=30) as r:
        return json.load(r)


def github(path, body=None):
    return request("https://api.github.com/" + path, body, {
        "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})


def search(kind, q, per_page=1, page=1):
    r = github(f"search/{kind}?" + urllib.parse.urlencode({"q": q, "per_page": per_page, "page": page}))
    if r["incomplete_results"]:
        raise RuntimeError("GitHub returned incomplete search results")
    return r


def fetch_calendar(data):
    r = github("graphql", {"query": """query($u:String!){user(login:$u){
        repositories(ownerAffiliations:OWNER,privacy:PUBLIC){totalCount}
        contributionsCollection{contributionCalendar{totalContributions
          weeks{contributionDays{date contributionLevel}}}}}}""", "variables": {"u": USER}})
    if r.get("errors"):
        raise RuntimeError(r["errors"])
    user = r["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    names = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
    days = {d["date"]: names.index(d["contributionLevel"]) for w in cal["weeks"] for d in w["contributionDays"]}
    active = sum(v > 0 for v in days.values())
    known = sum(data["github"].get(d, 0) > 0 for d in days)
    print(f"GitHub: {cal['totalContributions']} contributions, {active} active days ({known} already known)")
    # If private contributions are hidden, GitHub reports far fewer. Keep the known days then.
    full = active >= known * 0.9
    for d, v in days.items():
        if full or v:
            data["github"][d] = v if full else max(v, data["github"].get(d, 0))
    if full:
        data["contributions"] = cal["totalContributions"]
    else:
        print("::warning::Private contributions look hidden, so the total was left alone")
    data["start"], data["end"] = min(days), max(days)
    return user["repositories"]["totalCount"]


def fetch_totals(data, public_repos):
    seen = {
        "commits": search("commits", f"author:{USER} is:public")["total_count"],
        "prs": search("issues", f"author:{USER} is:pr is:public")["total_count"],
        "repos": public_repos,
    }
    # Totals include private work this job cannot see, so only add new public work to them.
    for k, n in seen.items():
        t = data["totals"][k]
        if t["public"] is not None:
            t["total"] += max(0, n - t["public"])
        t["public"] = max(n, t["public"] or 0)
    data["totals"]["issues"]["total"] = search("issues", f"author:{USER} is:issue is:public")["total_count"]


def fetch_open_source(data):
    q, items, page = f"author:{USER} is:pr is:merged is:public -user:{USER}", [], 1
    while True:
        r = search("issues", q, 100, page)
        items += r["items"]
        if len(items) >= r["total_count"] or not r["items"]:
            break
        page += 1
    repos = Counter(i["repository_url"].split("/repos/")[1].lower() for i in items)
    named = {label: repos.pop(repo, 0) for repo, label in PROJECTS.items()}
    data["open_source"] = {"named": named, "more_projects": len(repos), "more_prs": sum(repos.values())}


def fetch_leetcode(data):
    fresh = {}
    for year in sorted({data["start"][:4], data["end"][:4]}):
        r = request("https://leetcode.com/graphql", {
            "query": "query($u:String!,$y:Int){matchedUser(username:$u){userCalendar(year:$y){submissionCalendar}}}",
            "variables": {"u": USER, "y": int(year)}}, {"Referer": "https://leetcode.com/"})
        for t, n in json.loads(r["data"]["matchedUser"]["userCalendar"]["submissionCalendar"]).items():
            fresh[dt.datetime.fromtimestamp(int(t), dt.timezone.utc).date().isoformat()] = int(n)
    data["leetcode"].update(fresh)
    print(f"LeetCode: {len(fresh)} active days")


# ---------- drawing ----------

_faces = {}


def face(**axes):
    key = tuple(sorted(axes.items()))
    if key not in _faces:
        f = instantiateVariableFont(TTFont(HERE / "anybody.woff2"), axes)
        f.flavor = None
        b = io.BytesIO()
        f.save(b)
        _faces[key] = f, hb.Font(hb.Face(b.getvalue()))
    return _faces[key]


def outline(s, x, y, size, wdth, wght):
    """Path data and bounds for one kerned line of text."""
    f, h = face(wdth=wdth, wght=wght)
    buf = hb.Buffer()
    buf.add_str(s)
    buf.guess_segment_properties()
    hb.shape(h, buf, {"kern": True, "liga": True})
    glyphs, order, k = f.getGlyphSet(), f.getGlyphOrder(), size / f["head"].unitsPerEm
    path, box, cx = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip(".")), BoundsPen(glyphs), 0
    for i, q in zip(buf.glyph_infos, buf.glyph_positions):
        t = (k, 0, 0, -k, x + (cx + q.x_offset) * k, y - q.y_offset * k)
        g = glyphs[order[i.codepoint]]
        g.draw(TransformPen(path, t))
        g.draw(TransformPen(box, t))
        cx += q.x_advance
    return path.getCommands(), box.bounds


def text(s, x, y, size, fill, wdth, wght, anchor="start"):
    """Returns the SVG and the x where the text ends."""
    _, b = outline(s, 0, 0, size, wdth, wght)
    w = b[2] - b[0]
    d, b = outline(s, x - b[0] - {"start": 0, "middle": w / 2, "end": w}[anchor], y, size, wdth, wght)
    return f'<path d="{d}" fill="{fill}"/>', b[2]


def width(s, size, wdth, wght):
    _, b = outline(s, 0, 0, size, wdth, wght)
    return b[2] - b[0]


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" {extra}/>'


def svg(w, h, title, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f"<title>{title}</title>{body}</svg>\n")


def both_cell(x, y, s):
    return (f'<path d="M{x+2:.2f} {y:.2f}H{x+s:.2f}L{x:.2f} {y+s:.2f}V{y+2:.2f}Q{x:.2f} {y:.2f} {x+2:.2f} {y:.2f}Z" fill="{RED}"/>'
            f'<path d="M{x+s:.2f} {y:.2f}V{y+s-2:.2f}Q{x+s:.2f} {y+s:.2f} {x+s-2:.2f} {y+s:.2f}H{x:.2f}Z" fill="{GOLD}"/>')


def calendar(data):
    W, H, step, size, x0, y0 = 1000, 280, 17.75, 14.6, 31, 64
    start, end = dt.date.fromisoformat(data["start"]), dt.date.fromisoformat(data["end"])
    o, both, gh, lc, solved = rect(0, 0, W, H, PANEL), 0, 0, 0, 0
    for i in range((end - start).days + 1):
        d = start + dt.timedelta(days=i)
        x, y = x0 + i // 7 * step, y0 + i % 7 * step
        a, b = data["github"].get(d.isoformat(), 0), data["leetcode"].get(d.isoformat(), 0)
        solved += b
        if d.day == 1 and i // 7 < 52:
            o += text(d.strftime("%b"), x, y0 - 16, 23, MUTE, 78, 560)[0]
        if a and b:
            o += both_cell(x, y, size)
            both += 1
        elif a:
            o += rect(x, y, size, size, RED, f'rx="2" opacity="{(0, .46, .64, .82, 1)[a]}"')
            gh += 1
        elif b:
            o += rect(x, y, size, size, GOLD, f'rx="2" opacity="{.46 if b < 3 else .69 if b < 8 else .92:.2f}"')
            lc += 1
        else:
            o += rect(x, y, size, size, EMPTY, 'rx="2"')
    x = x0
    for label, col in ((f"GitHub {data['contributions']:,}", RED), (f"LeetCode {solved:,}", GOLD), ("both", None)):
        o += rect(x, H - 52, 18, 18, col, 'rx="2"') if col else both_cell(x, H - 52, 18)
        t, x1 = text(label, x + 28, H - 35, 26, WHITE, 80, 600)
        o, x = o + t, x1 + 34
    total = both + gh + lc
    o += text(f"{total} active days", W - 31, H - 35, 26, WHITE, 80, 600, "end")[0]
    alt = (f"{total} active days in the last year: {gh + both} on GitHub, {lc + both} on LeetCode, {both} on both.")
    return svg(W, H, "GitHub and LeetCode activity", o), alt


def short(n):
    return f"{n // 100 / 10:g}k" if n >= 1000 else str(n)


def rank(key, n):
    title, noun, limits = LIMITS[key]
    i = next((i for i, m in enumerate(limits) if n >= m), len(limits) - 1)
    return title, RANKS[i], f"{WORDS[i]} {noun}", short(n), "gold" if i < 5 else "silver"


def trophies(data):
    W, H = 1000, 330
    rainbow = ["#ff3b3b", "#ff9a1f", "#ffe03d", "#2fcf6b", "#2f8bff", "#a55cff"]
    metals = {"gold": (GOLD, "#c98500", "#ffe39a"), "silver": ("#cdd4db", "#8a949e", "#ffffff"),
              "rainbow": ("url(#rain)", "url(#rain)", "#ffffff")}
    o = rect(0, 0, W, H, INK)
    o += '<defs><linearGradient id="rain" gradientUnits="userSpaceOnUse" x1="842" y1="0" x2="926" y2="0">'
    o += "".join(f'<stop offset="{k/5:.1f}" stop-color="{c}"/>' for k, c in enumerate(rainbow)) + "</linearGradient></defs>"
    cups = [rank(k, data["totals"][k]["total"]) for k in LIMITS]
    cups.append(("MultiLanguage", "S", "Rainbow Lang User", str(data["languages"]), "rainbow"))
    for i, (title, r, name, value, metal) in enumerate(cups):
        x = 25 + i * 192
        m = x + 91
        c, d, l = metals[metal]
        o += f'<rect x="{x}" y="22" width="182" height="286" fill="none" stroke="{LINE}" stroke-width="2"/>'
        o += text(title, m, 58, 25, WHITE, 78, 720, "middle")[0]
        if r[0] == "S":  # laurel wreath
            for s in (-1, 1):
                for k in range(6):
                    a = math.radians(72 - k * 17)
                    px, py = m + s * 73 * math.cos(a), 142 + 66 * math.sin(a)
                    turn = math.degrees(math.atan2(-66 * math.cos(a), s * 73 * math.sin(a)))
                    for off in (-26, 26):
                        o += (f'<path transform="translate({px:.1f} {py:.1f}) rotate({turn+off:.1f})" '
                              f'd="M0 0Q8 -5.5 17 0Q8 5.5 0 0Z" fill="{rainbow[k] if metal == "rainbow" else d}"/>')
        o += (f'<path d="M{m-33} 96H{m-50}C{m-52} 122 {m-42} 136 {m-23} 139M{m+33} 96H{m+50}C{m+52} 122 {m+42} 136 {m+23} 139" fill="none" stroke="{d}" stroke-width="6" stroke-linejoin="round"/>'
              f'<path d="M{m-34} 88H{m+34}C{m+34} 130 {m+22} 152 {m+6} 158H{m-6}C{m-22} 152 {m-34} 130 {m-34} 88Z" fill="{c}"/>'
              f'<path d="M{m+14} 88H{m+34}C{m+34} 130 {m+22} 152 {m+6} 158H{m}C{m+12} 146 {m+16} 122 {m+14} 88Z" fill="#000" opacity=".16"/>'
              f'<path d="M{m-27} 94H{m-20}C{m-20} 118 {m-16} 134 {m-10} 146C{m-22} 136 {m-27} 116 {m-27} 94Z" fill="{l}" opacity=".6"/>'
              f'<rect x="{m-39}" y="79" width="78" height="10" rx="3" fill="{c}"/><rect x="{m-39}" y="79" width="78" height="3.5" rx="1.7" fill="{l}" opacity=".7"/>'
              f'<rect x="{m-10}" y="157" width="20" height="6" rx="3" fill="{c}"/><path d="M{m-5} 163H{m+5}L{m+9} 180H{m-9}Z" fill="{d}"/>'
              f'<rect x="{m-20}" y="179" width="40" height="8" rx="2" fill="{c}"/><rect x="{m-29}" y="187" width="58" height="13" rx="2" fill="{d}"/>')
        o += text(r, m, 130 if len(r) < 3 else 127, 36 if len(r) == 1 else 32 if len(r) == 2 else 27, INK, 80, 900, "middle")[0]
        o += text(name, m, 247, 20, MUTE, 70, 560, "middle")[0] + text(value, m, 288, 34, WHITE, 80, 800, "middle")[0]
    t = {k: rank(k, data["totals"][k]["total"]) for k in LIMITS}
    alt = (f"GitHub trophies: {t['commits'][3]} commits, {t['commits'][1]}. {t['prs'][3]} pull requests, {t['prs'][1]}. "
           f"{t['issues'][3]} issues, {t['issues'][1]}. {t['repos'][3]} repositories, {t['repos'][1]}. "
           f"{data['languages']} languages, secret trophy.")
    return svg(W, H, "GitHub trophies", o), alt


def open_source(data):
    W, H, src = 1000, 330, data["open_source"]
    n = src["more_projects"]
    word = "one two three four five six seven eight nine ten".split()[n - 1] if 0 < n <= 10 else str(n)
    cells = sorted(src["named"].items(), key=lambda kv: -kv[1]) + [(f"{word} more", src["more_prs"])]
    total = sum(c for _, c in cells)
    o = rect(0, 0, W, H, INK) + text(f"{total} open source PRs merged", 30, 82, 56, WHITE, 82, 860)[0]
    for i, row in enumerate((cells[:3], cells[3:])):
        x, y = 30, 182 + i * 92
        ws = [width(name, 54, 74, 640) + 8 + width(str(c), 29, 80, 760) for name, c in row]
        gap = (W - 60 - sum(ws)) / (len(row) - 1)
        for (name, c), w in zip(row, ws):
            o += text(name, x, y, 54, WHITE, 74, 640)[0] + text(str(c), x + w, y - 24, 29, GOLD, 80, 760, "end")[0]
            x += w + gap
    alt = f"{total} open source PRs merged: " + ", ".join(f"{name} {c}" for name, c in cells) + "."
    return svg(W, H, "Open source", o), alt


def main():
    data = json.loads(DATA.read_text())
    if "--offline" not in sys.argv:
        repos = fetch_calendar(data)
        fetch_totals(data, repos)
        fetch_open_source(data)
        try:
            fetch_leetcode(data)
        except Exception as e:  # LeetCode sometimes refuses servers; keep the last known days
            print(f"::warning::LeetCode not updated: {e!r}")
        for k in ("github", "leetcode"):
            data[k] = {d: v for d, v in sorted(data[k].items()) if v and d >= data["start"]}
    readme = (ROOT / "README.md").read_text()
    drawn = {"calendar": calendar(data), "trophies": trophies(data), "oss": open_source(data)}
    for name, (image, alt) in drawn.items():
        readme, n = re.subn(rf'(src="assets/{name}\.svg"[^>]*? alt=")[^"]*', lambda m: m[1] + alt, readme)
        if n != 1:
            raise RuntimeError(f"README should show {name}.svg once, found {n}")
        print(f"{name}: {alt}")
    for name, (image, _) in drawn.items():
        (ROOT / "assets" / f"{name}.svg").write_text(image)
    (ROOT / "README.md").write_text(readme)
    DATA.write_text(json.dumps(data, indent=1) + "\n")


if __name__ == "__main__":
    main()
