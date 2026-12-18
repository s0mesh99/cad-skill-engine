"""Obsidian Markdown, Entity Stub, Daily Digest, and 3-Track Bases exporter for CAD SKILL."""

from __future__ import annotations

import argparse
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

VAULT_DIR_NAME = os.getenv("OBSIDIAN_VAULT_DIR", "cad-skill-engine").strip() or "cad-skill-engine"
VAULT_ROOT = PROJECT_ROOT / VAULT_DIR_NAME
DIGESTS_DIR = VAULT_ROOT / "00_Daily_Digests"
TECH_AI_DIR = VAULT_ROOT / "01_Tech_and_AI"
ENGINE_B_DIR = VAULT_ROOT / "02_Plant_Dissections"
ENTITIES_DIR = VAULT_ROOT / "03_Entities"
BUSINESS_DIR = VAULT_ROOT / "04_Business_Markets"
CONTENT_QUEUE_BASE_PATH = VAULT_ROOT / "Content_Queue.base"

VALID_REGIONS = {
    "MIDDLE_EAST",
    "ASIA_PACIFIC",
    "AMERICAS",
    "EUROPE_NORTH_SEA",
    "AFRICA",
    "GLOBAL",
}
VALID_TRACKS = {"TECH_AI", "PLANT_DISSECTION", "BUSINESS"}
INVALID_FILENAME_CHARS_RE = re.compile(r'[/\\:*?"<>|]+')

CONTENT_QUEUE_BASE_CONFIG: dict[str, Any] = {
    "filters": {
        "or": [
            'file.inFolder("01_Tech_and_AI")',
            'file.inFolder("02_Plant_Dissections")',
            'file.inFolder("04_Business_Markets")',
        ]
    },
    "properties": {
        "file.name": {"displayName": "Draft"},
        "note.status": {"displayName": "Status"},
        "note.track": {"displayName": "Track"},
        "note.sub_category": {"displayName": "Category"},
        "note.format_type": {"displayName": "Format"},
        "note.big_news": {"displayName": "Big News"},
        "note.series": {"displayName": "Series"},
        "note.engine": {"displayName": "Engine"},
        "note.pillar": {"displayName": "Pillar"},
        "note.region": {"displayName": "Region"},
        "note.relevance_score": {"displayName": "Score"},
        "note.date": {"displayName": "Date"},
    },
    "views": [
        {
            "type": "kanban",
            "name": "Tech & AI Kanban",
            "filters": {"and": ['note.track == "TECH_AI"']},
            "groupBy": {"property": "note.status", "direction": "ASC"},
            "groupOrder": ["pending_review", "editing", "approved", "published"],
            "order": [
                "file.name",
                "note.sub_category",
                "note.pillar",
                "note.region",
                "note.relevance_score",
                "note.date",
            ],
        },
        {
            "type": "kanban",
            "name": "Plant Dissections Kanban",
            "filters": {"and": ['note.track == "PLANT_DISSECTION"']},
            "groupBy": {"property": "note.status", "direction": "ASC"},
            "groupOrder": ["pending_review", "editing", "approved", "published"],
            "order": [
                "file.name",
                "note.series",
                "note.sub_category",
                "note.date",
            ],
        },
        {
            "type": "table",
            "name": "Business & Money Flow",
            "filters": {"and": ['note.track == "BUSINESS"']},
            "sort": [{"property": "note.date", "direction": "DESC"}],
            "order": [
                "file.name",
                "note.status",
                "note.format_type",
                "note.big_news",
                "note.sub_category",
                "note.region",
                "note.relevance_score",
                "note.date",
            ],
        },
        {
            "type": "table",
            "name": "All Content Master",
            "sort": [{"property": "note.date", "direction": "DESC"}],
            "order": [
                "file.name",
                "note.track",
                "note.status",
                "note.format_type",
                "note.big_news",
                "note.pillar",
                "note.region",
                "note.relevance_score",
                "note.date",
            ],
        },
    ],
}


def ensure_vault_dirs() -> None:
    """Create the configured Obsidian vault root and required 3-track subfolders if missing."""
    for folder in (
        VAULT_ROOT,
        DIGESTS_DIR,
        TECH_AI_DIR,
        ENGINE_B_DIR,
        ENTITIES_DIR,
        BUSINESS_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def sanitize_filename(name: str) -> str:
    """Sanitize entity or note names for Windows/cross-platform filename safety."""
    cleaned = INVALID_FILENAME_CHARS_RE.sub("-", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "Entity"


def sanitize_slug(raw_slug: str, max_len: int = 70) -> str:
    """Normalize a draft slug into lowercase ASCII hyphen-separated characters."""
    cleaned = INVALID_FILENAME_CHARS_RE.sub("-", (raw_slug or "").lower())
    cleaned = re.sub(r"[^a-z0-9-]+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-")
    return cleaned or "draft"


def _resolve_track(record: dict[str, Any]) -> str:
    """Resolve canonical track (`TECH_AI`, `PLANT_DISSECTION`, or `BUSINESS`)."""
    explicit = str(record.get("track") or "").strip().upper()
    if explicit in VALID_TRACKS:
        return explicit

    engine = str(record.get("engine") or "Engine_A")
    pillar = str(record.get("pillar") or "")
    if engine == "Engine_B" or pillar == "5_PLANT_DISSECTION":
        return "PLANT_DISSECTION"
    if pillar == "1_OG_TOOLS":
        return "TECH_AI"
    return "BUSINESS"


def _format_wikilinks(items: list[str]) -> list[str]:
    """Sanitize entity names and wrap each uniquely in Obsidian [[wikilinks]]."""
    seen: set[str] = set()
    links: list[str] = []
    for item in items:
        safe = sanitize_filename(str(item))
        if safe and safe not in seen:
            seen.add(safe)
            links.append(f"[[{safe}]]")
    return links


def _ensure_entity_stub(entity_name: str, category: str) -> None:
    """Create a minimal Obsidian entity stub file in 03_Entities/ if missing."""
    safe_name = sanitize_filename(entity_name)
    ensure_vault_dirs()
    stub_path = ENTITIES_DIR / f"{safe_name}.md"
    if stub_path.exists():
        return

    frontmatter = yaml.safe_dump(
        {
            "type": "entity_stub",
            "category": category,
            "name": safe_name,
        },
        sort_keys=False,
        allow_unicode=True,
    ).strip()
    body = (
        f"---\n{frontmatter}\n---\n\n"
        f"# {safe_name}\n\n"
        f"Linked CAD SKILL intelligence briefs and plant dissections referencing "
        f"**{safe_name}** appear automatically in Obsidian Backlinks.\n"
    )
    stub_path.write_text(body, encoding="utf-8")


def write_draft_markdown(record: dict[str, Any]) -> str:
    """Write a track-routed Obsidian Markdown note (full_pack or market_brief) and entity stubs."""
    ensure_vault_dirs()
    engine = str(record.get("engine") or "Engine_A")
    track = _resolve_track(record)
    date_str = str(record.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    slug = sanitize_slug(str(record.get("slug") or record.get("title") or "draft"))
    title = str(record.get("title") or slug).strip()
    pillar = str(record.get("pillar") or "1_OG_TOOLS")
    sub_category = str(record.get("sub_category") or "").strip()
    format_type = str(record.get("format_type") or "full_pack").strip()
    big_news = bool(record.get("big_news", False))
    series = str(record.get("series") or "").strip()

    raw_region = str(record.get("region") or "").strip().upper()
    region = raw_region if raw_region in VALID_REGIONS else "GLOBAL"
    country = str(record.get("country") or "").strip()

    companies_raw = [str(c) for c in (record.get("companies") or []) if str(c).strip()]
    tools_raw = [str(t) for t in (record.get("tools") or []) if str(t).strip()]
    plants_raw = [str(p) for p in (record.get("plant_nodes") or []) if str(p).strip()]

    frontmatter_dict: dict[str, Any] = {
        "title": title,
        "date": date_str,
        "engine": engine,
        "track": track,
        "sub_category": sub_category,
        "pillar": pillar,
        "format_type": format_type,
        "big_news": big_news,
        "series": series,
        "region": region,
        "country": country,
        "relevance_score": int(record.get("relevance_score") or 0),
        "status": str(record.get("status") or "pending_review"),
        "companies": _format_wikilinks(companies_raw),
        "tools": _format_wikilinks(tools_raw),
        "plant_nodes": _format_wikilinks(plants_raw),
        "source_url": str(record.get("source_url") or ""),
    }

    frontmatter_yaml = yaml.safe_dump(
        frontmatter_dict,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    ).strip()

    if track == "TECH_AI":
        target_dir = TECH_AI_DIR
        target_path = target_dir / f"{date_str}_{slug}.md"
    elif track == "PLANT_DISSECTION":
        if slug.startswith("s1-ep"):
            target_dir = ENGINE_B_DIR / "season_01_upstream_cpf"
        else:
            segment_lower = sanitize_slug(str(record.get("segment") or "general"))
            target_dir = ENGINE_B_DIR / segment_lower
        target_path = target_dir / f"{slug}.md"
    else:
        target_dir = BUSINESS_DIR
        target_path = target_dir / f"{date_str}_{slug}.md"

    target_dir.mkdir(parents=True, exist_ok=True)

    meta_lines = [
        f"> [!info] Pack Summary ({track} | `{format_type}` | `{pillar}` | `{region}`)",
    ]
    if series:
        meta_lines.append(f"> **Series:** {series}")
    if record.get("summary_one_liner"):
        meta_lines.append(f"> {record['summary_one_liner']}")
    if record.get("source_url"):
        meta_lines.append(f"> **Source:** {record['source_url']}")
    if record.get("governing_codes"):
        codes_str = ", ".join(str(c) for c in record["governing_codes"])
        meta_lines.append(f"> **Governing Codes:** {codes_str}")
    if tools_raw:
        tools_str = ", ".join(sanitize_filename(t) for t in tools_raw)
        meta_lines.append(f"> **EPC Tools:** {tools_str}")

    sections = [
        f"---\n{frontmatter_yaml}\n---",
        f"# {title}",
        "\n".join(meta_lines),
    ]

    if format_type == "market_brief":
        brief_body = str(
            record.get("market_brief_md") or record.get("knowledge_brief_md") or ""
        ).strip()
        sections.append(f"## Market Intelligence Brief\n\n{brief_body}")
    else:
        study_brief = str(record.get("study_brief_md") or "").strip()
        if study_brief:
            sections.append(
                f"## 0. Personal Study Brief (Private Review & Fact-Check)\n\n{study_brief}"
            )
        sections.extend(
            [
                f"## 1. Knowledge Brief\n\n{str(record.get('knowledge_brief_md') or '').strip()}",
                f"## 2. LinkedIn Carousel\n\n{str(record.get('linkedin_carousel_md') or '').strip()}",
                f"## 3. Short Post / X Thread\n\n{str(record.get('short_post_md') or '').strip()}",
                f"## 4. 60-Second Video Script\n\n{str(record.get('video_script_60s_md') or '').strip()}",
            ]
        )

    target_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")

    for company in companies_raw:
        _ensure_entity_stub(company, "company")
    for tool in tools_raw:
        _ensure_entity_stub(tool, "tool")

    return target_path.relative_to(PROJECT_ROOT).as_posix()


def _format_digest_bullet(item: dict[str, Any]) -> str:
    """Format a single item bullet for the daily digest by track."""
    stem = Path(str(item["vault_path"])).stem
    track = _resolve_track(item)
    summary = item.get("summary_one_liner", "")
    if track == "BUSINESS":
        badge = "[BIG NEWS]" if (item.get("big_news") or item.get("format_type") == "full_pack") else "[BRIEF]"
        return f"- {badge} [[{stem}|{item['title']}]] — `{item.get('region', 'GLOBAL')}`: {summary}"
    if track == "PLANT_DISSECTION":
        label = item.get("series") or item.get("segment") or "PLANT_DISSECTION"
        return f"- [[{stem}|{item['title']}]] — `{label}`: {summary}"
    return f"- [[{stem}|{item['title']}]] — `{item.get('sub_category') or item.get('pillar')}` (`{item.get('region', 'GLOBAL')}`): {summary}"


def update_daily_digest(date_str: str, generated_items: list[dict[str, Any]]) -> str:
    """Create or update 00_Daily_Digests/YYYY-MM-DD.md grouped across all 3 tracks."""
    ensure_vault_dirs()
    digest_path = DIGESTS_DIR / f"{date_str}.md"

    existing_content = digest_path.read_text(encoding="utf-8") if digest_path.exists() else ""

    new_tech: list[dict[str, Any]] = []
    new_business: list[dict[str, Any]] = []
    new_plant: list[dict[str, Any]] = []
    for item in generated_items:
        note_stem = Path(str(item.get("vault_path") or "")).stem
        if note_stem and f"[[{note_stem}" in existing_content:
            continue
        track = _resolve_track(item)
        if track == "TECH_AI":
            new_tech.append(item)
        elif track == "PLANT_DISSECTION":
            new_plant.append(item)
        else:
            new_business.append(item)

    if not existing_content:
        frontmatter = yaml.safe_dump(
            {"type": "daily_digest", "date": date_str},
            sort_keys=False,
            allow_unicode=True,
        ).strip()
        lines = [
            f"---\n{frontmatter}\n---",
            "",
            f"# CAD SKILL Daily Digest — {date_str}",
            "",
            "| Track | Format | Region | Score | Draft |",
            "| :--- | :--- | :--- | :---: | :--- |",
        ]
        for item in generated_items:
            stem = Path(str(item["vault_path"])).stem
            track = _resolve_track(item)
            fmt = item.get("format_type", "full_pack")
            lines.append(
                f"| `{track}` | `{fmt}` | `{item.get('region', 'GLOBAL')}` | "
                f"{item.get('relevance_score', 0)} | [[{stem}\\|{item['title']}]] |"
            )

        lines.extend(["", "## 1. Tech, AI & Engineering Tools"])
        lines.extend(
            [_format_digest_bullet(i) for i in new_tech]
            if new_tech
            else ["- _No new Tech & AI drafts in this run._"]
        )

        lines.extend(["", "## 2. Business & Money Flow (Big News & Market Briefs)"])
        lines.extend(
            [_format_digest_bullet(i) for i in new_business]
            if new_business
            else ["- _No new Business briefs or Big News packs in this run._"]
        )

        lines.extend(["", "## 3. Plant Dissections — Season Series (Engine B)"])
        lines.extend(
            [_format_digest_bullet(i) for i in new_plant]
            if new_plant
            else ["- _No new Plant Dissections in this run._"]
        )

        lines.extend(
            [
                "",
                "## Daily 15-Minute Review Checklist",
                "- [ ] Open `Content_Queue.base` (`Tech & AI Kanban` and `Plant Dissections Kanban`).",
                "- [ ] Read `## 0. Personal Study Brief` and fact-check API/ASME/IEC codes on Engine B episodes.",
                "- [ ] Scan `Business & Money Flow` for `[BIG NEWS]` packs and hiring/CAPEX signals.",
                "- [ ] Move verified notes to `approved` or `published`.",
                "",
            ]
        )
        digest_path.write_text("\n".join(lines), encoding="utf-8")
    elif new_tech or new_business or new_plant:
        append_lines = ["", f"### Incremental Update ({datetime.now(timezone.utc).strftime('%H:%M UTC')})"]
        for item in new_tech + new_business + new_plant:
            append_lines.append(_format_digest_bullet(item))
        digest_path.write_text(
            existing_content.rstrip() + "\n" + "\n".join(append_lines) + "\n",
            encoding="utf-8",
        )

    return digest_path.relative_to(PROJECT_ROOT).as_posix()


def ensure_content_queue_base(overwrite: bool = False) -> str:
    """Create Content_Queue.base inside the configured vault using valid Obsidian Bases YAML."""
    ensure_vault_dirs()
    if overwrite or not CONTENT_QUEUE_BASE_PATH.exists():
        rendered = yaml.safe_dump(
            CONTENT_QUEUE_BASE_CONFIG,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )
        CONTENT_QUEUE_BASE_PATH.write_text(rendered, encoding="utf-8")

    return CONTENT_QUEUE_BASE_PATH.relative_to(PROJECT_ROOT).as_posix()


def main() -> int:
    """CLI entrypoint for initializing Obsidian vault helpers."""
    parser = argparse.ArgumentParser(description="CAD SKILL Obsidian Exporter")
    parser.add_argument(
        "--init-base",
        action="store_true",
        help=f"Create or refresh {VAULT_DIR_NAME}/Content_Queue.base for Obsidian Bases Kanban/Table views.",
    )
    args = parser.parse_args()

    if args.init_base:
        rel_path = ensure_content_queue_base(overwrite=True)
        print(f"[OK] Initialized {rel_path}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
