"""Single-call 4-format Content Factory for Engines A & B with Obsidian export."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import groq
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

from scripts.db import (  # noqa: E402
    get_approved_articles,
    get_article_entities,
    get_linked_articles_for_plant_node,
    get_next_queued_plant_nodes,
    get_plant_node_ancestry,
    mark_article_drafted,
    mark_plant_node_drafted,
    save_content_draft,
)
from scripts.export_obsidian import (  # noqa: E402
    VALID_REGIONS,
    VAULT_DIR_NAME,
    ensure_content_queue_base,
    sanitize_slug,
    update_daily_digest,
    write_draft_markdown,
)

PROMPTS_DIR = PROJECT_ROOT / "prompts"
GEMINI_DRAFT_MIN_SLEEP_SEC = 14.0
GROQ_DRAFT_MIN_SLEEP_SEC = 7.0
MAX_ENGINE_A_INPUT_CHARS = 7_500


class ContentPack(BaseModel):
    """Synchronized 4-format output generated in a single structured LLM call."""

    title: str
    slug: str
    summary_one_liner: str
    knowledge_brief_md: str
    linkedin_carousel_md: str
    short_post_md: str
    video_script_60s_md: str


def load_prompt_template(pillar_id: str) -> str:
    """Load the modular Markdown system prompt for a given pillar_id."""
    prompt_path = PROMPTS_DIR / f"{pillar_id}.md"
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt template missing: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")


class RateLimitedDraftClient:
    """Free-tier drafting client using Gemini Flash primary and Groq automatic fallback."""

    def __init__(self) -> None:
        self.gemini_model = os.getenv("GEMINI_DRAFT_MODEL", "gemini-3.8-flash").strip()
        self.groq_model = os.getenv("GROQ_DRAFT_MODEL", "openai/gpt-oss-120b").strip()
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()

        self._gemini_client: genai.Client | None = (
            genai.Client(
                api_key=self.gemini_key,
                http_options=types.HttpOptions(timeout=90_000),
            )
            if self.gemini_key
            else None
        )
        self._groq_client: groq.Groq | None = (
            groq.Groq(api_key=self.groq_key, timeout=60.0, max_retries=0)
            if self.groq_key
            else None
        )
        self.use_groq_fallback = self._gemini_client is None
        self._last_gemini_ts = 0.0
        self._last_groq_ts = 0.0
        self.gemini_calls = 0
        self.groq_fallback_calls = 0

    def _sleep_until(self, last_ts: float, min_interval: float) -> float:
        elapsed = time.monotonic() - last_ts
        if last_ts > 0 and elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        return time.monotonic()

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> ContentPack:
        if self._gemini_client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        backoff_delays = (5.0, 10.0)
        prompt_chars = len(system_prompt) + len(user_prompt)
        last_exc: Exception | None = None

        for attempt in range(len(backoff_delays) + 1):
            self._last_gemini_ts = self._sleep_until(
                self._last_gemini_ts, GEMINI_DRAFT_MIN_SLEEP_SEC
            )
            print(
                f"  [LLM] Calling Gemini ({self.gemini_model}) | prompt_chars={prompt_chars} "
                f"(attempt {attempt + 1}/{len(backoff_delays) + 1})...",
                flush=True,
            )
            t0 = time.monotonic()
            try:
                self.gemini_calls += 1
                response = self._gemini_client.models.generate_content(
                    model=self.gemini_model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=ContentPack,
                        thinking_config=types.ThinkingConfig(thinking_level="low"),
                    ),
                )
                elapsed = time.monotonic() - t0
                print(
                    f"  [LLM] Response received from gemini:{self.gemini_model} in {elapsed:.2f}s",
                    flush=True,
                )
                return ContentPack.model_validate_json((response.text or "").strip())
            except genai_errors.APIError as exc:
                last_exc = exc
                status = getattr(exc, "code", None)
                msg = str(exc).lower()
                is_retryable = (
                    status in {408, 429, 500, 502, 503, 504}
                    or "resource_exhausted" in msg
                    or "quota" in msg
                    or "timeout" in msg
                )
                if is_retryable and attempt < len(backoff_delays):
                    wait_s = backoff_delays[attempt]
                    print(
                        f"  [RETRY] Gemini APIError ({exc}); waiting {wait_s:.0f}s before retry...",
                        file=sys.stderr,
                        flush=True,
                    )
                    time.sleep(wait_s)
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                is_transient = (
                    isinstance(exc, (TimeoutError, ConnectionError, OSError))
                    or "timeout" in msg
                    or "timed out" in msg
                    or "connection" in msg
                    or "429" in msg
                    or "503" in msg
                )
                if is_transient and attempt < len(backoff_delays):
                    wait_s = backoff_delays[attempt]
                    print(
                        f"  [RETRY] Gemini error ({exc}); waiting {wait_s:.0f}s before retry...",
                        file=sys.stderr,
                        flush=True,
                    )
                    time.sleep(wait_s)
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    def _call_groq(self, system_prompt: str, user_prompt: str) -> ContentPack:
        if self._groq_client is None:
            raise RuntimeError("GROQ_API_KEY is not configured for fallback.")

        self._last_groq_ts = self._sleep_until(self._last_groq_ts, GROQ_DRAFT_MIN_SLEEP_SEC)
        prompt_chars = len(system_prompt) + len(user_prompt)
        print(
            f"  [LLM] Calling Groq ({self.groq_model}) | prompt_chars={prompt_chars}...",
            flush=True,
        )
        t0 = time.monotonic()
        self.groq_fallback_calls += 1
        response = self._groq_client.chat.completions.create(
            model=self.groq_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
        elapsed = time.monotonic() - t0
        print(
            f"  [LLM] Response received from groq:{self.groq_model} in {elapsed:.2f}s",
            flush=True,
        )
        content = (response.choices[0].message.content or "{}").strip()
        return ContentPack.model_validate_json(content)

    def generate_pack(self, system_prompt: str, user_prompt: str) -> tuple[ContentPack, str]:
        """Generate a 4-format ContentPack via Gemini Flash with Groq fallback."""
        if not self.use_groq_fallback:
            try:
                return self._call_gemini(system_prompt, user_prompt), f"gemini:{self.gemini_model}"
            except Exception as exc:
                print(
                    f"  [FALLBACK] Gemini failed ({exc}); switching remainder of batch to Groq ({self.groq_model}).",
                    file=sys.stderr,
                    flush=True,
                )
                self.use_groq_fallback = True

        return self._call_groq(system_prompt, user_prompt), f"groq:{self.groq_model}"


def build_engine_a_prompt(article: dict[str, Any], entities: dict[str, list[str]]) -> str:
    """Assemble structured input context for an Engine A article draft."""
    triage_json = article.get("triage_json") or {}
    body_excerpt = str(article.get("raw_markdown") or "")[:MAX_ENGINE_A_INPUT_CHARS]
    return (
        f"Engine: Engine_A\n"
        f"Pillar: {article.get('pillar_id', '1_OG_TOOLS')}\n"
        f"Title: {article.get('title', '')}\n"
        f"Source URL: {article.get('canonical_url', '')}\n"
        f"Project Region: {article.get('project_region', 'GLOBAL')}\n"
        f"Project Country: {article.get('project_country', '')}\n"
        f"Contractor Origin: {article.get('contractor_origin', '')}\n"
        f"Relevance Score: {article.get('relevance_score', 7)}/10\n"
        f"Triage Reason: {triage_json.get('reason', '')}\n"
        f"Matched Companies: {', '.join(entities.get('companies', [])) or 'None'}\n"
        f"Matched Tools: {', '.join(entities.get('tools', [])) or 'None'}\n"
        f"Matched Plant Nodes: {', '.join(entities.get('plant_nodes', [])) or 'None'}\n\n"
        f"Source Article Markdown:\n{body_excerpt}"
    )


def build_engine_b_prompt(
    node: dict[str, Any],
    ancestry: list[dict[str, Any]],
    linked_articles: list[dict[str, Any]],
) -> str:
    """Assemble 5-level taxonomy ancestry and Shared Knowledge Bridge context for Engine B."""
    ancestry_path = " -> ".join(
        f"L{n.get('level')}: {n.get('node_name')}" for n in ancestry
    )
    codes = ", ".join(node.get("governing_codes") or []) or "Standard API/ASME/IEC"
    tools = ", ".join(node.get("epc_tools") or []) or "Standard EPC Stack"

    if linked_articles:
        bridge_lines = []
        for idx, art in enumerate(linked_articles, start=1):
            bridge_lines.append(
                f"{idx}. {art.get('title')} "
                f"(Region: {art.get('project_region', 'GLOBAL')}, "
                f"Country: {art.get('project_country') or 'N/A'}, "
                f"Published: {art.get('published_at') or 'Recent'}, "
                f"URL: {art.get('canonical_url')})"
            )
        bridge_block = "\n".join(bridge_lines)
    else:
        bridge_block = "No recent Engine A articles linked to this node yet."

    return (
        f"Engine: Engine_B\n"
        f"Pillar: 5_PLANT_DISSECTION\n"
        f"Segment: {node.get('segment', '')}\n"
        f"Level: {node.get('level', '')}\n"
        f"Node Name: {node.get('node_name', '')}\n"
        f"Slug: {node.get('slug', '')}\n"
        f"Full Hierarchy Path: {ancestry_path}\n"
        f"Governing Codes: {codes}\n"
        f"EPC Software Tools: {tools}\n\n"
        f"Live Regional Project Context (Shared Knowledge Bridge):\n{bridge_block}"
    )


def run_generation(
    engine: str,
    limit_a: int,
    limit_b: int,
    dry_run: bool,
    live_llm: bool,
) -> int:
    """Execute Engine A and/or Engine B generation, Supabase persistence, and Obsidian export."""
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    should_call_llm = (not dry_run) or live_llm
    llm_client = RateLimitedDraftClient() if should_call_llm else None

    generated_items: list[dict[str, Any]] = []
    stats = {
        "engine_a_drafted": 0,
        "engine_b_drafted": 0,
        "vault_files_written": 0,
        "digest_path": "-",
        "gemini_calls": 0,
        "groq_fallback_calls": 0,
    }

    if engine in {"a", "both"}:
        approved = get_approved_articles(limit=limit_a)
        print(
            f"[INFO] Engine A queue: {len(approved)} approved article(s) loaded (limit={limit_a}).",
            flush=True,
        )
        for article in approved:
            article_id = str(article["id"])
            pillar_id = str(article.get("pillar_id") or "1_OG_TOOLS")
            raw_region = str(article.get("project_region") or "GLOBAL").strip().upper()
            region = raw_region if raw_region in VALID_REGIONS else "GLOBAL"
            print(
                f"  [STEP][Engine_A] Fetching entities & building prompt for: {article.get('title')}",
                flush=True,
            )
            entities = get_article_entities(article_id)
            system_prompt = load_prompt_template(pillar_id)
            user_prompt = build_engine_a_prompt(article, entities)

            if not should_call_llm or llm_client is None:
                print(
                    f"  [DRY-RUN][Engine_A] {article.get('title')} | "
                    f"pillar={pillar_id} | region={region} | "
                    f"entities={sum(len(v) for v in entities.values())}",
                    flush=True,
                )
                continue

            try:
                pack, provider_tag = llm_client.generate_pack(system_prompt, user_prompt)
            except Exception as exc:
                print(
                    f"[ERROR] Engine A generation failed for '{article.get('title')}': {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            safe_slug = sanitize_slug(pack.slug or article.get("title") or article_id[:8])
            draft_slug = f"{today_str}-{safe_slug}"
            record = {
                "engine": "Engine_A",
                "date": today_str,
                "slug": safe_slug,
                "title": pack.title,
                "pillar": pillar_id,
                "region": region,
                "country": str(article.get("project_country") or ""),
                "relevance_score": int(article.get("relevance_score") or 7),
                "status": "pending_review",
                "companies": entities.get("companies", []),
                "tools": entities.get("tools", []),
                "plant_nodes": entities.get("plant_nodes", []),
                "source_url": str(article.get("canonical_url") or ""),
                "summary_one_liner": pack.summary_one_liner,
                "knowledge_brief_md": pack.knowledge_brief_md,
                "linkedin_carousel_md": pack.linkedin_carousel_md,
                "short_post_md": pack.short_post_md,
                "video_script_60s_md": pack.video_script_60s_md,
            }

            if dry_run:
                print(
                    f"  [DRY-RUN][LIVE-LLM][Engine_A] {pack.title} "
                    f"(slug={safe_slug}, provider={provider_tag})",
                    flush=True,
                )
                continue

            vault_path = write_draft_markdown(record)
            print(f"  [VAULT] Wrote {vault_path}", flush=True)
            record["vault_path"] = vault_path
            draft_json = json.loads(pack.model_dump_json())
            draft_json["provider"] = provider_tag

            save_content_draft(
                {
                    "engine": "Engine_A",
                    "article_id": article_id,
                    "plant_taxonomy_id": None,
                    "slug": draft_slug,
                    "pillar_id": pillar_id,
                    "region": region,
                    "vault_path": vault_path,
                    "draft_json": draft_json,
                    "status": "pending_review",
                }
            )
            mark_article_drafted(article_id)
            generated_items.append(record)
            stats["engine_a_drafted"] += 1
            stats["vault_files_written"] += 1

    if engine in {"b", "both"}:
        nodes = get_next_queued_plant_nodes(limit=limit_b)
        print(
            f"[INFO] Engine B queue: {len(nodes)} queued plant node(s) loaded (limit={limit_b}).",
            flush=True,
        )
        for node in nodes:
            node_id = str(node["id"])
            print(
                f"  [STEP][Engine_B] Fetching ancestry & linked articles for: {node.get('node_name')}",
                flush=True,
            )
            ancestry = get_plant_node_ancestry(node_id)
            linked_articles = get_linked_articles_for_plant_node(node_id, limit=3)
            system_prompt = load_prompt_template("5_PLANT_DISSECTION")
            user_prompt = build_engine_b_prompt(node, ancestry, linked_articles)

            if not should_call_llm or llm_client is None:
                print(
                    f"  [DRY-RUN][Engine_B] {node.get('node_name')} "
                    f"(slug={node.get('slug')}, segment={node.get('segment')}, "
                    f"ancestry_depth={len(ancestry)}, linked_articles={len(linked_articles)})",
                    flush=True,
                )
                continue

            try:
                pack, provider_tag = llm_client.generate_pack(system_prompt, user_prompt)
            except Exception as exc:
                print(
                    f"[ERROR] Engine B generation failed for '{node.get('node_name')}': {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            safe_slug = sanitize_slug(str(node.get("slug") or pack.slug))
            # Explicit Engine B defaults to satisfy schema.sql region CHECK constraint
            engine_b_region = "GLOBAL"
            engine_b_country = ""
            record = {
                "engine": "Engine_B",
                "date": today_str,
                "slug": safe_slug,
                "segment": str(node.get("segment") or "UPSTREAM"),
                "title": pack.title,
                "pillar": "5_PLANT_DISSECTION",
                "region": engine_b_region,
                "country": engine_b_country,
                "relevance_score": 9,
                "status": "pending_review",
                "companies": [],
                "tools": [str(t) for t in (node.get("epc_tools") or [])],
                "plant_nodes": [str(node.get("node_name") or "")],
                "governing_codes": [str(c) for c in (node.get("governing_codes") or [])],
                "source_url": str(linked_articles[0].get("canonical_url") or "") if linked_articles else "",
                "summary_one_liner": pack.summary_one_liner,
                "knowledge_brief_md": pack.knowledge_brief_md,
                "linkedin_carousel_md": pack.linkedin_carousel_md,
                "short_post_md": pack.short_post_md,
                "video_script_60s_md": pack.video_script_60s_md,
            }

            if dry_run:
                print(
                    f"  [DRY-RUN][LIVE-LLM][Engine_B] {pack.title} "
                    f"(slug={safe_slug}, provider={provider_tag})",
                    flush=True,
                )
                continue

            vault_path = write_draft_markdown(record)
            print(f"  [VAULT] Wrote {vault_path}", flush=True)
            record["vault_path"] = vault_path
            draft_json = json.loads(pack.model_dump_json())
            draft_json["provider"] = provider_tag

            save_content_draft(
                {
                    "engine": "Engine_B",
                    "article_id": None,
                    "plant_taxonomy_id": node_id,
                    "slug": safe_slug,
                    "pillar_id": "5_PLANT_DISSECTION",
                    "region": engine_b_region,
                    "vault_path": vault_path,
                    "draft_json": draft_json,
                    "status": "pending_review",
                }
            )
            mark_plant_node_drafted(node_id)
            generated_items.append(record)
            stats["engine_b_drafted"] += 1
            stats["vault_files_written"] += 1

    if not dry_run:
        ensure_content_queue_base()
        if generated_items:
            stats["digest_path"] = update_daily_digest(today_str, generated_items)

    if llm_client is not None:
        stats["gemini_calls"] = llm_client.gemini_calls
        stats["groq_fallback_calls"] = llm_client.groq_fallback_calls

    print("\nContent Generation Summary:")
    print("-" * 46)
    for key, val in stats.items():
        print(f"{key:<24} {str(val):>20}")
    print("-" * 46)
    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the Content Conversion Factory."""
    parser = argparse.ArgumentParser(description="CAD SKILL Single-Call Content Factory")
    parser.add_argument(
        "--engine",
        choices=("a", "b", "both"),
        default="a",
        help="Which engine queue to draft (default: a).",
    )
    parser.add_argument(
        "--limit-a",
        type=int,
        default=3,
        help="Maximum Engine A articles to draft per run (default: 3).",
    )
    parser.add_argument(
        "--limit-b",
        type=int,
        default=1,
        help="Maximum Engine B plant nodes to dissect per run (default: 1).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=f"Inspect queues and planned inputs without writing to Supabase or {VAULT_DIR_NAME}/.",
    )
    parser.add_argument(
        "--live-llm",
        action="store_true",
        help="When combined with --dry-run, invoke Gemini/Groq without writing DB or files.",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entrypoint for Engines A & B content generation."""
    args = parse_args()
    return run_generation(
        engine=args.engine,
        limit_a=args.limit_a,
        limit_b=args.limit_b,
        dry_run=args.dry_run,
        live_llm=args.live_llm,
    )


if __name__ == "__main__":
    raise SystemExit(main())
