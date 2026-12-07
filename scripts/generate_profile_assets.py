#!/usr/bin/env python3
"""Generate self-hosted, auto-updating SVG cards for the DRJ-YDV GitHub profile."""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

USERNAME = "DRJ-YDV"
LEETCODE_USER = "Drj_Ydv"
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
        "current_streak": 0,
        "longest_streak": 21,
        "original_repo_count": 8,
        "languages": [
            {"name": "TypeScript", "bytes": 1009107, "color": "#3178C6"},
            {"name": "JavaScript", "bytes": 203512, "color": "#F7DF1E"},
            {"name": "C++", "bytes": 131479, "color": "#F34B7D"},
            {"name": "CSS", "bytes": 129061, "color": "#8B5CF6"},
            {"name": "HTML", "bytes": 12737, "color": "#E34F26"},
            {"name": "Python", "bytes": 3364, "color": "#3572A5"},
        ],
        "daily_35": [],
    },
    "leetcode": {
        "solved_all": 472,
        "solved_easy": 193,
        "solved_medium": 230,
        "solved_hard": 49,
        "rating": 1862,
        "global_ranking": 53003,
        "attended_contests": 17,
        "top_percentage": 6.07,
        "max_streak": 78,
        "active_days": 238,
        "badge_title": "Knight",
        "top_tags": [
            ("Arrays", 267),
            ("Strings", 111),
            ("Hash Table", 91),
            ("Two Pointers", 66),
            ("Binary Search", 51),
            ("Dynamic Prog.", 46),
            ("Trees", 34),
            ("Graphs", 14),
        ],
    },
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
        # If today has 0 commits so far, allow streak through yesterday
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


def fetch_leetcode_data(fallback: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(fallback))
    query = """
    query getProfile($username: String!) {
      matchedUser(username: $username) {
        badges { displayName }
        submitStatsGlobal {
          acSubmissionNum { difficulty count }
        }
        userCalendar { streak totalActiveDays }
        tagProblemCounts {
          advanced { tagName problemsSolved }
          intermediate { tagName problemsSolved }
          fundamental { tagName problemsSolved }
        }
      }
      userContestRanking(username: $username) {
        rating
        globalRanking
        attendedContestsCount
        topPercentage
      }
    }
    """
    try:
        resp = http_json(
            "https://leetcode.com/graphql",
            payload={"query": query, "variables": {"username": LEETCODE_USER}},
        )
        data = resp.get("data", {})
        user = data.get("matchedUser")
        contest = data.get("userContestRanking")
        if user:
            for item in user.get("submitStatsGlobal", {}).get("acSubmissionNum", []):
                diff = item["difficulty"]
                cnt = int(item["count"])
                if diff == "All":
                    result["solved_all"] = cnt
                elif diff == "Easy":
                    result["solved_easy"] = cnt
                elif diff == "Medium":
                    result["solved_medium"] = cnt
                elif diff == "Hard":
                    result["solved_hard"] = cnt
            cal = user.get("userCalendar") or {}
            if cal.get("streak") is not None:
                result["max_streak"] = int(cal["streak"])
            if cal.get("totalActiveDays") is not None:
                result["active_days"] = int(cal["totalActiveDays"])
            badges = [b.get("displayName", "") for b in user.get("badges", [])]
            if "Guardian" in badges:
                result["badge_title"] = "Guardian"
            elif "Knight" in badges:
                result["badge_title"] = "Knight"

            tags_raw = user.get("tagProblemCounts") or {}
            tag_map: dict[str, int] = {}
            for bucket in ("fundamental", "intermediate", "advanced"):
                for t in tags_raw.get(bucket, []):
                    tag_map[t["tagName"]] = int(t["problemsSolved"])
            preferred = [
                ("Array", "Arrays"),
                ("String", "Strings"),
                ("Hash Table", "Hash Table"),
                ("Two Pointers", "Two Pointers"),
                ("Binary Search", "Binary Search"),
                ("Dynamic Programming", "Dynamic Prog."),
                ("Tree", "Trees"),
                ("Graph Theory", "Graphs"),
            ]
            parsed_tags = [(label, tag_map[key]) for key, label in preferred if key in tag_map]
            if parsed_tags:
                result["top_tags"] = parsed_tags

        if contest:
            if contest.get("rating") is not None:
                result["rating"] = round(float(contest["rating"]))
            if contest.get("globalRanking") is not None:
                result["global_ranking"] = int(contest["globalRanking"])
            if contest.get("attendedContestsCount") is not None:
                result["attended_contests"] = int(contest["attendedContestsCount"])
            if contest.get("topPercentage") is not None:
                result["top_percentage"] = round(float(contest["topPercentage"]), 2)
    except Exception as exc:
        print(f"[warn] LeetCode GraphQL fetch failed: {exc}")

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


def render_hero_banner(gh: dict[str, Any], lc: dict[str, Any]) -> str:
    w, h = 1200, 265
    rating = lc["rating"]
    top_pct = lc["top_percentage"]
    lc_solved = lc["solved_all"]
    contribs = gh["total_contributions"]
    merged = gh["merged_prs"]
    badge = esc(lc["badge_title"].upper())

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("hero", w, h, "#00F5D4", "#818CF8")}
  <g clip-path="url(#heroClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#heroBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#heroDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#heroGlow)" />

    <!-- Subtle Decorative Circuit Lines -->
    <path d="M 760 1 L 760 264" stroke="#21262D" stroke-width="1" stroke-dasharray="4 4" />
    <circle cx="760" cy="70" r="3" fill="#00F5D4" fill-opacity="0.6" />
    <circle cx="760" cy="195" r="3" fill="#38BDF8" fill-opacity="0.6" />

    <!-- Status Pill -->
    <rect x="42" y="34" width="332" height="28" rx="14" fill="#00F5D4" fill-opacity="0.09" stroke="#00F5D4" stroke-opacity="0.35" stroke-width="1" />
    <circle cx="60" cy="48" r="4.5" fill="#00F5D4" />
    <text x="74" y="52" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" letter-spacing="0.6">~/DRJ-YDV  •  OPEN TO SWE &amp; AI ROLES</text>

    <!-- Main Identity -->
    <text x="42" y="114" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="44" font-weight="800" letter-spacing="-0.8">Dheeraj Yadav</text>
    <text x="44" y="150" fill="#A5D6FF" font-family="{FONT_SANS}" font-size="18.5" font-weight="600">Full-Stack Engineer (MERN / TypeScript)  •  Applied AI  •  Open Source</text>

    <!-- Education & Experience Highlights -->
    <line x1="42" y1="176" x2="720" y2="176" stroke="#21262D" stroke-width="1" />
    <text x="42" y="205" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="14" font-weight="500">
      <tspan fill="#00F5D4" font-weight="700">Education:</tspan> Integrated B.Tech IT + MBA @ ABV-IIITM Gwalior (2024–2029)
    </text>
    <text x="42" y="230" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="14" font-weight="500">
      <tspan fill="#38BDF8" font-weight="700">Experience:</tspan> Ex-SDE Intern @ Bluestock Fintech  •  Deloitte Australia Tech Sim
    </text>

    <!-- Right-Side Live Telemetry Stack -->
    <!-- Card 1: LeetCode Knight -->
    <rect x="792" y="34" width="366" height="58" rx="11" fill="#161B22" fill-opacity="0.92" stroke="#30363D" stroke-width="1" />
    <rect x="792" y="34" width="4" height="58" rx="2" fill="#FFA116" />
    <text x="812" y="57" fill="#FFA116" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">LEETCODE {badge}</text>
    <text x="812" y="79" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">{rating} Rating  <tspan fill="#8B949E" font-size="13" font-weight="500">·  Top {top_pct}% Global</tspan></text>

    <!-- Card 2: DSA Volume -->
    <rect x="792" y="104" width="366" height="58" rx="11" fill="#161B22" fill-opacity="0.92" stroke="#30363D" stroke-width="1" />
    <rect x="792" y="104" width="4" height="58" rx="2" fill="#00F5D4" />
    <text x="812" y="127" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">ALGORITHMS &amp; DSA (C++)</text>
    <text x="812" y="149" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">{lc_solved} LeetCode  <tspan fill="#8B949E" font-size="13" font-weight="500">·  500+ Problems Solved</tspan></text>

    <!-- Card 3: GitHub & Open Source -->
    <rect x="792" y="174" width="366" height="58" rx="11" fill="#161B22" fill-opacity="0.92" stroke="#30363D" stroke-width="1" />
    <rect x="792" y="174" width="4" height="58" rx="2" fill="#A78BFA" />
    <text x="812" y="197" fill="#A78BFA" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">OPEN SOURCE &amp; GITHUB</text>
    <text x="812" y="219" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">{contribs} Contribs (1Y)  <tspan fill="#8B949E" font-size="13" font-weight="500">·  {merged} Merged OSS PRs</tspan></text>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="40" y="1" width="{w - 80}" height="2.5" rx="1.25" fill="url(#heroTopBar)" />
</svg>"""


def render_whoami(gh: dict[str, Any], lc: dict[str, Any]) -> str:
    w, h = 540, 340
    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("who", w, h, "#00F5D4", "#38BDF8")}
  <g clip-path="url(#whoClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#whoBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#whoDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#whoGlow)" />

    <!-- Window Title Bar -->
    <rect x="1" y="1" width="{w - 2}" height="40" fill="#161B22" fill-opacity="0.9" />
    <line x1="1" y1="41" x2="{w - 1}" y2="41" stroke="#21262D" stroke-width="1" />
    <circle cx="22" cy="21" r="4.5" fill="#FF5F56" />
    <circle cx="38" cy="21" r="4.5" fill="#FFBD2E" />
    <circle cx="54" cy="21" r="4.5" fill="#27C93F" />
    <text x="74" y="25" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5">~/DRJ-YDV/whoami</text>

    <rect x="404" y="10" width="116" height="22" rx="11" fill="#00F5D4" fill-opacity="0.1" stroke="#00F5D4" stroke-opacity="0.45" stroke-width="1" />
    <circle cx="418" cy="21" r="3.5" fill="#00F5D4" />
    <text x="428" y="25" fill="#00F5D4" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="0.5">VERIFIED</text>

    <!-- Card Heading -->
    <text x="28" y="79" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="22" font-weight="700">Engineering Snapshot</text>
    <rect x="278" y="60" width="112" height="23" rx="6" fill="#1F2937" stroke="#30363D" stroke-width="1" />
    <text x="334" y="75.5" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="600" text-anchor="middle">IIITM '24–'29</text>
    <text x="28" y="103" fill="#8B949E" font-family="{FONT_SANS}" font-size="13">Integrated B.Tech IT + MBA  ·  GPA 7.5 / 10  ·  Gwalior, IN</text>

    <line x1="28" y1="120" x2="512" y2="120" stroke="#21262D" stroke-width="1" />

    <!-- Rows -->
    <text x="28" y="150" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">EXPERIENCE</text>
    <text x="148" y="150" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">SDE Intern @ Bluestock Fintech (Mar–Apr '26)</text>

    <text x="28" y="185" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">OPEN SOURCE</text>
    <text x="148" y="185" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">sktime · DeepLense-AI · BossConsole · cutlass</text>

    <text x="28" y="220" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">COMPETITIVE</text>
    <text x="148" y="220" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">LeetCode {esc(lc["badge_title"])} ({lc["rating"]}) · 500+ DSA Solved</text>

    <text x="28" y="255" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">CERTIFIED</text>
    <text x="148" y="255" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">Deloitte Australia Tech Job Sim (Forage '25)</text>

    <!-- Footer Prompt -->
    <rect x="1" y="294" width="{w - 2}" height="45" fill="#161B22" fill-opacity="0.92" />
    <line x1="1" y1="294" x2="{w - 1}" y2="294" stroke="#21262D" stroke-width="1" />
    <text x="28" y="321" fill="#00F5D4" font-family="{FONT_MONO}" font-size="12" font-weight="700">$</text>
    <text x="42" y="321" fill="#A5D6FF" font-family="{FONT_MONO}" font-size="11.5">mail: drjofficial18@gmail.com  ·  repos: {gh["public_repos"]}</text>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="30" y="1" width="480" height="2" rx="1" fill="url(#whoTopBar)" />
</svg>"""


def render_sysinfo() -> str:
    w, h = 540, 340
    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("sys", w, h, "#38BDF8", "#A78BFA")}
  <g clip-path="url(#sysClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#sysBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#sysDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#sysGlow)" />

    <!-- Window Title Bar -->
    <rect x="1" y="1" width="{w - 2}" height="40" fill="#161B22" fill-opacity="0.9" />
    <line x1="1" y1="41" x2="{w - 1}" y2="41" stroke="#21262D" stroke-width="1" />
    <circle cx="22" cy="21" r="4.5" fill="#FF5F56" />
    <circle cx="38" cy="21" r="4.5" fill="#FFBD2E" />
    <circle cx="54" cy="21" r="4.5" fill="#27C93F" />
    <text x="74" y="25" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5">~/DRJ-YDV/sysinfo</text>

    <rect x="404" y="10" width="116" height="22" rx="11" fill="#38BDF8" fill-opacity="0.1" stroke="#38BDF8" stroke-opacity="0.45" stroke-width="1" />
    <circle cx="418" cy="21" r="3.5" fill="#38BDF8" />
    <text x="428" y="25" fill="#38BDF8" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="0.5">ENV READY</text>

    <!-- Card Heading (Cleanly Spaced, No Overlap) -->
    <text x="28" y="79" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="22" font-weight="700">Runtime &amp; Stack</text>
    <rect x="228" y="60" width="118" height="23" rx="6" fill="#1F2937" stroke="#30363D" stroke-width="1" />
    <text x="287" y="75.5" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="600" text-anchor="middle">MERN + TS + AI</text>
    <text x="28" y="103" fill="#8B949E" font-family="{FONT_SANS}" font-size="13">VS Code · Git · Playwright · Linux / Windows 11</text>

    <line x1="28" y1="120" x2="512" y2="120" stroke="#21262D" stroke-width="1" />

    <!-- Rows -->
    <text x="28" y="150" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">LANGUAGES</text>
    <text x="148" y="150" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">C/C++ · TypeScript · JavaScript · Python · SQL</text>

    <text x="28" y="185" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">FRONTEND</text>
    <text x="148" y="185" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">React · TanStack Start · Tailwind · Zustand</text>

    <text x="28" y="220" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">BACKEND</text>
    <text x="148" y="220" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">Node.js · Express · MongoDB · MySQL · Socket.io</text>

    <text x="28" y="255" fill="#38BDF8" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="0.8">AI &amp; SYSTEMS</text>
    <text x="148" y="255" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13.5">Gemini AI · Puter.js · OCR · ML · Verilog · Shell</text>

    <!-- Footer Prompt -->
    <rect x="1" y="294" width="{w - 2}" height="45" fill="#161B22" fill-opacity="0.92" />
    <line x1="1" y1="294" x2="{w - 1}" y2="294" stroke="#21262D" stroke-width="1" />
    <text x="28" y="321" fill="#38BDF8" font-family="{FONT_MONO}" font-size="12" font-weight="700">$</text>
    <text x="42" y="321" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5">deploy: Vercel &amp; Render  ·  test: Playwright</text>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="30" y="1" width="480" height="2" rx="1" fill="url(#sysTopBar)" />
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

    # Ring geometry (r=44, circumference=276.46)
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

    <!-- Metrics Left -->
    <g font-family="{FONT_SANS}" font-size="13.5">
      <circle cx="34" cy="77" r="3.5" fill="#00F5D4" />
      <text x="48" y="81" fill="#8B949E">Total Contributions (1Y)</text>
      <text x="342" y="81" fill="#F0F6FC" font-weight="700" text-anchor="end">{contribs}</text>

      <circle cx="34" cy="108" r="3.5" fill="#38BDF8" />
      <text x="48" y="112" fill="#8B949E">Commits Pushed (1Y)</text>
      <text x="342" y="112" fill="#F0F6FC" font-weight="700" text-anchor="end">{commits}</text>

      <circle cx="34" cy="139" r="3.5" fill="#A78BFA" />
      <text x="48" y="143" fill="#8B949E">Pull Requests (Merged OSS / All)</text>
      <text x="342" y="143" fill="#F0F6FC" font-weight="700" text-anchor="end">{merged} / {prs}</text>

      <circle cx="34" cy="170" r="3.5" fill="#FBBF24" />
      <text x="48" y="174" fill="#8B949E">Public Repositories</text>
      <text x="342" y="174" fill="#F0F6FC" font-weight="700" text-anchor="end">{repos}</text>

      <circle cx="34" cy="201" r="3.5" fill="#34D399" />
      <text x="48" y="205" fill="#8B949E">Issues &amp; Streak (Cur / Max)</text>
      <text x="342" y="205" fill="#F0F6FC" font-weight="700" text-anchor="end">{issues}  ·  {current}d / {longest}d</text>
    </g>

    <!-- Rank Ring Right -->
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


def render_leetcode_card(lc: dict[str, Any]) -> str:
    w, h = 1100, 245
    solved_all = max(1, int(lc["solved_all"]))
    easy = int(lc["solved_easy"])
    med = int(lc["solved_medium"])
    hard = int(lc["solved_hard"])
    rating = int(lc["rating"])
    top_pct = float(lc["top_percentage"])
    g_rank = int(lc["global_ranking"])
    contests = int(lc["attended_contests"])
    max_streak = int(lc["max_streak"])
    active_days = int(lc["active_days"])
    badge = esc(lc["badge_title"].upper())

    # Donut ring segments (r=52, c=326.73)
    r = 52
    c = 2 * math.pi * r
    e_len = c * (easy / solved_all)
    m_len = c * (med / solved_all)
    h_len = max(2.0, c - e_len - m_len)

    # Bar widths (max bar 160px)
    e_bar = max(8.0, 160.0 * (easy / solved_all))
    m_bar = max(8.0, 160.0 * (med / solved_all))
    h_bar = max(8.0, 160.0 * (hard / solved_all))

    # Top domain chips (2 columns x 4 rows)
    chips = []
    for idx, (label, cnt) in enumerate(lc["top_tags"][:8]):
        col = idx % 2
        row = idx // 2
        cx = 768 + col * 154
        cy = 96 + row * 33
        chips.append(f"""    <rect x="{cx}" y="{cy}" width="144" height="26" rx="7" fill="#161B22" stroke="#30363D" stroke-width="1" />
    <text x="{cx + 10}" y="{cy + 17}" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="11.5" font-weight="500">{esc(label)}</text>
    <text x="{cx + 134}" y="{cy + 17}" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" text-anchor="end">{cnt}</text>""")

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
{svg_shell_defs("lc", w, h, "#FFA116", "#00F5D4")}
  <g clip-path="url(#lcClip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#lcBg)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#lcDots)" />
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#lcGlow)" />

    <!-- Left Column: Contest & Knight Status -->
    <text x="28" y="38" fill="#FFA116" font-family="{FONT_SANS}" font-size="18" font-weight="700">LeetCode Profile</text>
    <text x="180" y="38" fill="#8B949E" font-family="{FONT_MONO}" font-size="12.5">@{LEETCODE_USER}</text>
    <rect x="268" y="20" width="76" height="23" rx="11.5" fill="#FFA116" fill-opacity="0.16" stroke="#FFA116" stroke-opacity="0.6" stroke-width="1" />
    <text x="306" y="35.5" fill="#FBBF24" font-family="{FONT_MONO}" font-size="11" font-weight="700" text-anchor="middle">{badge}</text>

    <text x="28" y="102" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="44" font-weight="800">{rating}</text>
    <rect x="148" y="74" width="102" height="24" rx="6" fill="#00F5D4" fill-opacity="0.12" stroke="#00F5D4" stroke-opacity="0.4" stroke-width="1" />
    <text x="199" y="90" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" text-anchor="middle">TOP {top_pct}%</text>

    <text x="28" y="130" fill="#8B949E" font-family="{FONT_SANS}" font-size="13">Contest Rating  ·  Global #{g_rank:,}  ·  {contests} Contests</text>

    <line x1="28" y1="152" x2="344" y2="152" stroke="#21262D" stroke-width="1" />
    <text x="28" y="178" fill="#E6EDF3" font-family="{FONT_SANS}" font-size="13" font-weight="600">Badges &amp; Consistency</text>
    <text x="28" y="201" fill="#8B949E" font-family="{FONT_SANS}" font-size="12.5">200 Days '26 · Jan–Mar Challenges · 100% C++</text>
    <text x="28" y="223" fill="#00F5D4" font-family="{FONT_MONO}" font-size="11.5" font-weight="600">Max Streak: {max_streak}d  ·  Active Days: {active_days}</text>

    <!-- Vertical Divider 1 -->
    <line x1="364" y1="24" x2="364" y2="221" stroke="#21262D" stroke-width="1" />

    <!-- Center Column: Donut & Difficulty Breakdown -->
    <text x="390" y="38" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="16.5" font-weight="700">Problems Solved</text>
    <text x="724" y="38" fill="#8B949E" font-family="{FONT_MONO}" font-size="11.5" text-anchor="end">500+ across platforms</text>

    <circle cx="452" cy="134" r="{r}" stroke="#1F2937" stroke-width="11" />
    <circle cx="452" cy="134" r="{r}" stroke="#00B8A3" stroke-width="11"
      stroke-dasharray="{e_len:.2f} {c:.2f}" transform="rotate(-90 452 134)" />
    <circle cx="452" cy="134" r="{r}" stroke="#FFC01E" stroke-width="11"
      stroke-dasharray="{m_len:.2f} {c:.2f}" stroke-dashoffset="-{e_len:.2f}" transform="rotate(-90 452 134)" />
    <circle cx="452" cy="134" r="{r}" stroke="#FF375F" stroke-width="11"
      stroke-dasharray="{h_len:.2f} {c:.2f}" stroke-dashoffset="-{e_len + m_len:.2f}" transform="rotate(-90 452 134)" />

    <text x="452" y="132" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="28" font-weight="800" text-anchor="middle">{solved_all}</text>
    <text x="452" y="152" fill="#8B949E" font-family="{FONT_MONO}" font-size="10.5" text-anchor="middle">SOLVED</text>

    <!-- Difficulty Bars -->
    <text x="538" y="84" fill="#00B8A3" font-family="{FONT_SANS}" font-size="13" font-weight="700">Easy</text>
    <text x="698" y="84" fill="#F0F6FC" font-family="{FONT_MONO}" font-size="13" font-weight="700" text-anchor="end">{easy}</text>
    <rect x="538" y="92" width="160" height="8" rx="4" fill="#1F2937" />
    <rect x="538" y="92" width="{e_bar:.1f}" height="8" rx="4" fill="#00B8A3" />

    <text x="538" y="132" fill="#FFC01E" font-family="{FONT_SANS}" font-size="13" font-weight="700">Medium</text>
    <text x="698" y="132" fill="#F0F6FC" font-family="{FONT_MONO}" font-size="13" font-weight="700" text-anchor="end">{med}</text>
    <rect x="538" y="140" width="160" height="8" rx="4" fill="#1F2937" />
    <rect x="538" y="140" width="{m_bar:.1f}" height="8" rx="4" fill="#FFC01E" />

    <text x="538" y="180" fill="#FF375F" font-family="{FONT_SANS}" font-size="13" font-weight="700">Hard</text>
    <text x="698" y="180" fill="#F0F6FC" font-family="{FONT_MONO}" font-size="13" font-weight="700" text-anchor="end">{hard}</text>
    <rect x="538" y="188" width="160" height="8" rx="4" fill="#1F2937" />
    <rect x="538" y="188" width="{h_bar:.1f}" height="8" rx="4" fill="#FF375F" />

    <!-- Vertical Divider 2 -->
    <line x1="744" y1="24" x2="744" y2="221" stroke="#21262D" stroke-width="1" />

    <!-- Right Column: Algorithmic Domains -->
    <text x="768" y="38" fill="#F0F6FC" font-family="{FONT_SANS}" font-size="16.5" font-weight="700">Core DSA Domains</text>
    <text x="768" y="64" fill="#8B949E" font-family="{FONT_SANS}" font-size="12.5">Top verified topic counts on LeetCode</text>
{chr(10).join(chips)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" stroke="#30363D" stroke-width="1.5" />
  <rect x="40" y="1" width="{w - 80}" height="2" rx="1" fill="url(#lcTopBar)" />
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

    # Grid lines + Y labels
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

    # X date labels every ~5 days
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
    lc = fetch_leetcode_data(cached.get("leetcode", DEFAULT_DATA["leetcode"]))

    snapshot = {"github": gh, "leetcode": lc}
    DATA_CACHE_PATH.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    outputs = {
        ASSETS_DIR / "hero-banner.svg": render_hero_banner(gh, lc),
        ASSETS_DIR / "whoami.svg": render_whoami(gh, lc),
        ASSETS_DIR / "sysinfo.svg": render_sysinfo(),
        ASSETS_DIR / "github-stats.svg": render_github_stats(gh),
        ASSETS_DIR / "top-langs.svg": render_top_langs(gh),
        ASSETS_DIR / "leetcode-card.svg": render_leetcode_card(lc),
        ASSETS_DIR / "activity-graph.svg": render_activity_graph(gh),
    }
    for path, content in outputs.items():
        path.write_text(content + "\n", encoding="utf-8")
        print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
