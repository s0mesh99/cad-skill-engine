"""Supabase database client and typed query/upsert helpers for CAD SKILL."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from supabase import Client, create_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

ALL_TABLES: tuple[str, ...] = (
    "sources",
    "raw_articles",
    "companies",
    "tools",
    "plant_taxonomy",
    "entity_links",
    "content_drafts",
)

_client: Client | None = None


def get_client() -> Client:
    """Return a cached Supabase client initialized from environment variables."""
    global _client
    if _client is not None:
        return _client

    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError(
            "Missing SUPABASE_URL or SUPABASE_KEY. Set them in .env or environment variables."
        )

    _client = create_client(url, key)
    return _client


def health_check() -> dict[str, Any]:
    """Verify Supabase connectivity by counting rows in the sources table."""
    client = get_client()
    response = client.table("sources").select("id", count="exact", head=True).execute()
    return {
        "ok": True,
        "sources_count": response.count or 0,
    }


def get_table_counts() -> dict[str, int]:
    """Return exact row counts for all 7 CAD SKILL Supabase tables."""
    client = get_client()
    counts: dict[str, int] = {}
    for table in ALL_TABLES:
        response = client.table(table).select("id", count="exact", head=True).execute()
        counts[table] = response.count or 0
    return counts


def get_active_sources() -> list[dict[str, Any]]:
    """Fetch all active Engine A collection sources."""
    client = get_client()
    response = (
        client.table("sources")
        .select("*")
        .eq("active", True)
        .order("pillar_id", desc=False)
        .execute()
    )
    return response.data or []


def mark_source_fetched(source_id: str) -> None:
    """Update sources.last_fetched_at to the current UTC ISO timestamp."""
    client = get_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    client.table("sources").update({"last_fetched_at": now_iso}).eq("id", source_id).execute()


def upsert_raw_article(article_dict: dict[str, Any]) -> bool:
    """Insert a raw article deduplicated by url_hash; return True if newly inserted."""
    client = get_client()
    response = (
        client.table("raw_articles")
        .upsert(article_dict, on_conflict="url_hash", ignore_duplicates=True)
        .execute()
    )
    return bool(response.data)


def get_recent_titles(days: int = 7) -> list[dict[str, Any]]:
    """Fetch recent article titles and hashes within the lookback window for fuzzy dedup."""
    client = get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    response = (
        client.table("raw_articles")
        .select("id, title, url_hash, canonical_url, published_at, created_at")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def get_next_queued_plant_nodes(limit: int = 2) -> list[dict[str, Any]]:
    """Dequeue the next Engine B plant taxonomy nodes ordered by sequence_order."""
    client = get_client()
    response = (
        client.table("plant_taxonomy")
        .select("*")
        .eq("status", "queued")
        .order("sequence_order", desc=False)
        .limit(limit)
        .execute()
    )
    return response.data or []


def save_content_draft(draft_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Upsert a generated content draft pack keyed on unique slug."""
    client = get_client()
    response = (
        client.table("content_drafts")
        .upsert(draft_dict, on_conflict="slug")
        .execute()
    )
    return response.data or []


def _print_check_report() -> int:
    """Run health check and print table row counts for all 7 tables."""
    try:
        status = health_check()
        counts = get_table_counts()
    except Exception as exc:
        print(f"[ERROR] Supabase connection check failed: {exc}", file=sys.stderr)
        return 1

    print(f"[OK] Connected to Supabase (sources_count={status['sources_count']})")
    print("\nTable Row Counts:")
    print("-" * 34)
    for table, count in counts.items():
        print(f"{table:<22} {count:>10}")
    print("-" * 34)
    return 0


def main() -> int:
    """CLI entrypoint for database connectivity and schema verification."""
    parser = argparse.ArgumentParser(description="CAD SKILL Supabase database helper")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify Supabase connection and print row counts for all 7 tables.",
    )
    args = parser.parse_args()

    if args.check:
        return _print_check_report()

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
