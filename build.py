#!/usr/bin/env python3
"""Build script for ryanpretzer.com.

Scans the file-based CMS content in content/<type>/<slug>.json, writes
content-manifest.json, and renders a fully baked static site into dist/:

  * dist/index.html is generated from templates/index.template.html with
    every content card rendered server-side (no runtime fetches needed)
    and the full content dataset embedded as a JSON block for the
    client-side modal interactions.
  * dist/robots.txt and dist/sitemap.xml are generated.
  * The rest of the site is copied from the repo root, excluding the
    repo-only material listed in EXCLUDE_* below (notably archive/,
    README files and other Markdown, which must not be deployed).

Python 3 standard library only. Run from the repo root:

    python3 build.py
"""

import json
import re
import shutil
import sys
from datetime import date
from html import escape as html_escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
CONTENT_DIR = ROOT / "content"
TEMPLATE = ROOT / "templates" / "index.template.html"
SITE_URL = "https://ryanpretzer.com"

# Content types in nav/display order.
CONTENT_TYPES = ["poetry", "artwork", "essays", "publications", "projects"]

# Directory names (at any depth) never copied into dist/.
EXCLUDE_DIRS = {".git", ".github", "archive", "dist", "templates"}
# File names never copied into dist/.
EXCLUDE_FILES = {".gitignore", "build.py"}
# Suffixes never copied into dist/ (covers README*.md and every other .md).
EXCLUDE_SUFFIXES = {".md"}

EMPTY_MESSAGES = {
    "poetry": "No writing published yet.",
    "artwork": "No artwork published yet.",
    "essays": "No essays published yet.",
    "publications": "No publications yet.",
    "projects": "No projects published yet.",
}


# --------------------------------------------------------------------------
# Content loading
# --------------------------------------------------------------------------

def date_sort_key(item):
    """Sort key for descending date order; missing/unparseable = oldest.

    Handles plain years ("2024"), ranges ("2022-2024", "2024-2025") and
    ISO dates ("2024-06-01"). Ranges sort by their latest year, matching
    the intent of "newest first".
    """
    raw = str(item.get("date") or "").strip()
    if not raw:
        return (0, 0, 0)
    try:
        d = date.fromisoformat(raw)
        return (d.year, d.month, d.day)
    except ValueError:
        pass
    years = [int(y) for y in re.findall(r"\d{4}", raw)]
    if years:
        return (max(years), 12, 31)
    return (0, 0, 0)


def load_content():
    """Return ({type: [item, ...]}, {type: [slug, ...]}) for published
    items, newest first. Slugs are file stems — an item's internal "id"
    field can differ from its file name (and does for one publication),
    and the manifest is consumed by file name."""
    content = {}
    slugs = {}
    for ctype in CONTENT_TYPES:
        type_dir = CONTENT_DIR / ctype
        pairs = []
        if type_dir.is_dir():
            for path in sorted(type_dir.glob("*.json")):
                with path.open(encoding="utf-8") as fh:
                    data = json.load(fh)
                if data.get("published") is False:
                    continue
                data.setdefault("id", path.stem)
                pairs.append((path.stem, data))
        # Stable, deterministic order: slug first, then date descending.
        pairs.sort(key=lambda pair: pair[0])
        pairs.sort(key=lambda pair: date_sort_key(pair[1]), reverse=True)
        slugs[ctype] = [slug for slug, _ in pairs]
        content[ctype] = [data for _, data in pairs]
    return content, slugs


def write_manifest(slugs):
    manifest = {ctype: slugs[ctype] for ctype in CONTENT_TYPES}
    out = ROOT / "content-manifest.json"
    with out.open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    return manifest


# --------------------------------------------------------------------------
# Card rendering (mirrors the templates in js/main.js)
# --------------------------------------------------------------------------

def esc(value):
    return html_escape(str(value) if value is not None else "", quote=True)


def poetry_card(item):
    item_id = esc(item.get("id", ""))
    manuscript = str(item.get("manuscript") or "")
    manuscript_link = ""
    if manuscript.strip():
        manuscript_link = (
            f'<a href="#" onclick="event.stopPropagation(); '
            f"openManuscriptModal('{item_id}'); return false;\" "
            'class="manuscript-link" style="margin-top: 12px; display: inline-block; '
            'font-size: 14px; color: var(--accent); text-decoration: underline; '
            'text-underline-offset: 3px;">Show manuscript</a>'
        )
    return f"""
    <article class="card poetry-card" data-id="{item_id}" onclick="openPoetryModal('{item_id}')">
      <div class="card-body">
        <h3 class="card-title">{esc(item.get('title'))}</h3>
        <p class="card-meta">{esc(item.get('date'))}</p>
        <p class="card-description">{esc(item.get('excerpt'))}</p>
        {manuscript_link}
      </div>
    </article>
  """


def artwork_card(item):
    item_id = esc(item.get("id", ""))
    title = esc(item.get("title"))
    thumbnail = item.get("thumbnail")
    if thumbnail:
        image_markup = (
            f'<img src="{esc(thumbnail)}" alt="{title}" class="card-image" '
            'loading="lazy" onerror="this.onerror=null; this.style.display=\'none\'; '
            'this.nextElementSibling.style.display=\'flex\';">\n'
            '      <div class="card-image-placeholder" style="display: none; '
            "background: linear-gradient(135deg, var(--soft), var(--card)); "
            "align-items: center; justify-content: center; color: var(--muted); "
            'font-size: 48px;">🎨</div>'
        )
    else:
        image_markup = (
            '<div class="card-image" style="background: linear-gradient(135deg, '
            "var(--soft), var(--card)); display: flex; align-items: center; "
            "justify-content: center; color: var(--muted); "
            'font-size: 48px;">🎨</div>'
        )
    meta = esc(item.get("date"))
    if item.get("series"):
        meta += f" • {esc(item['series'])}"
    if item.get("medium"):
        meta += f" • medium: {esc(item['medium'])}"
    return f"""
    <article class="card artwork-card" data-id="{item_id}" onclick="openArtworkModal('{item_id}')">
      {image_markup}
      <div class="card-body">
        <h3 class="card-title">{title}</h3>
        <p class="card-meta">{meta}</p>
        <p class="card-description">{esc(item.get('description'))}</p>
      </div>
    </article>
  """


def essay_card(item):
    return f"""
        <article class="card">
    <div class="card-body">
      <h3 class="card-title">{esc(item.get('title'))}</h3>
      <p class="card-meta">{esc(item.get('date'))}</p>
      <p class="card-description">{esc(item.get('excerpt'))}</p>
            </div>
  </article>
"""


def publication_card(item):
    links_html = ""
    if item.get("url"):
        links_html = (
            f'<a href="{esc(item["url"])}" target="_blank" rel="noopener" '
            'style="margin-top: 12px; display: inline-block; font-weight: 600; '
            'color: var(--color-accent-ochre);">View on WorldCat →</a>'
        )
    return f"""
    <article class="card">
      <div class="card-body">
        <h3 class="card-title">{esc(item.get('title'))}</h3>
        <p class="card-meta">{esc(item.get('date'))}</p>
        <p class="card-description">{esc(item.get('description'))}</p>
        {links_html}
      </div>
    </article>
  """


# Project link behaviour mirrored from js/main.js projectCardTemplate.
SUMMARY_PROJECTS = {"project-dawn", "agentic-job-pipeline", "starfox-cal"}
SITE_URL_MAP = {
    "rspmgmt": "http://rspmgmt.com",
    "rspmgmt-consulting": "https://consulting.rspmgmt.com",
    "rspmgmt-relocation": "https://relocationservices.rspmgmt.com",
    "rspmgmt-media": "https://media.rspmgmt.com",
    "stillgotit": "https://stillgotitcollective.com",
    "usenet-reader": "https://usenet.rspmgmt.com",
    "starfox-cal": "https://calendar.rspmgmt.com",
}
SITE_LABEL_MAP = {
    "usenet-reader": "Launch Client",
    "starfox-cal": "Launch Calendar",
}
OCHRE_LINK_STYLE = (
    "margin-top: 12px; display: inline-block; font-weight: 600; "
    "color: var(--color-accent-ochre);"
)


def project_card(item):
    item_id = str(item.get("id", ""))
    escaped_id = esc(item_id)
    site_url = SITE_URL_MAP.get(item_id)
    site_label = SITE_LABEL_MAP.get(item_id, "View Site")

    links = []
    if item.get("url"):
        links.append(
            f'<a href="{esc(item["url"])}" target="_blank" rel="noopener" '
            'style="margin-top: 12px; display: inline-block; font-weight: 600; '
            'margin-right: 16px;">View project →</a>'
        )
    if item_id in SUMMARY_PROJECTS:
        links.append(
            f'<a href="#" onclick="event.preventDefault(); '
            f"openProjectSummaryModal('{escaped_id}'); return false;\" "
            f'style="{OCHRE_LINK_STYLE} margin-right: 16px;">View Project Summary</a>'
        )
        if item_id == "starfox-cal" and site_url:
            links.append(
                f'<a href="{esc(site_url)}" target="_blank" rel="noopener" '
                f'style="{OCHRE_LINK_STYLE}">{esc(site_label)} →</a>'
            )
    elif site_url and item_id != "personal-website":
        links.append(
            f'<a href="{esc(site_url)}" target="_blank" rel="noopener" '
            f'style="{OCHRE_LINK_STYLE}">{esc(site_label)} →</a>'
        )
    links_html = "".join(links)
    return f"""
    <article class="card">
      <div class="card-body">
        <h3 class="card-title">{esc(item.get('title'))}</h3>
        <p class="card-meta">{esc(item.get('date'))}</p>
        <p class="card-description">{esc(item.get('description'))}</p>
        {links_html}
      </div>
    </article>
  """


CARD_RENDERERS = {
    "poetry": poetry_card,
    "artwork": artwork_card,
    "essays": essay_card,
    "publications": publication_card,
    "projects": project_card,
}


# --------------------------------------------------------------------------
# Site assembly
# --------------------------------------------------------------------------

def copy_site_tree():
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    def ignore(dirpath, names):
        ignored = []
        for name in names:
            path = Path(dirpath) / name
            if path.is_dir() and name in EXCLUDE_DIRS:
                ignored.append(name)
            elif path.is_file() and (
                name in EXCLUDE_FILES or path.suffix.lower() in EXCLUDE_SUFFIXES
            ):
                ignored.append(name)
        return ignored

    for entry in sorted(ROOT.iterdir()):
        if entry.name in EXCLUDE_DIRS:
            continue
        if entry.is_file() and (
            entry.name in EXCLUDE_FILES
            or entry.suffix.lower() in EXCLUDE_SUFFIXES
        ):
            continue
        dest = DIST / entry.name
        if entry.is_dir():
            shutil.copytree(entry, dest, ignore=ignore)
        else:
            shutil.copy2(entry, dest)


def render_index(content):
    template = TEMPLATE.read_text(encoding="utf-8")
    page = template
    for ctype in CONTENT_TYPES:
        items = content[ctype]
        if items:
            cards = "".join(CARD_RENDERERS[ctype](it) for it in items)
        else:
            cards = (
                '\n        <p style="color: var(--muted); font-style: italic;">'
                f"{EMPTY_MESSAGES[ctype]}</p>\n      "
            )
        page = page.replace(f"<!-- @CONTENT:{ctype} -->", cards)

    dataset = {ctype: content[ctype] for ctype in CONTENT_TYPES}
    json_text = json.dumps(dataset, ensure_ascii=False, indent=2)
    # Keep the JSON safe to embed inside a <script> block.
    json_text = json_text.replace("</", "<\\/")
    data_block = (
        '<script type="application/json" id="content-data">\n'
        f"{json_text}\n"
        "  </script>"
    )
    page = page.replace("<!-- @CONTENT_DATA -->", data_block)

    (DIST / "index.html").write_text(page, encoding="utf-8")


def write_robots():
    text = (
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    (DIST / "robots.txt").write_text(text, encoding="utf-8")


def write_sitemap():
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{SITE_URL}/</loc>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/about.html</loc>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    (DIST / "sitemap.xml").write_text(text, encoding="utf-8")


def main():
    content, slugs = load_content()
    write_manifest(slugs)
    copy_site_tree()
    render_index(content)
    write_robots()
    write_sitemap()

    print("Build complete -> dist/")
    print("Items rendered per type:")
    total = 0
    for ctype in CONTENT_TYPES:
        count = len(content[ctype])
        total += count
        print(f"  {ctype}: {count}")
    print(f"  total: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
