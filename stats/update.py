"""Refresh the activity calendar, trophies, open source and contest panels.

Runs every night on my server, with no GitHub login: it reads public GitHub and
LeetCode data, merges it into stats/data.json and redraws
four SVGs. Run with --offline to redraw from data.json without fetching.
"""
import datetime as dt, json, math, re, sys, urllib.parse, urllib.request
from collections import Counter
from pathlib import Path
from draw import *
from panels import contests

USER = "PearlGrell"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data.json"
FIRST_YEAR = 2025  # the website lists every year from this one on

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


def github(path):
    return request("https://api.github.com/" + path, headers={"Accept": "application/vnd.github+json"})


def search(kind, q, per_page=1, page=1):
    r = github(f"search/{kind}?" + urllib.parse.urlencode({"q": q, "per_page": per_page, "page": page}))
    if r["incomplete_results"]:
        raise RuntimeError("GitHub returned incomplete search results")
    return r


def fetch_calendar(data):
    # The calendar on the public profile page. The API only gives it to someone logged in.
    page = urllib.request.Request(f"https://github.com/users/{USER}/contributions",
                                  headers={"User-Agent": "profile-stats", "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(page, timeout=30) as r:
        html = r.read().decode()
    days = {}
    for cell in re.findall(r"<td[^>]*data-date[^>]*>", html):
        days[re.search(r'data-date="([\d-]+)"', cell)[1]] = int(re.search(r'data-level="([0-4])"', cell)[1])
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    if not total or len(days) < 360:
        raise RuntimeError(f"GitHub's contributions page has changed: found {len(days)} days")
    total = int(total[1].replace(",", ""))
    active = sum(v > 0 for v in days.values())
    known = sum(data["github"].get(d, 0) > 0 for d in days)
    print(f"GitHub: {total} contributions, {active} active days ({known} already known)")
    # If private contributions are hidden, GitHub reports far fewer. Keep the known days then.
    full = active >= known * 0.9
    for d, v in days.items():
        if full or v:
            data["github"][d] = v if full else max(v, data["github"].get(d, 0))
    if full:
        data["contributions"] = total
    else:
        print("Warning: private contributions look hidden, so the total was left alone")
    data["start"], data["end"] = min(days), max(days)
    return github(f"users/{USER}")["public_repos"]


def fetch_years(data):
    """Each calendar year's contributions, and its days from before the past year, for the website."""
    years = data.setdefault("years", {})
    for year in range(FIRST_YEAR, int(data["end"][:4]) + 1):
        page = urllib.request.Request(
            f"https://github.com/users/{USER}/contributions?from={year}-01-01&to={year}-12-31",
            headers={"User-Agent": "profile-stats", "X-Requested-With": "XMLHttpRequest"})
        with urllib.request.urlopen(page, timeout=30) as r:
            html = r.read().decode()
        total = re.search(rf"([\d,]+)\s+contributions?\s+in\s+{year}", html)
        if not total:
            raise RuntimeError(f"no total for {year} on GitHub's contributions page")
        # GitHub reports fewer when private contributions are hidden, so never go down.
        for cell in re.findall(r"<td[^>]*data-date[^>]*>", html):
            d, v = re.search(r'data-date="([\d-]+)"', cell)[1], int(re.search(r'data-level="([0-4])"', cell)[1])
            if d[:4] == str(year) and d < data["start"]:
                data["github"][d] = max(v, data["github"].get(d, 0))
        years[str(year)] = max(int(total[1].replace(",", "")), years.get(str(year), 0))
    print(f"GitHub by year: {years}")


def fetch_totals(data, public_repos):
    seen = {
        "commits": search("commits", f"author:{USER} is:public")["total_count"],
        "prs": search("issues", f"author:{USER} is:pr is:public")["total_count"],
        "repos": public_repos,
    }
    # Totals include private work this script cannot see, so only add new public work to them.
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
    for year in range(FIRST_YEAR, int(data["end"][:4]) + 1):
        r = request("https://leetcode.com/graphql", {
            "query": "query($u:String!,$y:Int){matchedUser(username:$u){userCalendar(year:$y){submissionCalendar}}}",
            "variables": {"u": USER, "y": year}}, {"Referer": "https://leetcode.com/"})
        for t, n in json.loads(r["data"]["matchedUser"]["userCalendar"]["submissionCalendar"]).items():
            fresh[dt.datetime.fromtimestamp(int(t), dt.timezone.utc).date().isoformat()] = int(n)
    data["leetcode"].update(fresh)
    print(f"LeetCode: {len(fresh)} active days")


def fetch_contest(data):
    r = request("https://leetcode.com/graphql", {
        "query": "query($u:String!){userContestRanking(username:$u){rating badge{name}}}",
        "variables": {"u": USER}}, {"Referer": "https://leetcode.com/"})["data"]["userContestRanking"]
    rating, badge = int(r["rating"]), (r["badge"] or {}).get("name")
    if rating < 1000 or badge not in ("Knight", "Guardian"):  # the sentence needs a title
        raise RuntimeError(f"unexpected contest ranking {r}")
    data["contest"] = {"rating": rating, "badge": badge}
    print(f"LeetCode contests: {badge}, {rating}")


# ---------- drawing ----------

SWEEP = ".w{animation:w 2.4s .4s linear backwards}@keyframes w{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0)}}"


def calendar(data):
    """A year as a seismograph: GitHub kicks up, LeetCode kicks down."""
    W, H, mid, half = 1000, 440, 278, 112
    start, end = dt.date.fromisoformat(data["start"]), dt.date.fromisoformat(data["end"])
    n = (end - start).days + 1
    step, up, down, months = W / n, "", "", ""
    both = gh = lc = solved = 0
    for i in range(n):
        d, x = start + dt.timedelta(days=i), i * step
        a, b = data["github"].get(d.isoformat(), 0), data["leetcode"].get(d.isoformat(), 0)
        solved += b
        both, gh, lc = both + bool(a and b), gh + bool(a and not b), lc + bool(b and not a)
        if a:
            up += f"M{x:.1f} {mid}v{-half * a / 4:.1f}h{step * .72:.1f}V{mid}Z"
        if b:
            down += f"M{x:.1f} {mid}v{half * math.sqrt(min(b, 36)) / 6:.1f}h{step * .72:.1f}V{mid}Z"
        if d.day == 1 and x < W - 34:
            months += text(d.strftime("%b"), x + 3, mid + half + 24, 19, INK, 76, 600)[0]
    total = both + gh + lc
    o = rect(0, 0, W, 2, INK) + text(f"Active {total} of {n} days", 540, 74, 40, INK, 80, 800)[0]
    o += text(f"Up is GitHub, {data['contributions']:,} contributions.", 540, 108, 22, DEEP, 76, 560)[0]
    o += text(f"Down is LeetCode, {solved:,} submissions.", 540, 136, 22, INK, 76, 560)[0]
    o += f'<g class="w">{rect(0, mid - 1, W, 2, INK)}<path d="{up}" fill="{RED}"/><path d="{down}" fill="{INK}"/></g>{months}'
    alt = (f"{total} active days in the last year: {gh + both} on GitHub, {lc + both} on LeetCode, {both} on both.")
    return svg(W, H, "GitHub and LeetCode activity", PAPER, o, SWEEP), alt


def short(n):
    return f"{n // 100 / 10:g}k" if n >= 1000 else str(n)


def rank(key, n):
    title, noun, limits = LIMITS[key]
    i = next((i for i, m in enumerate(limits) if n >= m), len(limits) - 1)
    return title, RANKS[i], f"{WORDS[i]} {noun}", short(n)


def trophies(data):
    W, H = 1000, 300
    o = rect(0, 0, W, 2, INK)
    cups = [rank(k, data["totals"][k]["total"]) for k in LIMITS]
    cups.append(("MultiLanguage", "S", "Rainbow Lang User", str(data["languages"])))
    for i, (title, r, name, value) in enumerate(cups):
        m = 118 + i * 191
        c, on = (RED, INK) if r[0] == "S" else (INK, WHITE)
        if r[0] == "S":  # laurel wreath
            for s in (-1, 1):
                for k in range(6):
                    a = math.radians(72 - k * 17)
                    px, py = m + s * 73 * math.cos(a), 98 + 66 * math.sin(a)
                    turn = math.degrees(math.atan2(-66 * math.cos(a), s * 73 * math.sin(a)))
                    for off in (-26, 26):
                        o += (f'<path transform="translate({px:.1f} {py:.1f}) rotate({turn+off:.1f})" '
                              f'd="M0 0Q8 -5.5 17 0Q8 5.5 0 0Z" fill="{INK}"/>')
        o += (f'<g transform="translate({m} -44)"><path d="M-33 96H-50C-52 122 -42 136 -23 139M33 96H50C52 122 42 136 23 139" fill="none" stroke="{c}" stroke-width="6"/>'
              f'<path d="M-39 80H39V88H34C34 130 22 152 6 158L5 164L9 180H20V187H29V200H-29V187H-20V180H-9L-5 164L-6 158C-22 152 -34 130 -34 88H-39Z" fill="{c}"/></g>')
        o += text(r, m, 86 if len(r) < 3 else 83, 36 if len(r) == 1 else 32 if len(r) == 2 else 26, on, 80, 900, "middle")[0]
        o += text(value, m, 224, 46, INK, 92, 860, "middle")[0]
        o += text(title, m, 250, 21, INK, 76, 680, "middle")[0] + text(name, m, 273, 18, GREY, 70, 540, "middle")[0]
    t = {k: rank(k, data["totals"][k]["total"]) for k in LIMITS}
    alt = (f"GitHub trophies: {t['commits'][3]} commits, {t['commits'][1]}. {t['prs'][3]} pull requests, {t['prs'][1]}. "
           f"{t['issues'][3]} issues, {t['issues'][1]}. {t['repos'][3]} repositories, {t['repos'][1]}. "
           f"{data['languages']} languages, secret trophy.")
    return svg(W, H, "GitHub trophies", PAPER, o), alt


def open_source(data):
    """Each name takes an area that follows its count, so its size follows the square root."""
    W, src = 1000, data["open_source"]
    n = src["more_projects"]
    word = "one two three four five six seven eight nine ten".split()[n - 1] if 0 < n <= 10 else str(n)
    cells = sorted(src["named"].items(), key=lambda kv: -kv[1]) + [(f"{word} more", src["more_prs"])]
    total = sum(c for _, c in cells)
    o, x, y, first = "", 30, 0, True
    for k, line in enumerate((f"{total} pull requests", "merged into other", "people\u2019s projects")):
        o += text(line, 730, 88 + k * 29, 27, WHITE, 78, 700)[0]
    for i, (name, c) in enumerate(cells):
        size = min(170, max(54, 34 * math.sqrt(c)))
        if i == 0:
            size = min(size, size * 560 / width(name, size, 74, 680))
        up = max(.42 * size, 18)
        w = width(name, size, 74, 680) + 8 + width(str(c), up, 80, 760)
        if i == 0:
            x, y = 30, 72 + .675 * size
        elif i == 1:
            x, y = 106, y + 122
        elif x + w > W - 30:
            x, y = 30, y + 86
        o += text(name, x, y, size, WHITE, 74, 680)[0] + text(str(c), x + w, y - .675 * (size - up), up, MUTE, 80, 760, "end")[0]
        x += w + 46
    alt = f"{total} open source PRs merged: " + ", ".join(f"{name} {c}" for name, c in cells) + "."
    return svg(W, round(y + 62), "Open source", INK, o), alt


def main():
    data = json.loads(DATA.read_text())
    if "--offline" not in sys.argv:
        repos = fetch_calendar(data)
        fetch_totals(data, repos)
        fetch_open_source(data)
        for fetch in (fetch_years, fetch_leetcode, fetch_contest):
            try:
                fetch(data)
            except Exception as e:  # LeetCode sometimes refuses servers, for one; keep the last known numbers
                print(f"Warning: {fetch.__name__} skipped: {e!r}")
        keep = min(data["start"], f"{FIRST_YEAR}-01-01")
        for k in ("github", "leetcode"):
            data[k] = {d: v for d, v in sorted(data[k].items()) if v and d >= keep}
    readme = (ROOT / "README.md").read_text()
    drawn = {"calendar": calendar(data), "trophies": trophies(data), "oss": open_source(data)}
    alt = re.search(r'src="assets/contests\.svg"[^>]*? alt="([^"]*)', readme)[1]
    c = data["contest"]
    drawn["contests"] = contests(**c), re.sub(r"^LeetCode [^.]*", f"LeetCode {c['badge']}, {c['rating']}", alt)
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
