"""Sunday maintenance runner: Weekly Roundup synthesis, 90-day DB prune & gzip backup."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

from scripts.db import (  # noqa: E402
    export_all_tables,
    get_weekly_activity,
    prune_old_raw_markdown,
    save_content_draft,
)
from scripts.export_obsidian import (  # noqa: E402
    VAULT_DIR_NAME,
    VAULT_ROOT,
    ensure_content_queue_base,
    update_daily_digest,
    write_draft_markdown,
)
from scripts.generate_content import RateLimitedDraftClient  # noqa: E402

BACKUPS_DIR = PROJECT_ROOT / "backups"
LATEST_BACKUP_PATH = BACKUPS_DIR / "supabase_backup_latest.json.gz"

WEEKLY_SYSTEM_PROMPT = (
    "You are the Chief Oil & Gas EPC & Plant Design Editor compiling the weekly "
    "CAD SKILL executive intelligence roundup. Synthesize only the verified articles, "
    "plant dissections, companies, and tools provided in the input. Never fabricate "
    "awards, numbers, or links. Organize the Knowledge Brief cleanly by: "
    "(1) Regional EPC & CAPEX Highlights (Middle East, Asia-Pacific, Americas, "
    "Europe/North Sea, Africa — noting quiet regions briefly), "
    "(2) Top CAD, Simulation & AI Updates, and "
    "(3) This Week's Plant Dissections (Engine B). "
    "Return strict JSON with keys: title, slug, summary_one_liner, knowledge_brief_md, "
    "linkedin_carousel_md, short_post_md, video_script_60s_md."
)


def _build_weekly_prompt(activity: dict[str, Any], week_date: str) -> str:
    """Format the 7-day activity payload into a compact synthesis prompt."""
    by_region: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for art in activity.get("articles") or []:
        by_region[str(art.get("project_region") or "GLOBAL")].append(art)

    region_blocks: list[str] = []
    for region in (
        "MIDDLE_EAST",
        "ASIA_PACIFIC",
        "AMERICAS",
        "EUROPE_NORTH_SEA",
        "AFRICA",
        "GLOBAL",
    ):
        items = by_region.get(region, [])
        if not items:
            continue
        lines = [f"### {region} ({len(items)})"]
        for art in items[:10]:
            lines.append(
                f"- [{art.get('pillar_id')}] {art.get('title')} "
                f"(Score: {art.get('relevance_score')}/10, "
                f"Country: {art.get('project_country') or 'N/A'}, "
                f"Contractor Origin: {art.get('contractor_origin') or 'N/A'}, "
                f"URL: {art.get('canonical_url')})"
            )
        region_blocks.append("\n".join(lines))

    engine_b_lines: list[str] = []
    for draft in activity.get("engine_b_drafts") or []:
        draft_json = draft.get("draft_json") or {}
        title = draft_json.get("title") or draft.get("slug")
        engine_b_lines.append(
            f"- {title} (slug: {draft.get('slug')}, vault: {draft.get('vault_path')})"
        )

    companies_str = ", ".join(activity.get("top_companies") or []) or "None"
    tools_str = ", ".join(activity.get("top_tools") or []) or "None"

    return (
        f"Week Ending: {week_date}\n"
        f"Lookback Window: Last {activity.get('days', 7)} days\n"
        f"Top Linked Companies: {companies_str}\n"
        f"Top Linked Tools: {tools_str}\n\n"
        f"## Engine A Articles by Region\n"
        f"{chr(10).join(region_blocks) if region_blocks else 'None'}\n\n"
        f"## Engine B Plant Dissections Published/Drafted\n"
        f"{chr(10).join(engine_b_lines) if engine_b_lines else 'None'}"
    )


def run_weekly_maintenance(
    skip_rollup: bool,
    skip_prune: bool,
    skip_backup: bool,
    dry_run: bool,
) -> int:
    """Run Weekly Roundup generation, 90-day raw_markdown prune, and gzip JSON backup."""
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stats: dict[str, Any] = {
        "roundup_generated": False,
        "raw_markdown_pruned": 0,
        "backup_tables_exported": 0,
        "backup_total_rows": 0,
        "backup_size_kb": 0.0,
    }

    # Stage A — Weekly Regional EPC & CAD SKILL Roundup
    if not skip_rollup:
        activity = get_weekly_activity(days=7)
        articles = activity.get("articles") or []
        engine_b_drafts = activity.get("engine_b_drafts") or []

        if not articles and not engine_b_drafts:
            print("[INFO] No weekly activity to summarize")
        elif dry_run:
            print(
                f"[DRY-RUN][Stage A] Target vault={VAULT_DIR_NAME}/ ({VAULT_ROOT.name}): "
                f"articles={len(articles)}, engine_b_drafts={len(engine_b_drafts)}, "
                f"top_companies={len(activity.get('top_companies') or [])}, "
                f"top_tools={len(activity.get('top_tools') or [])}"
            )
        else:
            llm_client = RateLimitedDraftClient()
            user_prompt = _build_weekly_prompt(activity, today_str)
            pack, provider_tag = llm_client.generate_pack(WEEKLY_SYSTEM_PROMPT, user_prompt)

            record = {
                "engine": "Weekly_Roundup",
                "track": "BUSINESS",
                "sub_category": "MARKET_SHIFT",
                "format_type": "full_pack",
                "big_news": True,
                "series": "",
                "date": today_str,
                "slug": "weekly-roundup",
                "title": pack.title,
                "pillar": "4_OG_BUSINESS_GEO",
                "region": "GLOBAL",
                "country": "",
                "relevance_score": 10,
                "status": "pending_review",
                "companies": activity.get("top_companies") or [],
                "tools": activity.get("top_tools") or [],
                "plant_nodes": [],
                "source_url": "",
                "summary_one_liner": pack.summary_one_liner,
                "knowledge_brief_md": pack.knowledge_brief_md,
                "linkedin_carousel_md": pack.linkedin_carousel_md,
                "short_post_md": pack.short_post_md,
                "video_script_60s_md": pack.video_script_60s_md,
            }
            vault_path = write_draft_markdown(record)
            record["vault_path"] = vault_path

            draft_json = json.loads(pack.model_dump_json())
            draft_json["provider"] = provider_tag

            save_content_draft(
                {
                    "engine": "Weekly_Roundup",
                    "article_id": None,
                    "plant_taxonomy_id": None,
                    "slug": f"{today_str}-weekly-roundup",
                    "pillar_id": "4_OG_BUSINESS_GEO",
                    "region": "GLOBAL",
                    "vault_path": vault_path,
                    "draft_json": draft_json,
                    "status": "pending_review",
                }
            )
            ensure_content_queue_base()
            update_daily_digest(today_str, [record])
            stats["roundup_generated"] = True
            print(f"[OK] Weekly Roundup written to {vault_path} ({provider_tag})")

    # Stage B — 90-Day Storage Guard
    if not skip_prune:
        if dry_run:
            print("[DRY-RUN][Stage B] Skipping prune_old_raw_markdown(days=90).")
        else:
            pruned = prune_old_raw_markdown(days=90)
            stats["raw_markdown_pruned"] = pruned
            print(f"[OK] Pruned raw_markdown on {pruned} article(s) older than 90 days.")

    # Stage C — Compressed Git Backup
    if not skip_backup:
        exported = export_all_tables(page_size=1000)
        total_rows = sum(len(rows) for rows in exported.values())
        payload = {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "tables": exported,
        }
        raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        compressed = gzip.compress(raw_json, compresslevel=9, mtime=0)

        stats["backup_tables_exported"] = len(exported)
        stats["backup_total_rows"] = total_rows
        stats["backup_size_kb"] = round(len(compressed) / 1024.0, 2)

        if dry_run:
            print(
                f"[DRY-RUN][Stage C] Exported {len(exported)} tables "
                f"({total_rows} rows, {stats['backup_size_kb']} KB gzipped); "
                f"skipping write to {LATEST_BACKUP_PATH.relative_to(PROJECT_ROOT).as_posix()}."
            )
        else:
            BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
            LATEST_BACKUP_PATH.write_bytes(compressed)
            print(
                f"[OK] Backup written to {LATEST_BACKUP_PATH.relative_to(PROJECT_ROOT).as_posix()} "
                f"({total_rows} rows, {stats['backup_size_kb']} KB)"
            )

    print("\nWeekly Rollup & Backup Summary:")
    print("-" * 42)
    for key, val in stats.items():
        print(f"{key:<26} {str(val):>14}")
    print("-" * 42)
    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for Sunday rollup, pruning, and backup."""
    parser = argparse.ArgumentParser(
        description="CAD SKILL Sunday Weekly Roundup, 90-day DB Pruner & Backup"
    )
    parser.add_argument("--skip-rollup", action="store_true", help="Skip Stage A Weekly Roundup.")
    parser.add_argument("--skip-prune", action="store_true", help="Skip Stage B 90-day pruning.")
    parser.add_argument("--skip-backup", action="store_true", help="Skip Stage C gzip JSON backup.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Verify weekly query and backup export without mutating Supabase or writing files.",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entrypoint for weekly maintenance."""
    args = parse_args()
    return run_weekly_maintenance(
        skip_rollup=args.skip_rollup,
        skip_prune=args.skip_prune,
        skip_backup=args.skip_backup,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
