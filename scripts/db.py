"""Supabase database client and typed query/upsert helpers for CAD SKILL."""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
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
        .select("id, title, url_hash, canonical_url, published_at, created_at, triage_status")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def get_unfiltered_articles(limit: int = 50) -> list[dict[str, Any]]:
    """Fetch raw_articles pending triage ordered oldest-first."""
    client = get_client()
    response = (
        client.table("raw_articles")
        .select("*")
        .eq("triage_status", "new")
        .order("created_at", desc=False)
        .limit(limit)
        .execute()
    )
    return response.data or []


def update_article_triage(article_id: str, updates: dict[str, Any]) -> None:
    """Update triage classification, geo fields, relevance score, and JSON payload."""
    client = get_client()
    client.table("raw_articles").update(updates).eq("id", article_id).execute()


def get_reference_lookups() -> dict[str, list[dict[str, Any]]]:
    """Load companies, tools, and plant_taxonomy registries for entity cross-linking."""
    client = get_client()
    companies = (
        client.table("companies")
        .select("id, name, category")
        .order("name", desc=False)
        .execute()
        .data
        or []
    )
    tools = (
        client.table("tools")
        .select("id, name, legacy_names")
        .order("name", desc=False)
        .execute()
        .data
        or []
    )
    plant_taxonomy = (
        client.table("plant_taxonomy")
        .select("id, slug, node_name, level, segment")
        .order("sequence_order", desc=False)
        .execute()
        .data
        or []
    )
    return {
        "companies": companies,
        "tools": tools,
        "plant_taxonomy": plant_taxonomy,
    }


def insert_entity_links(links: list[dict[str, Any]]) -> int:
    """Bulk-insert non-duplicate entity_links rows and return count inserted."""
    if not links:
        return 0

    client = get_client()
    article_ids = sorted({str(link["article_id"]) for link in links if link.get("article_id")})
    existing_keys: set[tuple[Any, Any, Any, Any, Any]] = set()

    if article_ids:
        existing_rows = (
            client.table("entity_links")
            .select("article_id, company_id, tool_id, plant_taxonomy_id, region")
            .in_("article_id", article_ids)
            .execute()
            .data
            or []
        )
        for row in existing_rows:
            existing_keys.add(
                (
                    row.get("article_id"),
                    row.get("company_id"),
                    row.get("tool_id"),
                    row.get("plant_taxonomy_id"),
                    row.get("region"),
                )
            )

    deduped: list[dict[str, Any]] = []
    for link in links:
        key = (
            link.get("article_id"),
            link.get("company_id"),
            link.get("tool_id"),
            link.get("plant_taxonomy_id"),
            link.get("region"),
        )
        if key in existing_keys:
            continue
        existing_keys.add(key)
        deduped.append(link)

    if not deduped:
        return 0

    response = client.table("entity_links").insert(deduped).execute()
    return len(response.data or deduped)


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


def get_approved_articles(limit: int = 5) -> list[dict[str, Any]]:
    """Fetch Engine A articles approved for drafting ordered by relevance and recency."""
    client = get_client()
    response = (
        client.table("raw_articles")
        .select("*")
        .eq("triage_status", "approved_for_draft")
        .order("relevance_score", desc=True)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def mark_article_drafted(article_id: str) -> None:
    """Mark an Engine A article as drafted after generating its Content Pack."""
    client = get_client()
    client.table("raw_articles").update({"triage_status": "drafted"}).eq("id", article_id).execute()


def mark_plant_node_drafted(node_id: str) -> None:
    """Mark a plant_taxonomy node as drafted after Engine B generation."""
    client = get_client()
    client.table("plant_taxonomy").update({"status": "drafted"}).eq("id", node_id).execute()


def get_plant_node_ancestry(node_id: str) -> list[dict[str, Any]]:
    """Walk parent_id upward in plant_taxonomy and return [Level 1, ..., current node]."""
    client = get_client()
    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    current_id: str | None = node_id

    while current_id and current_id not in visited:
        visited.add(current_id)
        rows = (
            client.table("plant_taxonomy")
            .select("*")
            .eq("id", current_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            break
        node = rows[0]
        chain.append(node)
        parent = node.get("parent_id")
        current_id = str(parent) if parent else None

    chain.reverse()
    return chain


def get_article_entities(article_id: str) -> dict[str, list[str]]:
    """Resolve entity_links for an article into company, tool, and plant node names."""
    client = get_client()
    links = (
        client.table("entity_links")
        .select("company_id, tool_id, plant_taxonomy_id")
        .eq("article_id", article_id)
        .execute()
        .data
        or []
    )
    company_ids = sorted({str(r["company_id"]) for r in links if r.get("company_id")})
    tool_ids = sorted({str(r["tool_id"]) for r in links if r.get("tool_id")})
    plant_ids = sorted({str(r["plant_taxonomy_id"]) for r in links if r.get("plant_taxonomy_id")})

    companies: list[str] = []
    if company_ids:
        rows = client.table("companies").select("name").in_("id", company_ids).execute().data or []
        companies = sorted({str(r["name"]) for r in rows if r.get("name")})

    tools: list[str] = []
    if tool_ids:
        rows = client.table("tools").select("name").in_("id", tool_ids).execute().data or []
        tools = sorted({str(r["name"]) for r in rows if r.get("name")})

    plant_nodes: list[str] = []
    if plant_ids:
        rows = (
            client.table("plant_taxonomy")
            .select("node_name")
            .in_("id", plant_ids)
            .execute()
            .data
            or []
        )
        plant_nodes = sorted({str(r["node_name"]) for r in rows if r.get("node_name")})

    return {
        "companies": companies,
        "tools": tools,
        "plant_nodes": plant_nodes,
    }


def get_linked_articles_for_plant_node(
    plant_taxonomy_id: str, limit: int = 3
) -> list[dict[str, Any]]:
    """Shared Knowledge Bridge: fetch recent Engine A articles linked to a plant node."""
    client = get_client()
    links = (
        client.table("entity_links")
        .select("article_id")
        .eq("plant_taxonomy_id", plant_taxonomy_id)
        .execute()
        .data
        or []
    )
    article_ids = sorted({str(r["article_id"]) for r in links if r.get("article_id")})
    if not article_ids:
        return []

    articles = (
        client.table("raw_articles")
        .select("id, title, project_region, project_country, canonical_url, published_at")
        .in_("id", article_ids)
        .order("published_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )
    return articles


def save_content_draft(draft_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Upsert a generated content draft pack keyed on unique slug."""
    client = get_client()
    response = (
        client.table("content_drafts")
        .upsert(draft_dict, on_conflict="slug")
        .execute()
    )
    return response.data or []


def get_weekly_activity(days: int = 7) -> dict[str, Any]:
    """Fetch weekly approved/drafted articles, Engine B drafts, and top linked entities."""
    client = get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    articles = (
        client.table("raw_articles")
        .select(
            "id, title, pillar_id, project_region, project_country, "
            "contractor_origin, relevance_score, canonical_url, published_at, created_at"
        )
        .in_("triage_status", ["approved_for_draft", "drafted"])
        .gte("created_at", cutoff)
        .order("relevance_score", desc=True)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    engine_b_drafts = (
        client.table("content_drafts")
        .select("id, slug, pillar_id, region, vault_path, draft_json, created_at")
        .eq("engine", "Engine_B")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    links = (
        client.table("entity_links")
        .select("company_id, tool_id")
        .gte("created_at", cutoff)
        .execute()
        .data
        or []
    )
    company_counts = Counter(str(r["company_id"]) for r in links if r.get("company_id"))
    tool_counts = Counter(str(r["tool_id"]) for r in links if r.get("tool_id"))

    top_companies: list[str] = []
    if company_counts:
        top_cids = [cid for cid, _ in company_counts.most_common(10)]
        rows = client.table("companies").select("id, name").in_("id", top_cids).execute().data or []
        id_to_name = {str(r["id"]): str(r["name"]) for r in rows if r.get("name")}
        top_companies = [id_to_name[cid] for cid in top_cids if cid in id_to_name]

    top_tools: list[str] = []
    if tool_counts:
        top_tids = [tid for tid, _ in tool_counts.most_common(10)]
        rows = client.table("tools").select("id, name").in_("id", top_tids).execute().data or []
        id_to_name = {str(r["id"]): str(r["name"]) for r in rows if r.get("name")}
        top_tools = [id_to_name[tid] for tid in top_tids if tid in id_to_name]

    return {
        "days": days,
        "articles": articles,
        "engine_b_drafts": engine_b_drafts,
        "top_companies": top_companies,
        "top_tools": top_tools,
    }


def prune_old_raw_markdown(days: int = 90) -> int:
    """Clear raw_markdown older than `days` while preserving metadata, url_hash, and entity links."""
    client = get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    response = (
        client.table("raw_articles")
        .update({"raw_markdown": None})
        .lt("created_at", cutoff)
        .not_.is_("raw_markdown", "null")
        .execute()
    )
    return len(response.data or [])


def export_all_tables(page_size: int = 1000) -> dict[str, list[dict[str, Any]]]:
    """Paginate across all 7 tables in ALL_TABLES for complete JSON backups."""
    client = get_client()
    exported: dict[str, list[dict[str, Any]]] = {}

    for table in ALL_TABLES:
        rows_all: list[dict[str, Any]] = []
        start = 0
        while True:
            end = start + page_size - 1
            batch = (
                client.table(table)
                .select("*")
                .order("created_at", desc=False)
                .range(start, end)
                .execute()
                .data
                or []
            )
            rows_all.extend(batch)
            if len(batch) < page_size:
                break
            start += page_size
        exported[table] = rows_all

    return exported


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
