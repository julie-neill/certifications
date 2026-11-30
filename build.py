#!/usr/bin/env python3
"""Build README.md, assets/ and badges/ from per-platform certs.json files.

Usage:
    python3 build.py [--root DIR] [--out DIR] [--check]

ROOT holds one folder per platform, each with certs.json (array of
{course, url, issued, image, public, issuer?}) and the badge images it names.
OUT is the repository checkout (default: the folder holding this script).
Only entries with public == true are published. Output is a pure function of
the input data, so a second run on the same data rewrites identical files.
--check writes nothing and exits 1 if README.md would change.

Every published entry is one table cell carrying the marker <!-- cert -->,
so `grep -c '<!-- cert -->' README.md` equals the number of public rows.
"""
import argparse
import hashlib
import html
import json
import math
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote

DEFAULT_ROOT = "/data/Projects/cert-runs/julieneill"
SKIP_DIRS = {"work", "tasks"}
OWNER = "Julie Neill"
ROLE = "Independent AI Consultant"
MARKER = "<!-- cert -->"
THUMB_HEIGHT = 60
THUMB_CELL = 88
TEXT_CELL = 760  # spacer width: makes every issuer table fill the page the same way
ISSUER_ALIASES = {"SE Ranking Academy": "SE Ranking"}
CHUNK = 20  # rows per table before a back link repeats
PLACEHOLDER = "assets/certificate.svg"
SPACER = "assets/spacer.svg"
RASTER = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}

ISSUERS = {
    "anthropic": ("Anthropic Academy", "https://anthropic.skilljar.com"),
    "openai": ("OpenAI Academy", "https://academy.openai.com"),
    "huggingface": ("Hugging Face Learn", "https://huggingface.co/learn"),
    "langchain": ("LangChain Academy", "https://academy.langchain.com"),
    "neo4j": ("Neo4j GraphAcademy", "https://graphacademy.neo4j.com"),
    "amd": ("AMD AI Academy", "https://academy.amd.com"),
    "analyticsvidhya": ("Analytics Vidhya", "https://courses.analyticsvidhya.com"),
    "microsoft": ("Microsoft Learn", "https://learn.microsoft.com/training"),
    "databricks": ("Databricks Academy", "https://customer-academy.databricks.com"),
    "ibm": ("IBM SkillsBuild", "https://skillsbuild.org"),
    "trailhead": ("Salesforce Trailhead", "https://trailhead.salesforce.com"),
    "sap": ("SAP Learning", "https://learning.sap.com"),
    "snowflake": ("Snowflake", "https://training.snowflake.com"),
    "hplife": ("HP LIFE", "https://www.life-global.org"),
    "bluedot": ("BlueDot Impact", "https://bluedot.org"),
    "elastic": ("Elastic", "https://learn.elastic.co"),
    "linuxfoundation": ("Linux Foundation", "https://training.linuxfoundation.org"),
    "kaggle": ("Kaggle Learn", "https://www.kaggle.com/learn"),
    "google": ("Google Skills", "https://www.cloudskillsboost.google"),
    "nvidia": ("NVIDIA Deep Learning Institute", "https://learn.nvidia.com"),
    "ultralytics": ("Ultralytics", "https://www.ultralytics.com"),
    "deeplearning-ai": ("DeepLearning.AI", "https://www.deeplearning.ai"),
    "elementsofai": ("Elements of AI", "https://www.elementsofai.com"),
    "cs50ai": ("Harvard CS50 AI", "https://cs50.harvard.edu/ai"),
    "mongodb": ("MongoDB University", "https://learn.mongodb.com"),
    "aws": ("AWS Skill Builder", "https://skillbuilder.aws"),
    "freecodecamp": ("freeCodeCamp", "https://www.freecodecamp.org"),
    "cognitiveclass": ("Cognitive Class", "https://cognitiveclass.ai"),
    "seo-geo-aeo": ("SEO, GEO and AEO", None),
}

PALETTES = {
    "light": {"bg": "#EEF2F6", "ink": "#14213D", "sub": "#4A5A73",
              "line": "#9DB0C8", "seal": "#0F8B8D", "rule": "#0F8B8D"},
    "dark": {"bg": "#111A2E", "ink": "#EAF0F8", "sub": "#9FB1C9",
             "line": "#2B3F5C", "seal": "#35C4C0", "rule": "#35C4C0"},
}


# ---------------------------------------------------------------- data

def issuer_name(slug):
    if slug in ISSUERS:
        return ISSUERS[slug][0]
    return slug.replace("-", " ").replace("_", " ").title()


def issuer_site(slug):
    return ISSUERS.get(slug, (None, None))[1]


def parse_date(value):
    """Return a date for ISO-ish strings, else None."""
    if not isinstance(value, str):
        return None
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", value)
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _neg_ordinal(issued):
    d = parse_date(issued)
    return -d.toordinal() if d else 0


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


def load_public(root):
    """Return {group: [entry, ...]} holding only public entries.

    A group is the entry's own `issuer` when set, else the platform slug.
    Entries are sorted newest first, then by course name."""
    root = Path(root)
    found = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        slug = re.sub(r"-[b-d]$", "", folder.name)  # "-b"/"-c"/"-d" folders are extra workers on the same platform
        if slug.startswith("_") or slug in SKIP_DIRS:
            continue
        certs_file = folder / "certs.json"
        if not certs_file.is_file():
            continue
        text = certs_file.read_text(encoding="utf-8").strip()
        if not text:
            continue
        try:
            rows = json.loads(text)
        except ValueError as e:
            warn(f"{certs_file}: invalid JSON ({e}); skipped")
            continue
        if not isinstance(rows, list):
            warn(f"{certs_file}: expected a JSON array; skipped")
            continue
        for row in rows:
            if not isinstance(row, dict) or row.get("public") is not True:
                continue
            if not str(row.get("course", "")).strip():
                continue
            own = str(row.get("issuer") or "").strip()
            own = ISSUER_ALIASES.get(own, own)
            key = own or slug
            found.setdefault(key, []).append(
                dict(row, _src=folder, _slug=slug, _own_issuer=bool(own)))
    for entries in found.values():
        entries.sort(key=lambda r: (_neg_ordinal(r.get("issued")),
                                    str(r["course"]).casefold(), str(r.get("url", ""))))
    return found


def group_name(key, entries):
    return key if entries[0]["_own_issuer"] else issuer_name(key)


def group_site(key, entries):
    return None if entries[0]["_own_issuer"] else issuer_site(key)


def sorted_issuers(found):
    """Most credentials first, then pretty name."""
    return sorted(found, key=lambda k: (-len(found[k]), group_name(k, found[k]).casefold(), k))


# -------------------------------------------------------------- badges

def safe_name(rel):
    p = Path(rel)
    stem = re.sub(r"[^a-z0-9]+", "-", p.stem.lower()).strip("-") or "badge"
    return stem + p.suffix.lower()


def plan_badges(found):
    """Set e['_badge'] (repo-relative path or None) and e['_badge_src'] on each
    entry. PDFs use a sibling .png of the same stem; otherwise no thumbnail."""
    used = {}
    flat = [e for k in sorted(found) for e in found[k]]
    for e in sorted(flat, key=lambda e: (e["_slug"], str(e.get("image", "")), str(e["course"]))):
        e["_badge"] = e["_badge_src"] = None
        img = str(e.get("image") or "").strip()
        if not img:
            continue
        cand = e["_src"] / img
        if cand.suffix.lower() == ".pdf":
            cand = cand.with_suffix(".png")
        if not cand.is_file() or cand.suffix.lower() not in RASTER:
            continue
        name = safe_name(cand.name)
        digest = hashlib.sha1(cand.read_bytes()).hexdigest()
        if used.get((e["_slug"], name), digest) != digest:
            name = f"{Path(name).stem}-{digest[:8]}{Path(name).suffix}"
        used[(e["_slug"], name)] = digest
        e["_badge"] = f"badges/{e['_slug']}/{name}"
        e["_badge_src"] = cand


# ------------------------------------------------------------ rendering

def fmt_day(issued):
    d = parse_date(issued)
    if d:
        return f"{d.day} {d.strftime('%b %Y')}"
    return str(issued).strip() if issued else ""


def fmt_month(d):
    return d.strftime("%b %Y")


def shield(label, message, color="0F8B8D"):
    def enc(s):
        return quote(s.replace("-", "--").replace("_", "__"), safe="")
    return (f"https://img.shields.io/badge/{enc(label)}-{enc(message)}-{color}"
            f"?style=for-the-badge&labelColor=14213D")


def slugify(heading):
    s = re.sub(r"[^\w\- ]", "", heading.lower())
    return s.replace(" ", "-")


def safe_url(url):
    return url.strip() if isinstance(url, str) and re.match(r"https?://", url.strip()) else None


def esc(s):
    return html.escape(str(s), quote=True)


def row(entry, issuer):
    course = esc(entry["course"])
    url = safe_url(entry.get("url"))
    rel = entry.get("_badge")
    if rel:
        img = (f'<img src="{esc(quote(rel))}" height="{THUMB_HEIGHT}" '
               f'alt="{course}, {esc(issuer)} certificate">')
    else:
        img = (f'<img src="{PLACEHOLDER}" width="{round(THUMB_HEIGHT * 1.41)}" height="{THUMB_HEIGHT}" '
               f'alt="Certificate">')
    thumb = f'<a href="{esc(url)}">{img}</a>' if url else img
    title = f'<a href="{esc(url)}">{course}</a>' if url else course
    lines = [f"<b>{title}</b>"]
    issued = fmt_day(entry.get("issued"))
    if issued:
        lines.append(f"<sub>Issued {esc(issued)}</sub>")
    lines.append(f'<img src="{SPACER}" width="{TEXT_CELL}" height="1" alt="">')
    inner = "<br>\n".join(lines)
    return (f'<tr>\n<td align="center" valign="middle" width="{THUMB_CELL}">\n{thumb}\n</td>\n'
            f'<td valign="middle">\n{inner}\n{MARKER}\n</td>\n</tr>')


def issuer_table(entries, issuer):
    return "<table>\n" + "\n".join(row(e, issuer) for e in entries) + "\n</table>"


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def render_readme(found):
    order = sorted_issuers(found)
    total = sum(len(v) for v in found.values())
    dates = [d for v in found.values() for e in v
             if (d := parse_date(e.get("issued")))]
    updated = fmt_month(max(dates)) if dates else "soon"

    out = [
        '<p align="center">',
        '  <picture>',
        f'    <source media="(prefers-color-scheme: dark)" srcset="assets/{header_name("dark")}">',
        f'    <img src="assets/{header_name("light")}" alt="" width="100%">',
        '  </picture>',
        '</p>',
        '',
        f'# {OWNER}',
        '',
        ROLE,
        '',
    ]

    if total == 0:
        out += [
            '<p align="center">',
            f'  <img alt="0 credentials" src="{shield("credentials", "0")}">',
            f'  <img alt="Status: on the way" src="{shield("status", "on the way", "4A5A73")}">',
            '</p>',
            '',
            '<h2 align="center">Certificates are on the way</h2>',
            '',
            '<p align="center">',
            '  Courses are in progress. Each finished credential will appear here with its badge,',
            '  the date it was issued, and a link to the issuer\'s public verification page.',
            '</p>',
            '',
        ]
        return "\n".join(out).rstrip() + "\n"

    out += [
        '<p align="center">',
        f'  <img alt="{plural(total, "credential")}" src="{shield("credentials", str(total))}">',
        f'  <img alt="{plural(len(order), "issuer")}" src="{shield("issuers", str(len(order)))}">',
        f'  <img alt="Latest earned {updated}" src="{shield("latest earned", updated)}">',
        '</p>',
        '',
    ]
    names = {k: group_name(k, found[k]) for k in order}
    out += [
        '<p align="center"><b>'
        f'{plural(total, "public credential")} from {plural(len(order), "issuer")}.</b><br>'
        'Free AI course certificates and badges. Every entry links to the issuer\'s own verification page.</p>',
        '',
    ]
    if len(order) > 1:
        cols = 2
        cells = [
            f'<td align="center" valign="middle" width="{100 // cols}%">'
            f'<a href="#{slugify(names[k])}"><b>{esc(names[k])}</b></a><br>'
            f'<sub>{plural(len(found[k]), "credential")}</sub><br>'
            f'<img src="{SPACER}" width="380" height="1" alt=""></td>' for k in order]
        cells += ['<td></td>'] * (-len(cells) % cols)
        rows = ["<tr>" + "".join(cells[i:i + cols]) + "</tr>" for i in range(0, len(cells), cols)]
        out += ['## Browse by issuer', '',
                '<div align="center">', '', '<table width="100%">', *rows, '</table>', '', '</div>', '']
    out += ['---', '']

    for key in order:
        name = names[key]
        entries = found[key]
        site = group_site(key, entries)
        meta = plural(len(entries), "credential")
        if site:
            meta += f' · <a href="{esc(site)}">{esc(re.sub(r"^https?://", "", site))}</a>'
        meta += ' · <a href="#browse-by-issuer">Back to issuers</a>'
        back = '<p align="right"><sub><a href="#browse-by-issuer">Back to issuers</a></sub></p>'
        out += [f"## {name}", '', f"<sub>{meta}</sub>", '']
        for i in range(0, len(entries), CHUNK):
            out += [issuer_table(entries[i:i + CHUNK], name), '']
            if i + CHUNK < len(entries):
                out += [back, '']
        out += [back, '']

    return "\n".join(out).rstrip() + "\n"


# --------------------------------------------------------------- header

def _rosette(cx, cy, scale, R, r, d, turns, rot):
    pts = []
    n = 420
    k = (R - r) / r
    for i in range(n + 1):
        t = turns * 2 * math.pi * i / n
        x = (R - r) * math.cos(t) + d * math.cos(k * t)
        y = (R - r) * math.sin(t) - d * math.sin(k * t)
        xr = x * math.cos(rot) - y * math.sin(rot)
        yr = x * math.sin(rot) + y * math.cos(rot)
        pts.append(f"{cx + xr * scale:.1f},{cy + yr * scale:.1f}")
    return "M" + " L".join(pts)


def header_name(mode):
    """Content-hashed filename so GitHub's image proxy never serves a stale banner."""
    digest = hashlib.sha256(header_svg(mode).encode("utf-8")).hexdigest()[:8]
    return f"header-{mode}-{digest}.svg"


def header_svg(mode):
    p = PALETTES[mode]
    w, h = 1280, 220
    cx, cy, k = 1140, 108, 0.78
    rosettes = []
    for i, (R, r, d, turns, op) in enumerate(
            [(100, 37, 62, 37, .95), (100, 29, 48, 29, .55), (100, 13, 22, 13, .4)]):
        path = _rosette(cx, cy, (1.0 - i * .17) * k, R, r, d, turns, i * .21)
        rosettes.append(f'<path d="{path}" fill="none" stroke="{p["seal"]}" '
                        f'stroke-width=".7" opacity="{op}"/>')
    waves = []
    for i in range(8):
        amp = 8 + i * 1.4
        ph = i * .55
        pts = " L".join(
            f"{x},{200 + amp * math.sin(x / 74 + ph) + 3 * math.sin(x / 23 + ph * 2):.1f}"
            for x in range(0, w + 1, 8))
        waves.append(f'<path d="M{pts}" fill="none" stroke="{p["line"]}" '
                     f'stroke-width=".8" opacity="{.9 - i * .07:.2f}"/>')
    sans = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Certifications">
<defs><clipPath id="c"><rect width="{w}" height="{h}" rx="16"/></clipPath></defs>
<g clip-path="url(#c)">
<rect width="{w}" height="{h}" fill="{p["bg"]}"/>
{chr(10).join(waves)}
{chr(10).join(rosettes)}
<circle cx="{cx}" cy="{cy}" r="7" fill="{p["seal"]}"/>
<rect x="64" y="64" width="64" height="6" rx="3" fill="{p["rule"]}"/>
<text x="60" y="150" font-family="{sans}" font-size="84" textLength="900" lengthAdjust="spacing" fill="{p["ink"]}">CERTIFICATIONS</text>
</g>
</svg>
'''


PLACEHOLDER_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 155 110" role="img" aria-label="Certificate">
<rect x="1.5" y="1.5" width="152" height="107" rx="8" fill="#8B9BB4" fill-opacity=".14" stroke="#8B9BB4" stroke-opacity=".6" stroke-width="2" stroke-dasharray="6 5"/>
<circle cx="77.5" cy="46" r="17" fill="none" stroke="#8B9BB4" stroke-opacity=".85" stroke-width="3"/>
<path d="M68 58 L63 84 L77.5 76 L92 84 L87 58" fill="none" stroke="#8B9BB4" stroke-opacity=".85" stroke-width="3" stroke-linejoin="round"/>
</svg>
'''
SPACER_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>\n'


# ----------------------------------------------------------------- main

def build(root=DEFAULT_ROOT, out=None, write=True):
    """Return (found, readme_text); with write=True also refresh assets and badges."""
    out = Path(out) if out else Path(__file__).resolve().parent
    found = load_public(root)
    plan_badges(found)
    readme = render_readme(found)
    if readme.count(MARKER) != sum(len(v) for v in found.values()):
        raise SystemExit("error: README marker count does not match public entries")
    if not write:
        return found, readme

    badges = out / "badges"
    if badges.exists():
        shutil.rmtree(badges)
    for entries in found.values():
        for e in entries:
            if e["_badge"]:
                dest = out / e["_badge"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(e["_badge_src"], dest)

    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    keep = {header_name(mode) for mode in PALETTES}
    for old in assets.glob("header-*.svg"):
        if old.name not in keep:
            old.unlink()
    for mode in PALETTES:
        (assets / header_name(mode)).write_text(header_svg(mode), encoding="utf-8")
    (assets / "certificate.svg").write_text(PLACEHOLDER_SVG, encoding="utf-8")
    (assets / "spacer.svg").write_text(SPACER_SVG, encoding="utf-8")
    (out / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    return found, readme


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--out", "--repo", dest="out", default=None)
    ap.add_argument("--check", action="store_true", help="exit 1 if README.md would change")
    args = ap.parse_args(argv)
    if not Path(args.root).is_dir():
        sys.exit(f"error: root {args.root} is not a directory")
    out = Path(args.out) if args.out else Path(__file__).resolve().parent
    found, readme = build(args.root, out, write=not args.check)
    total = sum(len(v) for v in found.values())
    if args.check:
        target = out / "README.md"
        if not target.exists() or target.read_text(encoding="utf-8") != readme:
            print(f"README.md is out of date ({total} public entries)")
            return 1
        print(f"README.md is up to date ({total} entries)")
        return 0
    print(f"{total} entries written ({plural(total, 'credential')} from {plural(len(found), 'issuer')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
