#!/usr/bin/env python3
"""Render the SVG cards used by the profile README.

Data comes from the GitHub GraphQL API (needs GITHUB_TOKEN), or from a JSON
file passed with --data for local previews. No third-party dependencies.

Outputs (in assets/):
  banner.svg     pixel-font header with a generative "neural tree"
  dashboard.svg  language radar, top languages and a stats row
  roots.svg      footer: the last 52 weeks of contributions as roots + bars
  signal.svg     contribution grid swept by an animated red signal
  icons/, headers/, projects/   animated icons, section titles, project cards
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
PIN_LANG = "Java"  # shown first in the language cards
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
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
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
.sig{{animation:flow 2.8s linear infinite}}
@keyframes flow{{to{{stroke-dashoffset:-93}}}}
@keyframes blink{{50%{{opacity:0}}}}
@media (prefers-reduced-motion: reduce){{.p,.cur,.sig{{animation:none}}}}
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
    # Bright pulses that run up the veins, like signals through a network.
    s.append(f'<path class="sig" d="{veins}" stroke="#ffd1d5" stroke-width="1.6" fill="none" '
             f'stroke-linecap="round" stroke-dasharray="3 90"/>')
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
    s.append(f'<text x="40" y="200" fill="{RED}" font-size="17">$</text>')
    s.append(typing(60, 200, ["Full-Stack Developer", "Java / Spring Boot engineer",
                              "building AI agents with MCP", "Flutter + React on the side",
                              "open to a PFE internship"], 17, 10.2, GREEN))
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
    # The headline language always leads the cards, whatever the daily numbers say.
    langs = [kv for kv in langs if kv[0] == PIN_LANG] + [kv for kv in langs if kv[0] != PIN_LANG]
    top = [(k, v / total) for k, v in langs[:6]]
    top_share = max((v for _, v in top), default=1)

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
    peak = math.sqrt(top_share)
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
        s.append(f'<rect x="{x0}" y="{y + 7}" width="{max(wbar * share / top_share, 3):.1f}" height="3" rx="1.5" fill="{RAMP[i]}"/>')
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


# ------------------------------------------------------------------- typing
def typing(x, y, phrases, size, cw, fill, type_s=0.065, hold=1.7, del_s=0.03, gap=0.35):
    """Type and delete each phrase in turn, with a block cursor. Pure SMIL."""
    frames = []  # (time, phrase index, visible chars)
    t = 0.0
    for i, ph in enumerate(phrases):
        n = len(ph)
        for k in range(n + 1):
            frames.append((t, i, k)); t += type_s
        t += hold
        for k in range(n - 1, -1, -1):
            frames.append((t, i, k)); t += del_s
        t += gap
    total = t
    times = ";".join(f"{f[0] / total:.5f}" for f in frames)
    out = []
    for i, ph in enumerate(phrases):
        widths = ";".join(f"{(f[2] * cw if f[1] == i else 0):.1f}" for f in frames)
        out.append(f'<clipPath id="ty{i}"><rect x="{x}" y="{y - size}" height="{size + 6}" width="0">'
                   f'<animate attributeName="width" dur="{total:.2f}s" repeatCount="indefinite" '
                   f'calcMode="discrete" keyTimes="{times}" values="{widths}"/></rect></clipPath>')
        out.append(f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" textLength="{len(ph) * cw:.1f}" '
                   f'lengthAdjust="spacingAndGlyphs" clip-path="url(#ty{i})">{escape(ph)}</text>')
    xs = ";".join(f"{x + f[2] * cw + 2:.1f}" for f in frames)
    out.append(f'<rect y="{y - size + 2}" width="{cw:.1f}" height="{size + 2}" fill="{fill}" opacity="0.8">'
               f'<animate attributeName="x" dur="{total:.2f}s" repeatCount="indefinite" calcMode="discrete" '
               f'keyTimes="{times}" values="{xs}"/></rect>')
    return "".join(out)


# -------------------------------------------------------------------- icons
# Each icon is drawn on a 24x24 grid and animates on its own.
GLOW = ('<filter id="ig" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="0.8" '
        'result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')


def _blink(dur, begin=0, values="1;0.2;1"):
    return f'<animate attributeName="opacity" values="{values}" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/>'


def icon_server():
    racks = "".join(f'<rect x="3" y="{3 + i * 6.5}" width="18" height="5" rx="1.2" fill="none" stroke="{TEXT}" stroke-width="1.2"/>'
                    f'<circle cx="17.5" cy="{5.5 + i * 6.5}" r="1.1" fill="{GREEN if i != 1 else RED}">{_blink(1.2, i * 0.3)}</circle>'
                    f'<path d="M6 {5.5 + i * 6.5}h6" stroke="{MUTED}" stroke-width="1"/>' for i in range(3))
    return racks


def icon_neural():
    L = [[(4, 6), (4, 12), (4, 18)], [(12, 4), (12, 12), (12, 20)], [(20, 9), (20, 15)]]
    edges = "".join(f'M{a[0]} {a[1]}L{b[0]} {b[1]}' for la, lb in zip(L, L[1:]) for a in la for b in lb)
    out = f'<path d="{edges}" stroke="{BRANCH}" stroke-width="0.8"/>'
    out += (f'<path d="M4 12L12 4L20 9" stroke="{RED}" stroke-width="1.2" fill="none" stroke-dasharray="4 30">'
            f'<animate attributeName="stroke-dashoffset" values="0;-34" dur="1.6s" repeatCount="indefinite"/></path>')
    k = 0
    for layer in L:
        for (x, y) in layer:
            out += f'<circle cx="{x}" cy="{y}" r="2" fill="{GREEN if k % 2 else RED}">{_blink(1.6, k * 0.18)}</circle>'
            k += 1
    return out


def icon_phone():
    out = (f'<rect x="5" y="2.5" width="10" height="19" rx="2" fill="none" stroke="{TEXT}" stroke-width="1.2"/>'
           f'<path d="M8.5 19h3" stroke="{MUTED}" stroke-width="1.2" stroke-linecap="round"/>'
           f'<rect x="7" y="5" width="6" height="11" rx="0.6" fill="{GREEN}" opacity="0.25"/>')
    for i, r in enumerate((3, 5.5)):
        out += (f'<path d="M{16.5 + i * 0.5} {9 - r / 2}a{r} {r} 0 0 1 0 {r + 3}" fill="none" stroke="{RED}" '
                f'stroke-width="1.2" stroke-linecap="round">{_blink(1.4, i * 0.35, "0;1;0")}</path>')
    return out


def icon_radar():
    out = "".join(f'<circle cx="12" cy="12" r="{r}" fill="none" stroke="{BRANCH}" stroke-width="1"/>' for r in (3.5, 7, 10.5))
    out += (f'<path d="M12 12L12 1.5A10.5 10.5 0 0 1 21 6.8Z" fill="{GREEN}" opacity="0.35">'
            f'<animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="2.4s" repeatCount="indefinite"/></path>'
            f'<circle cx="16" cy="8" r="1.6" fill="{RED}">{_blink(2.4, 0, "0;1;0.1;0")}</circle>'
            f'<circle cx="12" cy="12" r="1.3" fill="{TEXT}"/>')
    return out


def icon_terminal():
    return (f'<rect x="2" y="4" width="20" height="16" rx="2" fill="none" stroke="{TEXT}" stroke-width="1.2"/>'
            f'<path d="M2 8h20" stroke="{BRANCH}" stroke-width="1"/>'
            f'<circle cx="4.5" cy="6" r="0.8" fill="{RED}"/><circle cx="7" cy="6" r="0.8" fill="{GREEN}"/>'
            f'<path d="M5.5 11.5l3 2.5-3 2.5" fill="none" stroke="{GREEN}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="10.5" y="15.5" width="5" height="1.6" fill="{RED}"><animate attributeName="opacity" values="1;0" '
            f'dur="1s" calcMode="discrete" repeatCount="indefinite"/></rect>')


def icon_wheel():
    return (f'<circle cx="12" cy="12" r="9" fill="none" stroke="{TEXT}" stroke-width="1.6"/>'
            f'<g><animateTransform attributeName="transform" type="rotate" values="-25 12 12;25 12 12;-25 12 12" dur="2.2s" repeatCount="indefinite"/>'
            f'<path d="M3.5 11h17M12 12v8.5" stroke="{RED}" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="12" cy="12" r="2.6" fill="{BG}" stroke="{GREEN}" stroke-width="1.4"/></g>')


def icon_bank():
    cols = "".join(f'<rect x="{5 + i * 4.2}" y="10" width="1.8" height="8" fill="{TEXT}"/>' for i in range(4))
    return (f'<path d="M3 9L12 3.5L21 9Z" fill="none" stroke="{TEXT}" stroke-width="1.3" stroke-linejoin="round"/>'
            f'{cols}<path d="M3 20h18" stroke="{TEXT}" stroke-width="1.6"/>'
            f'<circle cx="12" cy="7" r="1.2" fill="{GREEN}">{_blink(1.5)}</circle>'
            f'<path d="M3 22h18" stroke="{RED}" stroke-width="1" stroke-dasharray="3 3">'
            f'<animate attributeName="stroke-dashoffset" values="0;-6" dur="0.6s" repeatCount="indefinite"/></path>')


def icon_eye():
    return (f'<path d="M2 12C5 6.5 19 6.5 22 12C19 17.5 5 17.5 2 12Z" fill="none" stroke="{TEXT}" stroke-width="1.3"/>'
            f'<circle cx="12" cy="12" r="3.4" fill="none" stroke="{GREEN}" stroke-width="1.4"/>'
            f'<circle cx="12" cy="12" r="1.4" fill="{RED}"/>'
            f'<rect x="2" y="11.5" width="20" height="1" fill="{RED}" opacity="0.7">'
            f'<animate attributeName="y" values="6;17.5;6" dur="2s" repeatCount="indefinite"/></rect>')


def icon_invoice():
    lines = "".join(f'<path d="M7 {8 + i * 3}h{10 - (i % 2) * 4}" stroke="{MUTED}" stroke-width="1.2">{_blink(2, i * 0.25, "0.3;1;0.3")}</path>' for i in range(3))
    return (f'<path d="M5 2.5h10l4 4V21.5H5Z" fill="none" stroke="{TEXT}" stroke-width="1.3" stroke-linejoin="round"/>'
            f'<path d="M15 2.5v4h4" fill="none" stroke="{TEXT}" stroke-width="1.1"/>{lines}'
            f'<path d="M8 18.5l2 1.8 4-4" fill="none" stroke="{GREEN}" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="9" '
            f'stroke-dashoffset="9"><animate attributeName="stroke-dashoffset" values="9;0;0;9" keyTimes="0;0.3;0.85;1" dur="2.4s" repeatCount="indefinite"/></path>')


def icon_bag():
    return (f'<path d="M4.5 8h15l-1.3 13H5.8Z" fill="none" stroke="{TEXT}" stroke-width="1.3" stroke-linejoin="round"/>'
            f'<path d="M8.5 10V6.5a3.5 3.5 0 0 1 7 0V10" fill="none" stroke="{RED}" stroke-width="1.3"/>'
            f'<path d="M12 13.2l.9 1.9 2 .3-1.5 1.4.4 2-1.8-1-1.8 1 .4-2-1.5-1.4 2-.3Z" fill="{GREEN}">'
            f'<animateTransform attributeName="transform" type="rotate" from="0 12 16" to="360 12 16" dur="4s" repeatCount="indefinite"/></path>')


def icon_flag():
    star = "M12 7.6l1.05 3.25h3.4l-2.75 2 1.05 3.25L12 14.1l-2.75 2 1.05-3.25-2.75-2h3.4Z"
    return (f'<rect x="1" y="4" width="22" height="16" rx="1.5" fill="#c1272d"/>'
            f'<path d="{star}" fill="none" stroke="#006233" stroke-width="1.2" stroke-linejoin="round"/>')


ICONS = {"server": icon_server, "neural": icon_neural, "phone": icon_phone, "radar": icon_radar,
         "terminal": icon_terminal, "wheel": icon_wheel, "bank": icon_bank, "eye": icon_eye,
         "invoice": icon_invoice, "bag": icon_bag, "flag": icon_flag}


def icon_file(name):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<defs>{GLOW}</defs><g filter="url(#ig)">{ICONS[name]()}</g></svg>')


# ------------------------------------------------------------ section heads
def header(title):
    W, H = 1000, 64
    px = 4
    tw = len(title) * 6 * px - px
    x0 = (W - tw) / 2
    glyphs, _ = pixel_text(title, x0, 18, px, TEXT)
    shadow = glyphs.replace(TEXT, RED)
    left, right = x0 - 28, x0 + tw + 28
    out = [svg_open(W, H), f'<defs>{GLOW}</defs><style>.d{{animation:run 3s linear infinite}}'
           f'@keyframes run{{to{{stroke-dashoffset:-120}}}}'
           f'@media (prefers-reduced-motion: reduce){{.d{{animation:none}}}}</style>',
           f'<g transform="translate(2 2)" opacity="0.5">{shadow}</g>{glyphs}']
    for (a, b, sign) in ((40, left, 1), (right, W - 40, -1)):
        out.append(f'<path d="M{a} 32H{b}" stroke="{BORDER}" stroke-width="1"/>')
        out.append(f'<path class="d" d="M{a if sign > 0 else b} 32H{b if sign > 0 else a}" stroke="{RED}" '
                   f'stroke-width="2" stroke-dasharray="14 106" filter="url(#ig)"/>')
    for cx, col in ((left + 8, GREEN), (right - 8, GREEN), (40, RED), (W - 40, RED)):
        out.append(f'<circle cx="{cx}" cy="32" r="3" fill="{col}" filter="url(#ig)"/>')
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------ project cards
PROJECTS = [
    ("simulation-f1", "wheel", "F1 race where every car is steered by forces, with rivals trained by neuroevolution. Playable online.", ["JavaScript", "p5.js", "neuroevolution"]),
    ("ebank_ms_app", "bank", "Online bank as microservices, with an AI agent that answers through MCP tools on web, Discord and Telegram.", ["Spring Cloud", "Spring AI", "Angular"]),
    ("eljazouly_app", "phone", "Multi-platform app with auth, notes and a fully local AI assistant that reads PDFs. No API keys.", ["Flutter", "Supabase", "Ollama"]),
    ("iaperformance", "eye", "Office video analysis: person tracking, gaze orientation, discussion periods and an engagement score.", ["Python", "computer vision", "ML"]),
    ("pfa-facturation", "invoice", "FacturaPro: invoices with VAT modes, e-signature, PDF + QR, approval workflow and dashboards.", ["React", "Redux", "Firebase"]),
    ("lsshopping", "bag", "Trilingual cosmetics store (Arabic RTL, French, English) with cash-on-delivery orders in MAD.", ["React", "Tailwind", "Firestore"]),
]


def wrap(text, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur]


def project_card(i, name, icon, desc, tags):
    W, H = 480, 170
    per = 2 * (W - 2 + H - 2)
    accent = RED if i % 2 == 0 else GREEN
    out = [svg_open(W, H), f'<defs>{GLOW}</defs><style>.b{{animation:loop 6s linear infinite;animation-delay:-{i * 0.9:.1f}s}}'
           f'@keyframes loop{{to{{stroke-dashoffset:-{per}}}}}'
           f'@media (prefers-reduced-motion: reduce){{.b{{animation:none}}}}</style>',
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="10" fill="{PANEL}" stroke="{BORDER}"/>',
           f'<rect class="b" x="1" y="1" width="{W - 2}" height="{H - 2}" rx="10" fill="none" stroke="{accent}" '
           f'stroke-width="2" stroke-dasharray="70 {per - 70}" filter="url(#ig)"/>',
           f'<g transform="translate(22 20) scale(1.5)" filter="url(#ig)">{ICONS[icon]()}</g>',
           f'<text x="72" y="45" fill="{TEXT}" font-size="19" font-weight="bold">{escape(name)}</text>',
           f'<text x="{W - 22}" y="44" fill="{MUTED}" font-size="12" text-anchor="end">open ↗</text>']
    for k, line in enumerate(wrap(desc, 58)[:3]):
        out.append(f'<text x="22" y="{82 + k * 18}" fill="{MUTED}" font-size="12.5">{escape(line)}</text>')
    x = 22
    for j, t in enumerate(tags):
        w = len(t) * 7 + 18
        col = GREEN if j % 2 == 0 else RED
        out.append(f'<rect x="{x}" y="132" width="{w}" height="22" rx="11" fill="{col}" fill-opacity="0.1" stroke="{col}" stroke-opacity="0.5"/>'
                   f'<text x="{x + w / 2}" y="147" fill="{col}" font-size="11.5" text-anchor="middle">{escape(t)}</text>')
        x += w + 8
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------- signal grid
LEVELS = ["#151a21", "#123524", "#1a6b42", "#22a35e", GREEN]


def signal(data):
    """Contribution grid that a red signal sweeps through, lighting up each active day."""
    days = data["days"][-371:]
    if not days:
        days = [{"date": dt.date.today().isoformat(), "contributionCount": 0}]
    first = dt.date.fromisoformat(days[0]["date"])
    first -= dt.timedelta(days=(first.weekday() + 1) % 7)  # back to Sunday
    cells = {}
    for d in days:
        day = dt.date.fromisoformat(d["date"])
        col, row = (day - first).days // 7, (day.weekday() + 1) % 7
        cells[(col, row)] = d["contributionCount"]
    ncol = max(c for c, _ in cells) + 1
    counts = sorted(v for v in cells.values() if v)
    q = [counts[int(len(counts) * f)] for f in (0.25, 0.5, 0.75)] if counts else [1, 2, 3]

    def level(v):
        return 0 if v == 0 else 1 + sum(v > t for t in q)

    step, size = 16, 12
    x0, y0 = (1000 - ncol * step) / 2 + 2, 56
    W, H = 1000, y0 + 7 * step + 44
    T, sweep = 16.0, 0.86
    order = []
    for c in range(ncol):
        rows = range(7) if c % 2 == 0 else range(6, -1, -1)
        order += [(c, r) for r in rows]
    N = len(order)
    style, rects = [], []
    for k, (c, r) in enumerate(order):
        x, y = x0 + c * step, y0 + r * step
        if (c, r) not in cells:
            continue
        v = cells[(c, r)]
        lv = level(v)
        if lv == 0:
            rects.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="2.5" fill="{LEVELS[0]}"/>')
            continue
        t = 100 * sweep * k / (N - 1)
        style.append(f'@keyframes k{k}{{0%,{t:.2f}%{{fill:{LEVELS[lv]}}}{t + 0.3:.2f}%{{fill:#ffffff}}'
                     f'{t + 1.2:.2f}%{{fill:{RED}}}{min(t + 6, 97):.2f}%,97%{{fill:#3a1418}}100%{{fill:{LEVELS[lv]}}}}}'
                     f'.k{k}{{animation:k{k} {T}s linear infinite}}')
        rects.append(f'<rect class="k{k}" x="{x}" y="{y}" width="{size}" height="{size}" rx="2.5" fill="{LEVELS[lv]}"/>')
    path = "M" + "L".join(f"{x0 + c * step + size / 2} {y0 + r * step + size / 2}" for c, r in order)
    total = data["contributions"]
    out = [svg_open(W, H), f'<defs>{GLOW}<filter id="hg" x="-100%" y="-100%" width="300%" height="300%">'
           f'<feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>',
           f'<style>{"".join(style)}@media (prefers-reduced-motion: reduce){{rect{{animation:none!important}}}}</style>',
           f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{BG}" stroke="{BORDER}"/>',
           f'<text x="{x0}" y="34" fill="{GREEN}" font-size="13" letter-spacing="1">&gt; signal.trace(last_year)</text>',
           f'<text x="{x0 + ncol * step - 4}" y="34" fill="{MUTED}" font-size="12" text-anchor="end">'
           f'<tspan fill="{RED}">{fmt(total)}</tspan> contributions · {sum(1 for v in cells.values() if v)} active days</text>']
    out += rects
    out.append(f'<g filter="url(#hg)"><rect x="-7" y="-7" width="14" height="14" rx="3" fill="{RED}">'
               f'<animateMotion dur="{T}s" repeatCount="indefinite" path="{path}" keyPoints="0;1;1" keyTimes="0;{sweep};1" calcMode="linear"/>'
               f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;{sweep};{sweep + 0.01};1" dur="{T}s" repeatCount="indefinite"/></rect></g>')
    lx = x0 + ncol * step - 4 - 5 * 16
    out.append(f'<text x="{lx - 8}" y="{H - 18}" fill="{MUTED}" font-size="11" text-anchor="end">less</text>')
    for i, c in enumerate(LEVELS):
        out.append(f'<rect x="{lx + i * 16}" y="{H - 28}" width="{size}" height="{size}" rx="2.5" fill="{c}"/>')
    out.append(f'<text x="{lx + 5 * 16 + 4}" y="{H - 18}" fill="{MUTED}" font-size="11">more</text>')
    out.append(f'<text x="{x0}" y="{H - 18}" fill="{MUTED}" font-size="11">one red signal sweeps the year and fires every active day</text>')
    out.append("</svg>")
    return "\n".join(out)


# ------------------------------------------------------------------- avatar
def load_avatar():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatar.json")) as f:
        return json.load(f)


def runs_path(rows, ch, px, ox, oy):
    """One path covering every pixel of colour `ch`, merged into horizontal runs."""
    d = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x] == ch:
                st = x
                while x < len(row) and row[x] == ch:
                    x += 1
                d.append(f"M{ox + st * px} {oy + y * px}h{(x - st) * px}v{px}h-{(x - st) * px}z")
            else:
                x += 1
    return "".join(d)


def avatar(data):
    """Pixel-art portrait as a 'player select' card with idle animations."""
    av = load_avatar()
    rows, pal = av["rows"], av["palette"]
    gw, gh = len(rows[0]), len(rows)
    px = 5
    W = gw * px + 40
    ox, oy = 20, 62
    H = oy + gh * px + 78
    filled = {(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c != "."}
    # Outline: empty cells touching the character, drawn as glowing neon pixels.
    edge_top = [(x, y) for y in range(gh) for x in range(gw) if (x, y) not in filled and
                any((x + a, y + b) in filled for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    out_rows = [["."] * gw for _ in range(gh)]
    for (x, y) in edge_top:
        out_rows[y][x] = "o"
    out_rows = ["".join(r) for r in out_rows]
    s = [svg_open(W, H), f'<defs>{GLOW}<filter id="ng" x="-20%" y="-20%" width="140%" height="140%">'
         f'<feGaussianBlur stdDeviation="2.4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
         f'<pattern id="pd" width="10" height="10" patternUnits="userSpaceOnUse"><rect width="1.4" height="1.4" fill="#fff" fill-opacity="0.07"/></pattern>'
         f'<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{GREEN}" stop-opacity="0"/>'
         f'<stop offset="1" stop-color="{GREEN}" stop-opacity="0.22"/></linearGradient>'
         f'<clipPath id="card"><rect width="{W}" height="{H}" rx="10"/></clipPath></defs>',
         f'<style>.bob{{animation:bob 2.4s steps(1) infinite}}@keyframes bob{{50%{{transform:translateY({px}px)}}}}'
         f'.blink{{animation:bl 4.6s steps(1) infinite}}@keyframes bl{{0%,93%{{opacity:0}}94%,97%{{opacity:1}}98%{{opacity:0}}}}'
         f'.neon{{animation:nf 3.2s linear infinite}}@keyframes nf{{0%,100%{{fill:{RED}}}50%{{fill:{GREEN}}}}}'
         f'.ns{{animation:ns 3.2s linear infinite}}@keyframes ns{{0%,100%{{stroke:{RED};stroke-dashoffset:0}}50%{{stroke:{GREEN}}}100%{{stroke-dashoffset:-{2 * (W + H)}}}}}'
         f'.sc{{animation:sc 3.5s linear infinite}}@keyframes sc{{from{{transform:translateY(-60px)}}to{{transform:translateY({H}px)}}}}'
         f'.fl{{animation:fl 4s ease-in-out infinite}}@keyframes fl{{0%{{transform:translateY(0);opacity:0}}20%{{opacity:1}}100%{{transform:translateY(-70px);opacity:0}}}}'
         f'.gl{{animation:gl 5s linear infinite}}@keyframes gl{{0%,80%{{opacity:0}}84%{{opacity:1}}90%,100%{{opacity:0}}}}'
         f'@media (prefers-reduced-motion: reduce){{.bob,.blink,.neon,.ns,.sc,.fl,.gl{{animation:none}}}}</style>',
         f'<g clip-path="url(#card)"><rect width="{W}" height="{H}" fill="{BG}"/><rect width="{W}" height="{H}" fill="url(#pd)"/>']
    # Floating red/green pixels behind the character.
    rng = random.Random(11)
    for i in range(14):
        x = rng.randint(8, W - 12)
        y = rng.randint(oy + 40, oy + gh * px - 10)
        col = RED if i % 2 else GREEN
        s.append(f'<rect class="fl" style="animation-delay:-{rng.uniform(0, 4):.2f}s" x="{x}" y="{y}" width="4" height="4" fill="{col}" opacity="0.8"/>')
    title, tw = pixel_text("PLAYER 1", 0, 0, 3, TEXT)
    s.append(f'<g transform="translate({(W - tw) / 2:.0f} 22)">{title}</g>')
    s.append(f'<path d="M20 52H{W - 20}" stroke="{BORDER}"/>')
    s.append('<g class="bob">')
    s.append(f'<path class="neon" d="{runs_path(out_rows, "o", px, ox, oy)}" fill="{RED}" opacity="0.9" filter="url(#ng)"/>')
    for ch, col in pal.items():
        d = runs_path(rows, ch, px, ox, oy)
        if d:
            s.append(f'<path d="{d}" fill="{col}"/>')
    # Blink: eyelids cover the eyes for a moment.
    lids = "".join(f'<rect x="{ox + (ex - 1) * px}" y="{oy + ey * px}" width="{3 * px}" height="{px}"/>' for ex, ey in av["eyes"])
    s.append(f'<g class="blink" fill="{pal["e"]}">{lids}</g>')
    # Glint across both lenses.
    for (x0, y0, x1, y1) in av["lenses"]:
        s.append(f'<path class="gl" d="M{ox + (x0 + 2) * px} {oy + (y1 - 1) * px}l{px * 3} -{px * 4}h{px}l-{px * 3} {px * 4}z" fill="#ffffff" opacity="0"/>')
    s.append("</g>")
    s.append(f'<rect class="sc" x="0" y="0" width="{W}" height="60" fill="url(#scan)"/>')
    # Name plate + XP bar driven by real data.
    by = oy + gh * px + 14
    s.append(f'<rect x="20" y="{by}" width="{W - 40}" height="52" rx="6" fill="{PANEL}" stroke="{BORDER}"/>')
    s.append(f'<text x="32" y="{by + 21}" fill="{TEXT}" font-size="13" font-weight="bold">ABDESSAMAD</text>')
    s.append(f'<text x="{W - 32}" y="{by + 21}" fill="{GREEN}" font-size="12" text-anchor="end">LVL {data["repos"]}</text>')
    bw = W - 64
    xp = min(1.0, data["contributions"] / 365)
    s.append(f'<rect x="32" y="{by + 31}" width="{bw}" height="8" rx="2" fill="{BORDER}"/>')
    s.append(f'<rect x="32" y="{by + 31}" width="{max(bw * xp, 4):.0f}" height="8" rx="2" fill="{RED}">'
             f'<animate attributeName="width" values="0;{max(bw * xp, 4):.0f}" dur="1.6s" fill="freeze"/></rect>')
    s.append(f'<text x="32" y="{by + 50}" fill="{MUTED}" font-size="9.5">XP {data["contributions"]} / 365 contributions</text>')
    s.append(f'</g><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="10" fill="none" stroke="{BORDER}"/>'
             f'<rect class="ns" x="1" y="1" width="{W - 2}" height="{H - 2}" rx="10" fill="none" stroke="{RED}" stroke-width="2" '
             f'stroke-dasharray="60 {2 * (W + H) - 60}" filter="url(#ig)"/></svg>')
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
    files = {"banner.svg": banner(data), "dashboard.svg": dashboard(data, today),
             "roots.svg": roots(data), "signal.svg": signal(data),
             "avatar.svg": avatar(data)}
    for name in ICONS:
        files[f"icons/{name}.svg"] = icon_file(name)
    for key, title in (("about", "ABOUT ME"), ("stack", "TECH STACK"), ("activity", "LANGUAGES + ACTIVITY"),
                       ("projects", "FEATURED PROJECTS"), ("contact", "CONTACT")):
        files[f"headers/{key}.svg"] = header(title)
    for i, proj in enumerate(PROJECTS):
        files[f"projects/{proj[0]}.svg"] = project_card(i, *proj)
    for name, svg in files.items():
        path = os.path.join(OUT, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(svg + "\n")
        print("wrote", name, len(svg), "bytes")

if __name__ == "__main__":
    main()
