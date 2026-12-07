#!/usr/bin/env python3
"""Generate self-hosted, auto-updating SVG cards for the DRJ-YDV GitHub profile."""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

USERNAME = "DRJ-YDV"
ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
DATA_CACHE_PATH = ASSETS_DIR / "profile_stats_cache.json"

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

DEFAULT_DATA: dict[str, Any] = {
    "github": {
        "public_repos": 19,
        "followers": 1,
        "total_contributions": 527,
        "total_commits": 477,
        "total_prs": 22,
        "merged_prs": 4,
        "total_issues": 11,
        "current_streak": 7,
        "longest_streak": 21,
        "original_repo_count": 8,
        "languages": [
            {"name": "TypeScript", "bytes": 1009107, "color": "#3178C6"},
            {"name": "JavaScript", "bytes": 254050, "color": "#F7DF1E"},
            {"name": "CSS", "bytes": 134154, "color": "#8B5CF6"},
            {"name": "C++", "bytes": 131479, "color": "#F34B7D"},
            {"name": "HTML", "bytes": 12743, "color": "#e34c26"},
            {"name": "Python", "bytes": 3364, "color": "#3572A5"},
        ],
        "daily_35": [],
    }
}


def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def http_json(url: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req_headers = {"User-Agent": "DRJ-YDV-Profile-Generator/1.0"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        out = subprocess.check_output(["gh", "auth", "token"], text=True, stderr=subprocess.DEVNULL).strip()
        return out or None
    except Exception:
        return None


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int]:
    longest = 0
    running = 0
    for day in days:
        if day["contributionCount"] > 0:
            running += 1
            longest = max(longest, running)
        else:
            running = 0

    current = 0
    if days:
        idx = len(days) - 1
        if days[idx]["contributionCount"] == 0 and idx > 0:
            idx -= 1
        while idx >= 0 and days[idx]["contributionCount"] > 0:
            current += 1
            idx -= 1
    return current, longest


def fetch_github_data(fallback: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(fallback))
    token = get_github_token()
    auth_headers = {"Authorization": f"Bearer {token}"} if token else None

    try:
        user_rest = http_json(f"https://api.github.com/users/{USERNAME}", headers=auth_headers)
        result["public_repos"] = int(user_rest.get("public_repos", result["public_repos"]))
        result["followers"] = int(user_rest.get("followers", result["followers"]))
    except Exception as exc:
        print(f"[warn] GitHub REST user fetch failed: {exc}")

    try:
        merged_search = http_json(
            f"https://api.github.com/search/issues?q=author:{USERNAME}+type:pr+is:merged&per_page=1",
            headers=auth_headers,
        )
        if "total_count" in merged_search:
            result["merged_prs"] = int(merged_search["total_count"])
    except Exception as exc:
        print(f"[warn] GitHub merged PR search failed: {exc}")

    if not token:
        print("[warn] No GITHUB_TOKEN found; keeping cached/default GraphQL metrics.")
        return result

    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          nodes {
            name
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
        }
        pullRequests(first: 1) { totalCount }
      }
    }
    """
    try:
        gql = http_json(
            "https://api.github.com/graphql",
            payload={"query": query, "variables": {"login": USERNAME}},
            headers={"Authorization": f"Bearer {token}"},
        )
        user = gql["data"]["user"]
        contrib = user["contributionsCollection"]
        cal = contrib["contributionCalendar"]
        days = [d for w in cal["weeks"] for d in w["contributionDays"]]
        current_streak, longest_streak = compute_streaks(days)

        result["total_contributions"] = int(cal["totalContributions"])
        result["total_commits"] = int(contrib["totalCommitContributions"])
        result["total_prs"] = int(user["pullRequests"]["totalCount"] or contrib["totalPullRequestContributions"])
        result["total_issues"] = int(contrib["totalIssueContributions"])
        result["current_streak"] = current_streak
        result["longest_streak"] = longest_streak
        result["daily_35"] = days[-35:]

        lang_totals: dict[str, dict[str, Any]] = {}
        orig_count = 0
        for repo in user["repositories"]["nodes"]:
            if repo["name"] == USERNAME:
                continue
            orig_count += 1
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                color = edge["node"]["color"] or "#8B949E"
                if name == "JavaScript":
                    color = "#F7DF1E"
                elif name == "CSS":
                    color = "#8B5CF6"
                elif name == "TypeScript":
                    color = "#3178C6"
                elif name == "C++":
                    color = "#F34B7D"
                if name not in lang_totals:
                    lang_totals[name] = {"name": name, "bytes": 0, "color": color}
                lang_totals[name]["bytes"] += int(edge["size"])

        if lang_totals:
            sorted_langs = sorted(lang_totals.values(), key=lambda x: x["bytes"], reverse=True)
            result["languages"] = sorted_langs[:6]
            result["original_repo_count"] = orig_count
    except Exception as exc:
        print(f"[warn] GitHub GraphQL fetch failed: {exc}")

    return result


def svg_shell_defs(uid: str, width: int, height: int, accent_a: str = "#00F5D4", accent_b: str = "#38BDF8") -> str:
    return f"""  <defs>
    <linearGradient id="{uid}Bg" x1="0" y1="0" x2="{width}" y2="{height}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#090D16" />
      <stop offset="55%" stop-color="#0D1117" />
      <stop offset="100%" stop-color="#111827" />
    </linearGradient>
    <radialGradient id="{uid}Glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse"
      gradientTransform="translate({int(width * 0.82)} {int(height * 0.16)}) rotate(140) scale({int(width * 0.55)} {int(height * 0.7)})">
      <stop offset="0%" stop-color="{accent_a}" stop-opacity="0.16" />
      <stop offset="55%" stop-color="{accent_b}" stop-opacity="0.06" />
      <stop offset="100%" stop-color="#0D1117" stop-opacity="0" />
    </radialGradient>
    <linearGradient id="{uid}TopBar" x1="20" y1="0" x2="{width - 20}" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{accent_a}" stop-opacity="0" />
      <stop offset="30%" stop-color="{accent_a}" stop-opacity="0.9" />
      <stop offset="70%" stop-color="{accent_b}" stop-opacity="0.85" />
      <stop offset="100%" stop-color="{accent_b}" stop-opacity="0" />
    </linearGradient>
    <pattern id="{uid}Dots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="#30363D" fill-opacity="0.42" />
    </pattern>
    <clipPath id="{uid}Clip">
      <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" />
    </clipPath>
  </defs>"""


def render_whoami() -> str:
    w, h = 900, 320
    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    @keyframes whoPulse {{ 0%, 100% {{ opacity: 0.45; }} 50% {{ opacity: 1; }} }}
    @keyframes whoBlink {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    @keyframes whoGlow {{ 0%, 100% {{ opacity: 0.7; }} 50% {{ opacity: 1; }} }}
    @keyframes whoSweep {{ 0% {{ transform: translateX(-260px); opacity: 0; }} 20% {{ opacity: 0.9; }} 80% {{ opacity: 0.9; }} 100% {{ transform: translateX(920px); opacity: 0; }} }}
    .dot-pulse {{ animation: whoPulse 2.4s ease-in-out infinite; }}
    .dot-b {{ animation: whoPulse 3s ease-in-out 0.4s infinite; }}
    .dot-c {{ animation: whoPulse 3s ease-in-out 0.9s infinite; }}
    .dot-d {{ animation: whoPulse 3s ease-in-out 1.4s infinite; }}
    .cursor {{ animation: whoBlink 1.1s steps(1, end) infinite; }}
    .glow {{ animation: whoGlow 5s ease-in-out infinite; }}
    .sweep {{ animation: whoSweep 5.5s ease-in-out infinite; }}
  </style>
{svg_shell_defs("who", w, h, "#00F5D4", "#38BDF8")}
  <defs>
    <linearGradient id="whoBeam" x1="0" y1="0" x2="220" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#00F5D4" stop-opacity="0" />
      <stop offset="50%" stop-color="#00F5D4" stop-opacity="0.95" />
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0" />
    </linearGradient>
  </defs>
  <g clip-path="url(#whoClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#whoBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#whoDots)" />
    <rect class="glow" x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#whoGlow)" />

    <!-- Window Title Bar -->
    <rect x="1" y="1" width="{w - 2}" height="44" fill="#161B22" fill-opacity="0.92" />
    <line x1="1" y1="45" x2="{w - 1}" y2="45" stroke="#21262D" stroke-width="1" />
    <circle cx="26" cy="23" r="5" fill="#FF5F56" />
    <circle cx="44" cy="23" r="5" fill="#FFBD2E" />
    <circle cx="62" cy="23" r="5" fill="#27C93F" />
    <text x="84" y="27.5" fill="#8B949E" font-family="{FONT_MONO}" font-size="13">~/DRJ-YDV/whoami</text>

    <rect x="748" y="11" width="124" height="24" rx="12" fill="#00F5D4" fill-opacity="0.1" stroke="#00F5D4" stroke-opacity="0.45" stroke-width="1" />
    <circle class="dot-pulse" cx="766" cy="23" r="4" fill="#00F5D4" />
    <text x="778" y="27" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.7">ONLINE</text>

    <!-- Header Row -->
    <text x="34" y="88" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="27" font-weight="800">Dheeraj Yadav</text>
    <rect x="234" y="65" width="110" height="27" rx="7" fill="#1F2937" stroke="#30363D" stroke-width="1" />
    <text x="289" y="83" fill="#00F5D4" font-family="{FONT_MONO}" font-size="13" font-weight="700" text-anchor="middle">@DRJ-YDV</text>
    <text x="866" y="86" fill="#8B949E" font-family="{FONT_SANS}" font-size="15.5" text-anchor="end">ABV-IIITM Gwalior  ·  B.Tech IT + MBA  ·  India</text>

    <line x1="34" y1="108" x2="866" y2="108" stroke="#21262D" stroke-width="1" />

    <!-- Broad High-Contrast Rows -->
    <circle class="dot-pulse" cx="40" cy="138" r="3.8" fill="#00F5D4" />
    <text x="56" y="143" fill="#00F5D4" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">BUILDING</text>
    <text x="206" y="143" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">Full-stack web platforms, AI tools &amp; developer systems</text>

    <circle class="dot-b" cx="40" cy="175" r="3.8" fill="#38BDF8" />
    <text x="56" y="180" fill="#00F5D4" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">OPEN SOURCE</text>
    <text x="206" y="180" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">sktime · DeepLense · BossConsole · cutlass · rizin</text>

    <circle class="dot-c" cx="40" cy="212" r="3.8" fill="#A78BFA" />
    <text x="56" y="217" fill="#00F5D4" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">PREVIOUSLY</text>
    <text x="206" y="217" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">SDE Intern @ Bluestock Fintech (React UI &amp; Optimization)</text>

    <circle class="dot-d" cx="40" cy="249" r="3.8" fill="#34D399" />
    <text x="56" y="254" fill="#00F5D4" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">REACH ME</text>
    <text x="206" y="254" fill="#A5D6FF" font-family="{FONT_SANS}" font-size="17.5" font-weight="600">drjofficial18@gmail.com</text>

    <!-- Animated Command Prompt Footer -->
    <rect x="1" y="272" width="{w - 2}" height="47" fill="#161B22" fill-opacity="0.94" />
    <line x1="1" y1="272" x2="{w - 1}" y2="272" stroke="#21262D" stroke-width="1" />
    <text x="34" y="301" fill="#00F5D4" font-family="{FONT_MONO}" font-size="14" font-weight="700">$</text>
    <text x="52" y="301" fill="#CBD5E1" font-family="{FONT_MONO}" font-size="13.5">focus --areas "Web Architecture · Applied AI · Open Source"</text>
    <rect class="cursor" x="556" y="288" width="9" height="16" rx="1.5" fill="#00F5D4" />
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="40" y="1" width="820" height="2" rx="1" fill="url(#whoTopBar)" />
  <rect class="sweep" x="0" y="1" width="220" height="2.5" rx="1.25" fill="url(#whoBeam)" />
</svg>"""


def render_sysinfo() -> str:
    w, h = 900, 320
    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    @keyframes sysPulse {{ 0%, 100% {{ opacity: 0.45; }} 50% {{ opacity: 1; }} }}
    @keyframes sysBlink {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    @keyframes sysGlow {{ 0%, 100% {{ opacity: 0.7; }} 50% {{ opacity: 1; }} }}
    @keyframes sysSweep {{ 0% {{ transform: translateX(-260px); opacity: 0; }} 20% {{ opacity: 0.9; }} 80% {{ opacity: 0.9; }} 100% {{ transform: translateX(920px); opacity: 0; }} }}
    .dot-pulse {{ animation: sysPulse 2.4s ease-in-out infinite; }}
    .dot-b {{ animation: sysPulse 3s ease-in-out 0.4s infinite; }}
    .dot-c {{ animation: sysPulse 3s ease-in-out 0.9s infinite; }}
    .dot-d {{ animation: sysPulse 3s ease-in-out 1.4s infinite; }}
    .cursor {{ animation: sysBlink 1.1s steps(1, end) infinite; }}
    .glow {{ animation: sysGlow 5s ease-in-out 1s infinite; }}
    .sweep {{ animation: sysSweep 6.2s ease-in-out 1.5s infinite; }}
  </style>
{svg_shell_defs("sys", w, h, "#38BDF8", "#A78BFA")}
  <defs>
    <linearGradient id="sysBeam" x1="0" y1="0" x2="220" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0" />
      <stop offset="50%" stop-color="#38BDF8" stop-opacity="0.95" />
      <stop offset="100%" stop-color="#A78BFA" stop-opacity="0" />
    </linearGradient>
  </defs>
  <g clip-path="url(#sysClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#sysBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#sysDots)" />
    <rect class="glow" x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#sysGlow)" />

    <!-- Window Title Bar -->
    <rect x="1" y="1" width="{w - 2}" height="44" fill="#161B22" fill-opacity="0.92" />
    <line x1="1" y1="45" x2="{w - 1}" y2="45" stroke="#21262D" stroke-width="1" />
    <circle cx="26" cy="23" r="5" fill="#FF5F56" />
    <circle cx="44" cy="23" r="5" fill="#FFBD2E" />
    <circle cx="62" cy="23" r="5" fill="#27C93F" />
    <text x="84" y="27.5" fill="#8B949E" font-family="{FONT_MONO}" font-size="13">~/DRJ-YDV/sysinfo</text>

    <rect x="740" y="11" width="132" height="24" rx="12" fill="#38BDF8" fill-opacity="0.1" stroke="#38BDF8" stroke-opacity="0.45" stroke-width="1" />
    <circle class="dot-pulse" cx="758" cy="23" r="4" fill="#38BDF8" />
    <text x="770" y="27" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.7">ENV READY</text>

    <!-- Header Row -->
    <text x="34" y="88" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="27" font-weight="800">Runtime &amp; Stack</text>
    <rect x="268" y="65" width="142" height="27" rx="7" fill="#1F2937" stroke="#30363D" stroke-width="1" />
    <text x="339" y="83" fill="#38BDF8" font-family="{FONT_MONO}" font-size="13" font-weight="700" text-anchor="middle">MERN + TS + AI</text>
    <text x="866" y="86" fill="#8B949E" font-family="{FONT_SANS}" font-size="15.5" text-anchor="end">VS Code · Git · Playwright · Linux / Windows 11</text>

    <line x1="34" y1="108" x2="866" y2="108" stroke="#21262D" stroke-width="1" />

    <!-- Broad High-Contrast Rows -->
    <circle class="dot-pulse" cx="40" cy="138" r="3.8" fill="#38BDF8" />
    <text x="56" y="143" fill="#38BDF8" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">LANGUAGES</text>
    <text x="206" y="143" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">C / C++  ·  TypeScript  ·  JavaScript  ·  Python  ·  SQL</text>

    <circle class="dot-b" cx="40" cy="175" r="3.8" fill="#00F5D4" />
    <text x="56" y="180" fill="#38BDF8" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">FRONTEND</text>
    <text x="206" y="180" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">React.js  ·  TanStack Start  ·  Tailwind CSS  ·  Zustand</text>

    <circle class="dot-c" cx="40" cy="212" r="3.8" fill="#A78BFA" />
    <text x="56" y="217" fill="#38BDF8" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">BACKEND</text>
    <text x="206" y="217" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">Node.js  ·  Express.js  ·  MongoDB  ·  MySQL  ·  Socket.io</text>

    <circle class="dot-d" cx="40" cy="249" r="3.8" fill="#FBBF24" />
    <text x="56" y="254" fill="#38BDF8" font-family="{FONT_MONO}" font-size="13" font-weight="700" letter-spacing="0.9">AI &amp; TOOLS</text>
    <text x="206" y="254" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="17.5" font-weight="500">Gemini API  ·  Puter.js  ·  Tesseract OCR  ·  GitHub Actions</text>

    <!-- Animated Command Prompt Footer -->
    <rect x="1" y="272" width="{w - 2}" height="47" fill="#161B22" fill-opacity="0.94" />
    <line x1="1" y1="272" x2="{w - 1}" y2="272" stroke="#21262D" stroke-width="1" />
    <text x="34" y="301" fill="#38BDF8" font-family="{FONT_MONO}" font-size="14" font-weight="700">$</text>
    <text x="52" y="301" fill="#CBD5E1" font-family="{FONT_MONO}" font-size="13.5">deploy --targets "Vercel &amp; Render" --test "Playwright"</text>
    <rect class="cursor" x="522" y="288" width="9" height="16" rx="1.5" fill="#38BDF8" />
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="40" y="1" width="820" height="2" rx="1" fill="url(#sysTopBar)" />
  <rect class="sweep" x="0" y="1" width="220" height="2.5" rx="1.25" fill="url(#sysBeam)" />
</svg>"""


def render_github_stats(gh: dict[str, Any]) -> str:
    w, h = 540, 240
    contribs = gh["total_contributions"]
    commits = gh["total_commits"]
    prs = gh["total_prs"]
    merged = gh["merged_prs"]
    repos = gh["public_repos"]
    issues = gh["total_issues"]
    longest = gh["longest_streak"]
    current = gh["current_streak"]

    r = 44
    circ = 2 * math.pi * r
    score_pct = min(0.95, max(0.65, contribs / 620.0))
    dash = circ * score_pct
    rank = "A+" if contribs >= 450 else "A"

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("ghs", w, h, "#00F5D4", "#38BDF8")}
  <g clip-path="url(#ghsClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#ghsBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#ghsDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#ghsGlow)" />

    <text x="26" y="36" fill="#00F5D4" font-family="{FONT_SANS}" font-size="17" font-weight="700">GitHub Engineering Telemetry</text>
    <text x="514" y="36" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5" text-anchor="end">@{USERNAME}</text>
    <line x1="26" y1="50" x2="514" y2="50" stroke="#21262D" stroke-width="1" />

    <g font-family="{FONT_SANS}" font-size="13.5">
      <circle cx="34" cy="77" r="3.5" fill="#00F5D4" />
      <text x="48" y="81" fill="#8B949E">Total Contributions (1Y)</text>
      <text x="342" y="81" fill="#F0F6FC" font-weight="700" text-anchor="end">{contribs}</text>

      <circle cx="34" cy="108" r="3.5" fill="#38BDF8" />
      <text x="48" y="112" fill="#8B949E">Commits Pushed (1Y)</text>
      <text x="342" y="112" fill="#F0F6FC" font-weight="700" text-anchor="end">{commits}</text>

      <circle cx="34" cy="139" r="3.5" fill="#A78BFA" />
      <text x="48" y="143" fill="#8B949E">Pull Requests</text>
      <text x="342" y="143" fill="#F0F6FC" font-weight="700" text-anchor="end">{prs}</text>

      <circle cx="34" cy="170" r="3.5" fill="#FBBF24" />
      <text x="48" y="174" fill="#8B949E">Public Repositories</text>
      <text x="342" y="174" fill="#F0F6FC" font-weight="700" text-anchor="end">{repos}</text>

      <circle cx="34" cy="201" r="3.5" fill="#34D399" />
      <text x="48" y="205" fill="#8B949E">Issues &amp; Streak (Cur / Max)</text>
      <text x="342" y="205" fill="#F0F6FC" font-weight="700" text-anchor="end">{issues}  ·  {current}d / {longest}d</text>
    </g>

    <line x1="366" y1="66" x2="366" y2="216" stroke="#21262D" stroke-width="1" />
    <circle cx="442" cy="126" r="{r}" stroke="#1F2937" stroke-width="8" />
    <circle cx="442" cy="126" r="{r}" stroke="#00F5D4" stroke-width="8" stroke-linecap="round"
      stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 442 126)" />
    <text x="442" y="133" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="25" font-weight="800" text-anchor="middle">{rank}</text>
    <text x="442" y="192" fill="#8B949E" font-family="{FONT_MONO}" font-size="10.5" text-anchor="middle">PAIR EXTRAORDINAIRE</text>
    <text x="442" y="209" fill="#00F5D4" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" text-anchor="middle">ACTIVE CONTRIBUTOR</text>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="30" y="1" width="480" height="2" rx="1" fill="url(#ghsTopBar)" />
</svg>"""


def render_top_langs(gh: dict[str, Any]) -> str:
    w, h = 540, 240
    langs = gh["languages"][:6]
    total_bytes = sum(max(1, int(l["bytes"])) for l in langs) or 1
    orig_repos = gh.get("original_repo_count", 8)

    bar_x = 26
    bar_w = 488
    bar_y = 70
    bar_h = 12

    bar_rects = []
    cur_x = float(bar_x)
    for idx, lang in enumerate(langs):
        frac = lang["bytes"] / total_bytes
        seg_w = (bar_x + bar_w - cur_x) if idx == len(langs) - 1 else max(3.0, bar_w * frac)
        bar_rects.append(
            f'<rect x="{cur_x:.1f}" y="{bar_y}" width="{seg_w:.1f}" height="{bar_h}" fill="{esc(lang["color"])}" />'
        )
        cur_x += seg_w

    legend_items = []
    for idx, lang in enumerate(langs):
        col = idx % 2
        row = idx // 2
        lx = 26 + col * 252
        ly = 114 + row * 38
        pct = (lang["bytes"] / total_bytes) * 100.0
        legend_items.append(f"""    <circle cx="{lx + 6}" cy="{ly - 4}" r="5" fill="{esc(lang["color"])}" />
    <text x="{lx + 20}" y="{ly}" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5" font-weight="600">{esc(lang["name"])}</text>
    <text x="{lx + 228}" y="{ly}" fill="#8B949E" font-family="{FONT_MONO}" font-size="12" text-anchor="end">{pct:.1f}%</text>""")

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("langs", w, h, "#38BDF8", "#A78BFA")}
  <defs>
    <clipPath id="langBarClip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" />
    </clipPath>
  </defs>
  <g clip-path="url(#langsClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#langsBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#langsDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#langsGlow)" />

    <text x="26" y="36" fill="#38BDF8" font-family="{FONT_SANS}" font-size="17" font-weight="700">Most Used Languages</text>
    <text x="514" y="36" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5" text-anchor="end">{orig_repos} Original Repos</text>
    <line x1="26" y1="50" x2="514" y2="50" stroke="#21262D" stroke-width="1" />

    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="#1F2937" />
    <g clip-path="url(#langBarClip)">
      {"".join(bar_rects)}
    </g>

{chr(10).join(legend_items)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="30" y="1" width="480" height="2" rx="1" fill="url(#langsTopBar)" />
</svg>"""


def render_activity_graph(gh: dict[str, Any]) -> str:
    w, h = 1100, 220
    days = gh.get("daily_35") or []
    if not days:
        today = dt.date.today()
        days = [{"date": (today - dt.timedelta(days=34 - i)).isoformat(), "contributionCount": 0} for i in range(35)]

    counts = [int(d["contributionCount"]) for d in days]
    max_c = max(counts) if counts else 1
    y_ceil = max(4, math.ceil(max_c / 4.0) * 4)
    total_35 = sum(counts)

    chart_l, chart_r = 56, 1064
    chart_t, chart_b = 62, 178
    chart_w = chart_r - chart_l
    chart_h = chart_b - chart_t

    n = len(days)
    pts: list[tuple[float, float, int, str]] = []
    for i, d in enumerate(days):
        px = chart_l + (chart_w * i / max(1, n - 1))
        py = chart_b - (chart_h * (d["contributionCount"] / y_ceil))
        pts.append((px, py, int(d["contributionCount"]), d["date"]))

    line_path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y, _, _ in pts)
    area_path = f"{line_path} L {pts[-1][0]:.1f} {chart_b} L {pts[0][0]:.1f} {chart_b} Z"

    grid_lines = []
    for step in range(5):
        val = int(round(y_ceil * step / 4))
        gy = chart_b - (chart_h * step / 4)
        grid_lines.append(
            f'<line x1="{chart_l}" y1="{gy:.1f}" x2="{chart_r}" y2="{gy:.1f}" stroke="#21262D" stroke-width="1" stroke-dasharray="3 4" />'
        )
        grid_lines.append(
            f'<text x="{chart_l - 10}" y="{gy + 4:.1f}" fill="#8B949E" font-family="{FONT_MONO}" font-size="10.5" text-anchor="end">{val}</text>'
        )

    x_labels = []
    for i in range(0, n, 5):
        px, _, _, date_str = pts[i]
        short_d = date_str[5:]
        x_labels.append(
            f'<text x="{px:.1f}" y="{chart_b + 20}" fill="#8B949E" font-family="{FONT_MONO}" font-size="10.5" text-anchor="middle">{short_d}</text>'
        )
    if (n - 1) % 5 != 0:
        px, _, _, date_str = pts[-1]
        x_labels.append(
            f'<text x="{px:.1f}" y="{chart_b + 20}" fill="#00F5D4" font-family="{FONT_MONO}" font-size="10.5" text-anchor="middle">{date_str[5:]}</text>'
        )

    dots = []
    for x, y, c, _ in pts:
        if c > 0:
            r = 4 if c >= max(6, max_c * 0.7) else 2.8
            fill = "#F0F6FC" if c == max_c else "#00F5D4"
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="#0D1117" stroke-width="1.2" />')

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("act", w, h, "#00F5D4", "#38BDF8")}
  <defs>
    <linearGradient id="actArea" x1="0" y1="{chart_t}" x2="0" y2="{chart_b}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#00F5D4" stop-opacity="0.34" />
      <stop offset="100%" stop-color="#00F5D4" stop-opacity="0.01" />
    </linearGradient>
  </defs>
  <g clip-path="url(#actClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#actBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#actDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#actGlow)" />

    <text x="28" y="36" fill="#00F5D4" font-family="{FONT_SANS}" font-size="17" font-weight="700">Contribution Pulse (Last {n} Days)</text>
    <text x="1064" y="36" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5" text-anchor="end">{total_35} contributions  ·  Peak {max_c}/day  ·  Longest Streak {gh["longest_streak"]}d</text>

    {"".join(grid_lines)}
    <path d="{area_path}" fill="url(#actArea)" />
    <path d="{line_path}" stroke="#00F5D4" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" />
    {"".join(dots)}
    {"".join(x_labels)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="40" y="1" width="{w - 80}" height="2" rx="1" fill="url(#actTopBar)" />
</svg>"""


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    cached = DEFAULT_DATA
    if DATA_CACHE_PATH.exists():
        try:
            cached = json.loads(DATA_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            cached = DEFAULT_DATA

    gh = fetch_github_data(cached.get("github", DEFAULT_DATA["github"]))
    snapshot = {"github": gh}
    DATA_CACHE_PATH.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    outputs = {
        ASSETS_DIR / "whoami-panel.svg": render_whoami(),
        ASSETS_DIR / "sysinfo-panel.svg": render_sysinfo(),
        ASSETS_DIR / "github-stats.svg": render_github_stats(gh),
        ASSETS_DIR / "top-langs.svg": render_top_langs(gh),
        ASSETS_DIR / "activity-graph.svg": render_activity_graph(gh),
    }
    for path, content in outputs.items():
        path.write_text(content + "\n", encoding="utf-8")
        print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
