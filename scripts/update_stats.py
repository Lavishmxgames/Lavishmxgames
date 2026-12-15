"""Refreshes the GitHub stats card of the profile README.

Reads the owner's repositories with the STATS_TOKEN secret (a read-only token), keeps only
aggregate numbers (repositories, commits, language shares) and rewrites data/stats.json plus the
two SVG cards, but only when the numbers changed.

It never prints repository names: the workflow log of a public repository is public.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

OWNER = os.environ.get("PROFILE_OWNER", "Lavishmxgames")
ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"

NAVY_DEEP, NAVY, STEEL, STEEL_LIGHT = "#07142b", "#0e284a", "#324666", "#4d617c"
LAVENDER, TEXT, MUTED = "#a18caf", "#e8ecf4", "#9fb0c8"
FONT = "'Segoe UI','Helvetica Neue',Arial,sans-serif"
MONO = "'Cascadia Code','SFMono-Regular',Consolas,monospace"


def frame(w, h, body, title, desc):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">'
        f'<title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>'
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{NAVY_DEEP}"/>'
        f'<stop offset="1" stop-color="{NAVY}"/></linearGradient></defs>'
        f'<style>@keyframes in{{from{{opacity:0}}to{{opacity:1}}}}@keyframes cyc{{0%{{opacity:0}}3%{{opacity:1}}25%{{opacity:1}}28%{{opacity:0}}100%{{opacity:0}}}}</style>'
        f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="16" fill="url(#bg)" stroke="{STEEL}" stroke-width="2"/>'
        f'<g style="animation: in .9s ease-out both">{body}</g></svg>'
    )


def title(x0, text):
    return (f'<text x="{x0}" y="46" font-family="{FONT}" font-size="22" font-weight="700" fill="{TEXT}">{escape(text)}</text>'
            f'<rect x="{x0}" y="54" width="36" height="3" rx="1.5" fill="{LAVENDER}"/>')


def dims(mobile):
    return (480, 24, 48) if mobile else (900, 44, 100)  # width, x0, wrap chars


LANG_COLORS = ["#a18caf", "#6f8fc4", "#4d617c", "#c3b4d1", "#8aa4d6", "#7a6b8a", "#324666"]


def stats_card(mobile, data):
    w, x0, _ = dims(mobile)
    d = data
    nums = [(str(d["repos"]), "repositories"), (str(d["commits"]), "commits"), (str(len(d["languages"]) - (1 if d["languages"][-1][0] == "Other" else 0)), "languages")]
    b = title(x0, "GitHub stats")
    col = (w - 2 * x0) / 3
    for i, (n, lab) in enumerate(nums):
        x = x0 + i * col
        b += f'<text x="{x}" y="{108 if not mobile else 104}" font-family="{FONT}" font-size="{38 if not mobile else 30}" font-weight="700" fill="{LAVENDER}">{n}</text>'
        b += f'<text x="{x}" y="{132 if not mobile else 126}" font-family="{FONT}" font-size="15" fill="{MUTED}">{lab}</text>'
    y = 172 if not mobile else 164
    b += f'<text x="{x0}" y="{y}" font-family="{FONT}" font-size="14" font-weight="600" fill="{LAVENDER}">TOP LANGUAGES</text>'
    y += 14
    bw = w - 2 * x0
    b += f'<clipPath id="bar"><rect x="{x0}" y="{y}" width="{bw}" height="12" rx="6"/></clipPath><g clip-path="url(#bar)">'
    x = float(x0)
    for i, (name, p) in enumerate(d["languages"]):
        seg = bw * p / 100
        b += f'<rect x="{x:.1f}" y="{y}" width="{seg:.1f}" height="12" fill="{LANG_COLORS[i % len(LANG_COLORS)]}"/>'
        x += seg
    b += '</g>'
    y += 36
    cols = 2 if mobile else 4
    cw = bw / cols
    for i, (name, p) in enumerate(d["languages"]):
        cx = x0 + (i % cols) * cw
        cy = y + (i // cols) * 26
        b += f'<circle cx="{cx + 6:.1f}" cy="{cy - 5}" r="6" fill="{LANG_COLORS[i % len(LANG_COLORS)]}"/>'
        b += f'<text x="{cx + 20:.1f}" y="{cy}" font-family="{FONT}" font-size="14.5" fill="{TEXT}">{escape(name)} <tspan fill="{MUTED}">{p}%</tspan></text>'
    rows = (len(d["languages"]) + cols - 1) // cols
    h = y + rows * 26 + 14
    return frame(w, h, b, "GitHub stats", f"{d['repos']} repositories, {d['commits']} commits. " + ", ".join(f"{n} {p}%" for n, p in d["languages"]))



def call(path, token):
    req = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "profile-stats"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or "null"), r.headers


def owned_repos(token):
    repos, page = [], 1
    while True:
        batch, _ = call(f"/user/repos?affiliation=owner&visibility=all&per_page=100&page={page}", token)
        repos += [r for r in batch if r["owner"]["login"] == OWNER and not r["fork"]]
        if len(batch) < 100:
            return repos
        page += 1


def commit_count(full_name, token):
    try:
        body, headers = call(f"/repos/{full_name}/commits?per_page=1", token)
    except urllib.error.HTTPError as e:
        if e.code == 409:  # empty repository
            return 0
        raise
    m = re.search(r'[?&]page=(\d+)>; rel="last"', headers.get("Link", ""))
    return int(m.group(1)) if m else len(body or [])


def collect(token):
    repos = owned_repos(token)
    commits, langs = 0, Counter()
    for r in repos:
        commits += commit_count(r["full_name"], token)
        body, _ = call(f"/repos/{r['full_name']}/languages", token)
        langs.update(body or {})
    total = sum(langs.values()) or 1
    top = [[k, round(v / total * 100, 1)] for k, v in langs.most_common(6)]
    other = round(100 - sum(p for _, p in top), 1)
    return {"repos": len(repos), "commits": commits, "languages": top + ([["Other", other]] if other > 0.4 else [])}


def main():
    token = os.environ.get("STATS_TOKEN")
    if not token:
        print("STATS_TOKEN is not set")
        return 1
    try:
        data = collect(token)
    except Exception as exc:  # never echo details: they could contain private repository names
        print(f"Could not read the repositories ({type(exc).__name__}). Check the token.")
        return 1
    path = ROOT / "data" / "stats.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if old == data:
        print("No changes in the numbers")
        return 0
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "assets" / "stats.svg").write_text(stats_card(False, data), encoding="utf-8")
    (ROOT / "assets" / "stats-m.svg").write_text(stats_card(True, data), encoding="utf-8")
    print(f"Updated: {data['repos']} repositories, {data['commits']} commits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
