#!/usr/bin/env python3
"""Generate README.md (and its banner art) from the per-platform certs.json files.

    python3 build.py                 build README.md, assets/, badges/
    python3 build.py --check         exit 1 if README.md would change
    python3 build.py --root DIR      read platforms from DIR (default: the real run folder)
    python3 build.py --repo DIR      write into DIR (default: the folder holding this script)

Only rows with "public": true are published. Every published entry is one cell
carrying the marker <!-- cert -->, so `grep -c '<!-- cert -->' README.md`
equals the number of public rows.
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

DEFAULT_ROOT = Path("/data/Projects/cert-runs/julieneill")
SKIP_DIRS = {"work", "tasks"}
MARKER = "<!-- cert -->"
PER_ROW = 4
BADGE_WIDTH = 120

OWNER = "Julie Neill"
ROLE = "Independent AI Consultant"

ISSUERS = {
    "amd": "AMD",
    "analyticsvidhya": "Analytics Vidhya",
    "anthropic": "Anthropic",
    "aws": "AWS",
    "bluedot": "BlueDot Impact",
    "cognitiveclass": "Cognitive Class",
    "cs50ai": "Harvard CS50 AI",
    "databricks": "Databricks",
    "deeplearning-ai": "DeepLearning.AI",
    "elastic": "Elastic",
    "elementsofai": "Elements of AI",
    "freecodecamp": "freeCodeCamp",
    "google": "Google",
    "hplife": "HP LIFE",
    "huggingface": "Hugging Face",
    "ibm": "IBM",
    "kaggle": "Kaggle",
    "langchain": "LangChain",
    "linuxfoundation": "Linux Foundation",
    "microsoft": "Microsoft",
    "mongodb": "MongoDB",
    "neo4j": "Neo4j",
    "nvidia": "NVIDIA",
    "openai": "OpenAI",
    "sap": "SAP",
    "seo-geo-aeo": "SEO, GEO and AEO",
    "snowflake": "Snowflake",
    "trailhead": "Salesforce Trailhead",
    "ultralytics": "Ultralytics",
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
RASTER = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
PLACEHOLDER = "badges/placeholder.svg"
CELL_WIDTH = 205  # GitHub shrink-wraps tables; a spacer in every cell keeps all grids the same width
SPACER = f'<img src="assets/spacer.svg" width="{CELL_WIDTH}" height="1" alt="">'


# ---------------------------------------------------------------- data


def issuer_name(slug):
    return ISSUERS.get(slug) or slug.replace("-", " ").replace("_", " ").title()


def pretty_date(iso):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m or not 1 <= int(m[2]) <= 12:
        return iso or ""
    return f"{MONTHS[int(m[2]) - 1]} {int(m[3])}, {m[1]}"


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


def load_entries(root):
    entries = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        if folder.name.startswith("_") or folder.name in SKIP_DIRS:
            continue
        f = folder / "certs.json"
        if not f.is_file() or not f.read_text().strip():
            continue
        try:
            rows = json.loads(f.read_text())
        except json.JSONDecodeError as e:
            warn(f"{f}: invalid JSON ({e}); skipped")
            continue
        if not isinstance(rows, list):
            warn(f"{f}: expected a JSON array; skipped")
            continue
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or row.get("public") is not True:
                continue
            course, url = str(row.get("course") or "").strip(), str(row.get("url") or "").strip()
            if not course or not url:
                warn(f"{f} row {i}: public but missing course or url; skipped")
                continue
            entries.append({
                "slug": folder.name,
                "issuer": str(row.get("issuer") or "").strip() or issuer_name(folder.name),
                "course": course,
                "url": url,
                "issued": str(row.get("issued") or "").strip(),
                "image": str(row.get("image") or "").strip(),
                "folder": folder,
            })
    return entries


def safe_name(rel):
    p = Path(rel)
    stem = re.sub(r"[^a-z0-9]+", "-", p.stem.lower()).strip("-") or "badge"
    return stem + p.suffix.lower()


def resolve_images(entries):
    """Pick the thumbnail for each entry. Sets e['src'] (source file or None)
    and e['dest'] (repo-relative path, or the placeholder)."""
    used = {}
    for e in sorted(entries, key=lambda e: (e["slug"], e["image"], e["course"])):
        src = None
        if e["image"]:
            cand = e["folder"] / e["image"]
            if cand.suffix.lower() == ".pdf":
                cand = cand.with_suffix(".png")
            if cand.is_file() and cand.suffix.lower() in RASTER:
                src = cand
        e["src"] = src
        if not src:
            e["dest"] = PLACEHOLDER
            continue
        name = safe_name(src.name)
        key = (e["slug"], name)
        digest = hashlib.sha1(src.read_bytes()).hexdigest()
        if used.get(key, digest) != digest:
            name = f"{Path(name).stem}-{digest[:8]}{Path(name).suffix}"
            key = (e["slug"], name)
        used[key] = digest
        e["dest"] = f"badges/{e['slug']}/{name}"


def sort_entries(entries):
    entries.sort(key=lambda e: (e["issued"] or "0000", e["course"].lower(), e["url"]))
    entries.sort(key=lambda e: e["issued"] or "0000", reverse=True)


# ---------------------------------------------------------------- art

PALETTES = {
    "light": dict(bg1="#F6F7FF", bg2="#E9ECFF", line="#C9CFF2", ink="#161A3A", muted="#565C85",
                  accent="#3B40D9", amber="#B7791F", tile="#FFFFFF", tilebd="#D5D9F3"),
    "dark": dict(bg1="#0D1117", bg2="#161B33", line="#2C3260", ink="#EEF0FF", muted="#9AA1CF",
                 accent="#A5ABFF", amber="#F2B84B", tile="#12172A", tilebd="#2B3158"),
}
SERIF = "ui-serif, Georgia, Cambria, 'Times New Roman', serif"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def banner_svg(mode, total):
    c = PALETTES[mode]
    ticks = "".join(
        f'<line x1="770" y1="42" x2="770" y2="{48 if n % 5 else 54}" transform="rotate({n * 6} 770 120)"/>'
        for n in range(60))
    if total:
        seal_text = (f'<text x="770" y="132" text-anchor="middle" font-family="{SERIF}" font-size="52" '
                     f'font-weight="700" fill="{c["ink"]}">{total}</text>'
                     f'<text x="770" y="154" text-anchor="middle" font-family="{SANS}" font-size="11" '
                     f'font-weight="700" letter-spacing="2.2" fill="{c["amber"]}">VERIFIED</text>')
    else:
        seal_text = (f'<text x="770" y="126" text-anchor="middle" font-family="{SANS}" font-size="12" '
                     f'font-weight="700" letter-spacing="2.4" fill="{c["amber"]}">IN</text>'
                     f'<text x="770" y="146" text-anchor="middle" font-family="{SANS}" font-size="12" '
                     f'font-weight="700" letter-spacing="2.4" fill="{c["amber"]}">PROGRESS</text>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 240" role="img" aria-label="{OWNER}, {ROLE}: certifications and badges">
<defs>
<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["bg1"]}"/><stop offset="1" stop-color="{c["bg2"]}"/></linearGradient>
<pattern id="d" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.1" fill="{c["line"]}" opacity=".55"/></pattern>
</defs>
<rect x=".5" y=".5" width="899" height="239" rx="18" fill="url(#g)" stroke="{c["line"]}"/>
<rect x=".5" y=".5" width="899" height="239" rx="18" fill="url(#d)"/>
<path d="M0 196 C 180 150, 330 232, 520 190 S 780 170, 900 205" fill="none" stroke="{c["amber"]}" stroke-width="1.5" opacity=".55"/>
<path d="M0 210 C 190 168, 340 244, 530 204 S 790 186, 900 219" fill="none" stroke="{c["accent"]}" stroke-width="1.5" opacity=".4"/>
<text x="56" y="74" font-family="{SANS}" font-size="13" font-weight="700" letter-spacing="3.4" fill="{c["accent"]}">CERTIFICATIONS &amp; BADGES</text>
<text x="54" y="136" font-family="{SERIF}" font-size="68" font-weight="700" letter-spacing="-1.5" fill="{c["ink"]}">{OWNER}</text>
<text x="56" y="172" font-family="{SANS}" font-size="24" font-weight="500" fill="{c["muted"]}">{ROLE}</text>
<g fill="{c["tile"]}" stroke="{c["amber"]}" stroke-width="1.5"><circle cx="770" cy="120" r="84"/></g>
<circle cx="770" cy="120" r="64" fill="none" stroke="{c["accent"]}" stroke-width="1.5" opacity=".55"/>
<g stroke="{c["amber"]}" stroke-width="1.5" opacity=".8">{ticks}</g>
{seal_text}
</svg>
'''


def stats_svg(mode, total, issuers, latest):
    c = PALETTES[mode]
    cells = [(str(total), "CREDENTIALS"), (str(issuers), "ISSUERS"),
             (pretty_date(latest) if latest else "Soon", "LATEST EARNED")]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 104" role="img" '
           f'aria-label="{total} credentials from {issuers} issuers, latest earned {pretty_date(latest) or "not yet"}">']
    for i, (big, label) in enumerate(cells):
        x = 0.5 + i * 303
        size = 40 if i < 2 else 30
        out.append(
            f'<rect x="{x}" y=".5" width="293" height="103" rx="14" fill="{c["tile"]}" stroke="{c["tilebd"]}"/>'
            f'<rect x="{x + 22}" y="22" width="26" height="3" rx="1.5" fill="{c["amber"]}"/>'
            f'<text x="{x + 22}" y="66" font-family="{SERIF}" font-size="{size}" font-weight="700" fill="{c["ink"]}">{html.escape(big)}</text>'
            f'<text x="{x + 22}" y="90" font-family="{SANS}" font-size="11" font-weight="700" letter-spacing="2.2" fill="{c["muted"]}">{label}</text>')
    out.append("</svg>\n")
    return "\n".join(out)


def placeholder_svg():
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 170" role="img" aria-label="Certificate">
<rect x="1.5" y="1.5" width="237" height="167" rx="12" fill="#8B93C9" fill-opacity=".12" stroke="#8B93C9" stroke-opacity=".55" stroke-width="3" stroke-dasharray="9 7"/>
<circle cx="120" cy="72" r="26" fill="none" stroke="#8B93C9" stroke-opacity=".8" stroke-width="4"/>
<path d="M105 92 L98 128 L120 116 L142 128 L135 92" fill="none" stroke="#8B93C9" stroke-opacity=".8" stroke-width="4" stroke-linejoin="round"/>
</svg>
'''


def picture(name, alt, width="100%"):
    return (f'<picture>\n'
            f'  <source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">\n'
            f'  <img src="assets/{name}-light.svg" alt="{html.escape(alt, quote=True)}" width="{width}">\n'
            f'</picture>')


# ---------------------------------------------------------------- readme


def gh_anchor(text):
    t = re.sub(r"[^\w\- ]", "", text.lower())
    return t.replace(" ", "-")


def cell(e):
    esc = html.escape
    url = esc(e["url"], quote=True)
    course = esc(e["course"])
    alt = esc(f'{e["course"]} badge', quote=True)
    date = pretty_date(e["issued"])
    date_html = f"<br><sub>Issued {esc(date)}</sub>" if date else ""
    return (f'<td align="center" valign="top" width="{100 // PER_ROW}%">'
            f'<a href="{url}"><img src="{e["dest"]}" width="{BADGE_WIDTH}" alt="{alt}"><br>'
            f'<sub><b>{course}</b></sub></a>{date_html}<br>{SPACER} {MARKER}</td>')


def section(issuer, items):
    n = len(items)
    rows = []
    for i in range(0, n, PER_ROW):
        chunk = [cell(e) for e in items[i:i + PER_ROW]]
        chunk += [f'<td width="{100 // PER_ROW}%">{SPACER}</td>'] * (PER_ROW - len(chunk))
        rows.append("<tr>\n" + "\n".join(chunk) + "\n</tr>")
    latest = pretty_date(items[0]["issued"])
    meta = f'{n} credential{"s" if n != 1 else ""}' + (f" · latest {latest}" if latest else "")
    return (f"## {issuer}\n\n<sub>{meta}</sub>\n\n"
            f'<table width="100%">\n' + "\n".join(rows) + "\n</table>\n")


def build_readme(entries):
    groups = defaultdict(list)
    for e in entries:
        groups[e["issuer"]].append(e)
    order = sorted(groups, key=lambda k: (-len(groups[k]), k.lower()))
    total, issuers = len(entries), len(order)
    latest = max((e["issued"] for e in entries if e["issued"]), default="")

    stats_alt = (f"{total} credentials from {issuers} issuers, latest earned {pretty_date(latest)}"
                 if total else "No credentials published yet")
    out = [
        '<div align="center">\n',
        picture("banner", f"{OWNER}, {ROLE}: certifications and badges"),
        "\n<br><br>\n",
        picture("stats", stats_alt),
        "\n</div>\n",
    ]
    if total:
        nav = " · ".join(f"[{k}](#{gh_anchor(k)}) <sub>{len(groups[k])}</sub>" for k in order)
        out.append(f'\n<p align="center"><sub>JUMP TO</sub><br>\n\n{nav}\n\n</p>\n')
        out.append(f"\nEvery credential below links to its public verification page. "
                   f"Select a badge to confirm it at the source.\n")
        for k in order:
            out.append("\n" + section(k, groups[k]))
        foot = f"Last updated with the most recent credential, earned {pretty_date(latest)}." if latest else ""
    else:
        out.append(
            "\n<br>\n\n> [!NOTE]\n"
            "> **Collection in progress.** Free AI course certificates and badges are being earned "
            "and added here as each public verification link goes live. Check back soon.\n")
        foot = "Last updated: no credentials published yet."
    out.append(
        '\n---\n\n<p align="center"><sub>'
        f"{foot}<br>Generated by <code>build.py</code>; only credentials with a public verification link are listed."
        "</sub></p>\n")
    return "".join(out)


# ---------------------------------------------------------------- io


def write_if_changed(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


def sync_badges(repo, entries):
    keep = {PLACEHOLDER}
    for e in entries:
        if e["src"]:
            dest = repo / e["dest"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists() or dest.read_bytes() != e["src"].read_bytes():
                shutil.copyfile(e["src"], dest)
            keep.add(e["dest"])
    base = repo / "badges"
    for f in sorted(base.rglob("*")) if base.exists() else []:
        if f.is_file() and f.relative_to(repo).as_posix() not in keep:
            f.unlink()
    for d in sorted(base.rglob("*"), reverse=True) if base.exists() else []:
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="folder holding the platform folders")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent, help="repo to write into")
    ap.add_argument("--check", action="store_true", help="exit 1 if README.md would change; write nothing")
    args = ap.parse_args()

    if not args.root.is_dir():
        sys.exit(f"error: root {args.root} is not a directory")
    entries = load_entries(args.root)
    resolve_images(entries)
    sort_entries(entries)
    readme = build_readme(entries)
    n = len(entries)
    if readme.count(MARKER) != n:
        sys.exit(f"error: README has {readme.count(MARKER)} markers for {n} entries")

    target = args.repo / "README.md"
    if args.check:
        current = target.read_text() if target.exists() else None
        if current != readme:
            print(f"README.md is out of date ({n} public entries)")
            return 1
        print(f"README.md is up to date ({n} entries)")
        return 0

    latest = max((e["issued"] for e in entries if e["issued"]), default="")
    issuers = len({e["issuer"] for e in entries})
    for mode in PALETTES:
        write_if_changed(args.repo / "assets" / f"banner-{mode}.svg", banner_svg(mode, n))
        write_if_changed(args.repo / "assets" / f"stats-{mode}.svg", stats_svg(mode, n, issuers, latest))
    write_if_changed(args.repo / PLACEHOLDER, placeholder_svg())
    write_if_changed(args.repo / "assets" / "spacer.svg",
                     '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>\n')
    sync_badges(args.repo, entries)
    write_if_changed(target, readme)
    print(f"{n} entries written ({issuers} issuers) to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
