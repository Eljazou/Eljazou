#!/usr/bin/env python3
"""Render the SVG cards used by the profile README.

Data comes from the GitHub GraphQL API (needs GITHUB_TOKEN), or from a JSON
file passed with --data for local previews. No third-party dependencies.

Outputs (in assets/):
  banner.svg     pixel-font header with a generative "neural tree"
  dashboard.svg  language radar, top languages and a stats row
  roots.svg      footer: the last 52 weeks of contributions as roots + bars
"""
import argparse
import datetime as dt
import json
import math
import os
import random
import urllib.request
from xml.sax.saxutils import escape

LOGIN = os.environ.get("PROFILE_LOGIN", "Eljazou")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")

# Palette: night background, Moroccan red and green as the two signal colours.
BG = "#0a0c10"
PANEL = "#0f1318"
BORDER = "#222a35"
TEXT = "#e6edf3"
MUTED = "#7d8794"
BRANCH = "#3b434e"
RED = "#ff3b4a"
GREEN = "#22d37a"
# Ramp for the top-language bars, red to green.
RAMP = ["#ff3b4a", "#ff6a3d", "#f2a93b", "#b9d53f", "#5fd65c", "#22d37a"]
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"

# ---------------------------------------------------------------- pixel font
# 5x7 bitmap glyphs, one string per row, '#' = lit pixel.
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "J": ["..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    " ": ["....."] * 7,
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
    ">": [".....", "#....", ".##..", "...##", ".##..", "#....", "....."],
}


def pixel_text(text, x, y, px, fill, gap=1):
    """Return one <path> drawing text with the bitmap font, px = pixel size."""
    d = []
    cx = x
    for ch in text.upper():
        glyph = FONT.get(ch, FONT[" "])
        for r, row in enumerate(glyph):
            c = 0
            while c < 5:
                if row[c] == "#":
                    start = c
                    while c < 5 and row[c] == "#":
                        c += 1
                    w = (c - start) * px
                    d.append(f"M{cx + start * px} {y + r * px}h{w}v{px}h-{w}z")
                else:
                    c += 1
        cx += (5 + gap) * px
    return f'<path d="{"".join(d)}" fill="{fill}"/>', cx - x - gap * px


def svg_open(w, h, extra=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="{MONO}" {extra}>')


def fmt(n):
    return f"{n:,}".replace(",", " ")


# --------------------------------------------------------------------- data
QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    pullRequests { totalCount }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}
"""

IGNORED_LANGS = {"Batchfile", "Shell", "PowerShell", "Dockerfile", "Makefile",
                 "CMake", "Procfile", "Smarty", "Hack", "Roff", "C++", "C",
                 "Objective-C", "Swift", "Ruby", "Kotlin"}  # mostly build scaffolding


def fetch(token):
    body = json.dumps({"query": QUERY, "variables": {"login": LOGIN}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-readme-generator"})
    with urllib.request.urlopen(req) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(json.dumps(payload["errors"], indent=2))
    u = payload["data"]["user"]
    repos = u["repositories"]["nodes"]
    # Each repository counts once: its language mix is normalised before summing,
    # so one repo with a vendored framework can't drown out everything else.
    weights = {}
    for repo in repos:
        edges = [e for e in repo["languages"]["edges"] if e["node"]["name"] not in IGNORED_LANGS]
        total = sum(e["size"] for e in edges)
        for e in edges:
            weights[e["node"]["name"]] = weights.get(e["node"]["name"], 0) + e["size"] / total
    cc = u["contributionsCollection"]
    days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    return {
        "repos": u["repositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "prs": u["pullRequests"]["totalCount"],
        "commits": cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
        "contributions": cc["contributionCalendar"]["totalContributions"],
        "languages": weights,
        "days": days,
    }


# ------------------------------------------------------------------- banner
def grow_tree(rng, x, y, angle, length, width, depth, out):
    if depth == 0 or length < 4:
        out["tips"].append((x, y))
        return
    bend = rng.uniform(-0.25, 0.25)
    x2 = x + math.cos(angle) * length
    y2 = y - math.sin(angle) * length
    mx = (x + x2) / 2 + math.cos(angle + math.pi / 2) * length * bend
    my = (y + y2) / 2 - math.sin(angle + math.pi / 2) * length * bend
    vein = depth <= 5 and rng.random() < 0.38
    out["branches"].append((x, y, mx, my, x2, y2, width, vein))
    if depth <= 3 and rng.random() < 0.5:
        out["tips"].append((mx, my))
    n = 2 if rng.random() < 0.75 else 3
    spread = rng.uniform(0.42, 0.72)
    for i in range(n):
        off = spread * (i - (n - 1) / 2) * (2 if n == 2 else 1)
        grow_tree(rng, x2, y2, angle + off + rng.uniform(-0.18, 0.18),
                  length * rng.uniform(0.74, 0.86), max(width * 0.68, 0.6), depth - 1, out)


def banner(data):
    W, H = 1000, 280
    rng = random.Random(20031)
    tree = {"branches": [], "tips": []}
    grow_tree(rng, 800, H + 6, math.pi / 2, 58, 10, 8, tree)

    s = [svg_open(W, H)]
    s.append(f"""<defs>
<radialGradient id="halo" cx="0.81" cy="0.45" r="0.42"><stop offset="0" stop-color="{RED}" stop-opacity="0.13"/><stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>
<pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="0.8" fill="#ffffff" fill-opacity="0.06"/></pattern>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="frame"><rect width="{W}" height="{H}" rx="10"/></clipPath>
</defs>
<style>
.p{{animation:pulse 3.6s ease-in-out infinite}}
@keyframes pulse{{0%,100%{{opacity:.25}}50%{{opacity:1}}}}
.cur{{animation:blink 1.1s steps(1) infinite}}
@keyframes blink{{50%{{opacity:0}}}}
@media (prefers-reduced-motion: reduce){{.p,.cur{{animation:none}}}}
</style>
<g clip-path="url(#frame)">
<rect width="{W}" height="{H}" fill="{BG}"/>
<rect width="{W}" height="{H}" fill="url(#dots)"/>
<rect width="{W}" height="{H}" fill="url(#halo)"/>""")

    # Tree: grey limbs, then red veins on top, then glowing nodes.
    # Group limbs by rounded width so the file stays small.
    limbs = {}
    for (x, y, mx, my, x2, y2, w, _) in tree["branches"]:
        key = max(round(w * 2) / 2, 0.5)
        limbs.setdefault(key, []).append(f"M{x:.0f} {y:.0f}Q{mx:.0f} {my:.0f} {x2:.0f} {y2:.0f}")
    for w, parts in sorted(limbs.items(), reverse=True):
        s.append(f'<path d="{"".join(parts)}" stroke="{BRANCH}" stroke-width="{w}" fill="none" stroke-linecap="round"/>')
    veins = "".join(f"M{x:.0f} {y:.0f}Q{mx:.0f} {my:.0f} {x2:.0f} {y2:.0f}"
                    for (x, y, mx, my, x2, y2, w, v) in tree["branches"] if v)
    s.append(f'<path d="{veins}" stroke="{RED}" stroke-width="1.1" fill="none" '
             f'stroke-linecap="round" opacity="0.85" filter="url(#glow)"/>')
    rng2 = random.Random(7)
    nodes = []
    for (x, y) in tree["tips"]:
        if y < 10 or y > H - 30 or rng2.random() < 0.35:
            continue
        col = GREEN if rng2.random() < 0.5 else RED
        r = rng2.choice([1.4, 1.8, 2.2, 2.8])
        if rng2.random() < 0.16:
            delay = rng2.uniform(0, 3.6)
            nodes.append(f'<circle class="p" style="animation-delay:{delay:.2f}s" cx="{x:.1f}" cy="{y:.1f}" r="{r + 0.8}" fill="{col}"/>')
        else:
            nodes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{col}" opacity="{rng2.uniform(0.55, 1):.2f}"/>')
    s.append(f'<g filter="url(#glow)">{"".join(nodes)}</g>')

    # Left side: fade so text stays readable over the dots.
    s.append(f'<linearGradient id="fade"><stop offset="0" stop-color="{BG}" stop-opacity="0.7"/><stop offset="0.55" stop-color="{BG}" stop-opacity="0.5"/><stop offset="0.7" stop-color="{BG}" stop-opacity="0"/></linearGradient><rect width="{W}" height="{H}" fill="url(#fade)"/>')

    # HUD rules, like the margins of a data poster.
    s.append(f'<path d="M40 46H560M40 234H560" stroke="{BORDER}" stroke-width="1"/>')
    for i in range(27):
        s.append(f'<path d="M{40 + i * 20} 234v{6 if i % 5 == 0 else 3}" stroke="{BORDER}"/>')
    s.append(f'<text x="40" y="36" fill="{MUTED}" font-size="12" letter-spacing="1">~/eljazou $ whoami</text>')
    s.append(f'<text x="560" y="36" fill="{MUTED}" font-size="12" text-anchor="end">'
             f'repos {data["repos"]} · {fmt(data["contributions"])} contributions</text>')

    first, _ = pixel_text("ABDESSAMAD", 40, 74, 6, TEXT)
    second, w2 = pixel_text("EL JAZOULY", 40, 128, 6, TEXT)
    for part in (first, second):
        s.append(f'<g transform="translate(3 3)" opacity="0.55">{part.replace(TEXT, RED)}</g>')
        s.append(part)
    s.append(f'<rect class="cur" x="{40 + w2 + 10}" y="128" width="20" height="42" fill="{RED}"/>')
    s.append(f'<text x="40" y="200" fill="{GREEN}" font-size="17">Full-Stack Developer <tspan fill="{MUTED}">·</tspan> '
             f'Java / Spring <tspan fill="{MUTED}">·</tspan> AI Engineering</text>')
    s.append(f'<rect x="40" y="250" width="10" height="10" fill="{RED}"/>'
             f'<rect x="52" y="250" width="10" height="10" fill="{GREEN}"/>'
             f'<text x="72" y="260" fill="{TEXT}" font-size="13" letter-spacing="3">MOROCCO</text>')
    s.append(f'</g><rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="none" stroke="{BORDER}"/></svg>')
    return "\n".join(s)


# ---------------------------------------------------------------- dashboard
def dashboard(data, today):
    W, H = 1000, 470
    langs = sorted(data["languages"].items(), key=lambda kv: -kv[1])
    total = sum(v for _, v in langs) or 1
    top = [(k, v / total) for k, v in langs[:6]]

    s = [svg_open(W, H), f"""<defs><filter id="g" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{BG}" stroke="{BORDER}"/>"""]

    def card(x, y, w, h, title):
        s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{PANEL}" stroke="{BORDER}"/>')
        if title:
            s.append(f'<text x="{x + 20}" y="{y + 30}" fill="{GREEN}" font-size="13" letter-spacing="1">{escape(title)}</text>')

    # Radar of the top six languages, square-root scale.
    card(16, 16, 476, 300, "> language radar")
    cx, cy, R = 254, 166, 86
    n = max(len(top), 3)
    pts = lambda r_of: [(cx + r_of(i) * math.sin(2 * math.pi * i / n),
                         cy - r_of(i) * math.cos(2 * math.pi * i / n)) for i in range(n)]
    for ring in (0.25, 0.5, 0.75, 1):
        p = pts(lambda i: R * ring)
        s.append(f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in p)}" fill="none" stroke="{BORDER}"/>')
    for (a, b) in pts(lambda i: R):
        s.append(f'<path d="M{cx} {cy}L{a:.1f} {b:.1f}" stroke="{BORDER}"/>')
    peak = math.sqrt(top[0][1]) if top else 1
    vals = [math.sqrt(top[i][1]) / peak if i < len(top) else 0 for i in range(n)]
    p = pts(lambda i: R * max(vals[i], 0.04))
    s.append(f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in p)}" fill="{RED}" fill-opacity="0.18" stroke="{RED}" stroke-width="1.6"/>')
    for i, (a, b) in enumerate(p):
        s.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="3.2" fill="{GREEN}" filter="url(#g)"/>')
    for i, (a, b) in enumerate(pts(lambda i: R + 18)):
        if i >= len(top):
            continue
        anchor = "middle" if abs(a - cx) < 10 else ("start" if a > cx else "end")
        s.append(f'<text x="{a:.1f}" y="{b + 4:.1f}" fill="{TEXT}" font-size="12" text-anchor="{anchor}">{escape(top[i][0])}</text>')
    s.append(f'<text x="36" y="300" fill="{MUTED}" font-size="11">share of each repo\'s code, square-root scale</text>')

    # Top languages: stacked strip + one bar per language.
    card(508, 16, 476, 300, "> top languages")
    x0, wbar = 528, 436
    cur = x0
    s.append(f'<clipPath id="strip"><rect x="{x0}" y="58" width="{wbar}" height="10" rx="5"/></clipPath><g clip-path="url(#strip)">')
    for i, (name, share) in enumerate(top):
        w = wbar * share / sum(v for _, v in top)
        s.append(f'<rect x="{cur:.1f}" y="58" width="{w + 0.5:.1f}" height="10" fill="{RAMP[i]}"/>')
        cur += w
    s.append("</g>")
    for i, (name, share) in enumerate(top):
        y = 100 + i * 34
        s.append(f'<circle cx="{x0 + 5}" cy="{y - 4}" r="5" fill="{RAMP[i]}"/>')
        s.append(f'<text x="{x0 + 20}" y="{y}" fill="{TEXT}" font-size="13">{escape(name)}</text>')
        s.append(f'<text x="{x0 + wbar}" y="{y}" fill="{GREEN}" font-size="13" text-anchor="end">{share * 100:.1f}%</text>')
        s.append(f'<rect x="{x0}" y="{y + 7}" width="{wbar}" height="3" rx="1.5" fill="{BORDER}"/>')
        s.append(f'<rect x="{x0}" y="{y + 7}" width="{max(wbar * share / top[0][1], 3):.1f}" height="3" rx="1.5" fill="{RAMP[i]}"/>')
    s.append(f'<text x="528" y="300" fill="{MUTED}" font-size="11">updated {today}</text>')

    # Stats row.
    card(16, 332, 968, 122, "")
    stats = [("public repos", data["repos"]), ("commits · last 12 months", data["commits"]),
             ("pull requests", data["prs"]), ("stars earned", data["stars"])]
    for i, (label, val) in enumerate(stats):
        x = 40 + i * 242
        if i:
            s.append(f'<path d="M{x - 22} 356V430" stroke="{BORDER}"/>')
        s.append(f'<text x="{x}" y="370" fill="{MUTED}" font-size="12">{escape(label)}</text>')
        s.append(f'<text x="{x}" y="420" fill="{RED if i % 2 else GREEN}" font-size="36">{fmt(val)}</text>')
    s.append("</svg>")
    return "\n".join(s)


# -------------------------------------------------------------------- roots
def roots(data):
    W, H = 1000, 250
    days = data["days"][-364:]
    weeks = [sum(d["contributionCount"] for d in days[i:i + 7]) for i in range(0, len(days), 7)]
    weeks = weeks or [0]
    peak = max(weeks) or 1
    s = [svg_open(W, H), f"""<defs>
<linearGradient id="bar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{RED}"/><stop offset="1" stop-color="{RED}" stop-opacity="0.25"/></linearGradient>
<filter id="g" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="1.6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{BG}" stroke="{BORDER}"/>"""]
    base, top_h = 208, 110
    bw = (W - 80) / len(weeks)
    rng = random.Random(4)
    root_paths, bars, tips = [], [], []
    for i, c in enumerate(weeks):
        x = 40 + i * bw + bw / 2
        h = 3 + (c / peak) ** 0.75 * top_h
        bars.append(f'<rect x="{x - bw * 0.36:.1f}" y="{base - h:.1f}" width="{bw * 0.72:.1f}" height="{h:.1f}" fill="url(#bar)"/>')
        if c:
            tips.append(f'<circle cx="{x:.1f}" cy="{base - h:.1f}" r="1.8" fill="{GREEN}"/>')
            # A root from the trunk at the top down to this week's bar.
            ty = base - h
            root_paths.append(f"M500 0C500 {40 + rng.uniform(0, 20):.0f} {x:.1f} {ty - 60:.0f} {x:.1f} {ty:.1f}")
    s.append(f'<path d="{"".join(root_paths)}" stroke="{BRANCH}" stroke-width="0.9" fill="none" opacity="0.8"/>')
    s.append(f'<path d="M500 0V24" stroke="{BRANCH}" stroke-width="5"/>')
    s.extend(bars)
    s.append(f'<g filter="url(#g)">{"".join(tips)}</g>')
    s.append(f'<path d="M40 {base + 0.5}H{W - 40}" stroke="{BORDER}"/>')
    s.append(f'<text x="40" y="236" fill="{MUTED}" font-size="12">52 weeks of contributions</text>')
    s.append(f'<text x="{W - 40}" y="236" fill="{TEXT}" font-size="12" text-anchor="end">'
             f'<tspan fill="{RED}">{fmt(data["contributions"])}</tspan> in the last year · best week '
             f'<tspan fill="{GREEN}">{peak if max(weeks) else 0}</tspan></text>')
    s.append("</svg>")
    return "\n".join(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="JSON file with pre-fetched data (local preview)")
    ap.add_argument("--dump", help="also write the fetched data to this JSON file")
    args = ap.parse_args()
    if args.data:
        with open(args.data) as f:
            data = json.load(f)
    else:
        token = os.environ.get("GH_STATS_TOKEN") or os.environ["GITHUB_TOKEN"]
        data = fetch(token)
    if args.dump:
        with open(args.dump, "w") as f:
            json.dump(data, f, indent=1)
    today = dt.date.today().isoformat()
    os.makedirs(OUT, exist_ok=True)
    for name, svg in (("banner.svg", banner(data)), ("dashboard.svg", dashboard(data, today)),
                      ("roots.svg", roots(data))):
        with open(os.path.join(OUT, name), "w") as f:
            f.write(svg + "\n")
        print("wrote", name, len(svg), "bytes")


if __name__ == "__main__":
    main()
