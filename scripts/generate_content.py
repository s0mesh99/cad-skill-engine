"""Single-call 3-Track Content Factory (Tech & AI, Business, Plant Dissections)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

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

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class ContentPack(BaseModel):
    """Synchronized 4-format output (plus optional Engine B Study Brief)."""

    title: str
    slug: str
    summary_one_liner: str
    study_brief_md: str = ""
    knowledge_brief_md: str
    linkedin_carousel_md: str
    short_post_md: str
    video_script_60s_md: str


class MarketBriefPack(BaseModel):
    """Concise 200-350 word Market Intelligence Brief for standard Business items."""

    title: str
    slug: str
    summary_one_liner: str
    market_brief_md: str


def load_prompt_template(prompt_name: str) -> str:
    """Load a modular Markdown system prompt from prompts/<prompt_name>.md."""
    prompt_path = PROMPTS_DIR / f"{prompt_name}.md"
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

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[SchemaT],
    ) -> SchemaT:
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
                f"  [LLM] Calling Gemini ({self.gemini_model}) | schema={schema_cls.__name__} "
                f"| prompt_chars={prompt_chars} (attempt {attempt + 1}/{len(backoff_delays) + 1})...",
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
                        response_schema=schema_cls,
                        thinking_config=types.ThinkingConfig(thinking_level="low"),
                    ),
                )
                elapsed = time.monotonic() - t0
                print(
                    f"  [LLM] Response received from gemini:{self.gemini_model} in {elapsed:.2f}s",
                    flush=True,
                )
                return schema_cls.model_validate_json((response.text or "").strip())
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

    def _invoke_groq_model(
        self,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[SchemaT],
        max_completion_tokens: int,
    ) -> SchemaT:
        assert self._groq_client is not None
        self._last_groq_ts = self._sleep_until(self._last_groq_ts, GROQ_DRAFT_MIN_SLEEP_SEC)
        prompt_chars = len(system_prompt) + len(user_prompt)
        print(
            f"  [LLM] Calling Groq ({model_name}) | schema={schema_cls.__name__} "
            f"| max_tokens={max_completion_tokens} | prompt_chars={prompt_chars}...",
            flush=True,
        )
        t0 = time.monotonic()
        self.groq_fallback_calls += 1

        create_kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": max_completion_tokens,
        }
        if "gpt-oss" in model_name.lower():
            create_kwargs["reasoning_effort"] = "low"

        response = self._groq_client.chat.completions.create(**create_kwargs)
        elapsed = time.monotonic() - t0
        print(
            f"  [LLM] Response received from groq:{model_name} in {elapsed:.2f}s",
            flush=True,
        )
        content = (response.choices[0].message.content or "{}").strip()
        return schema_cls.model_validate_json(content)

    def _call_groq(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[SchemaT],
    ) -> tuple[SchemaT, str]:
        if self._groq_client is None:
            raise RuntimeError("GROQ_API_KEY is not configured for fallback.")

        try:
            pack = self._invoke_groq_model(
                model_name=self.groq_model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                schema_cls=schema_cls,
                max_completion_tokens=16384,
            )
            return pack, self.groq_model
        except Exception as exc:
            err_msg = str(exc).lower()
            is_json_truncation = (
                "json_validate_failed" in err_msg
                or "max completion tokens" in err_msg
                or "max_tokens" in err_msg
            )
            retry_model = "llama-3.3-70b-versatile"
            if is_json_truncation and self.groq_model != retry_model:
                print(
                    f"  [RETRY] Groq {self.groq_model} hit JSON token limit ({exc}); "
                    f"retrying once with {retry_model} (max_completion_tokens=8192)...",
                    file=sys.stderr,
                    flush=True,
                )
                pack = self._invoke_groq_model(
                    model_name=retry_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema_cls=schema_cls,
                    max_completion_tokens=8192,
                )
                return pack, retry_model
            raise

    def generate_pack(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[SchemaT] = ContentPack,  # type: ignore[assignment]
    ) -> tuple[SchemaT, str]:
        """Generate structured output validated against `schema_cls` via Gemini with Groq fallback."""
        if not self.use_groq_fallback:
            try:
                return (
                    self._call_gemini(system_prompt, user_prompt, schema_cls),
                    f"gemini:{self.gemini_model}",
                )
            except Exception as exc:
                print(
                    f"  [FALLBACK] Gemini failed ({exc}); switching remainder of batch to Groq ({self.groq_model}).",
                    file=sys.stderr,
                    flush=True,
                )
                self.use_groq_fallback = True

        pack, used_model = self._call_groq(system_prompt, user_prompt, schema_cls)
        return pack, f"groq:{used_model}"


def resolve_article_track(article: dict[str, Any]) -> str:
    """Resolve TECH_AI vs BUSINESS track from triage_json with pillar fallback."""
    triage_json = article.get("triage_json") or {}
    track = str(triage_json.get("track") or "").strip().upper()
    if track in {"TECH_AI", "BUSINESS"}:
        return track
    return "TECH_AI" if article.get("pillar_id") == "1_OG_TOOLS" else "BUSINESS"


def build_engine_a_prompt(article: dict[str, Any], entities: dict[str, list[str]]) -> str:
    """Assemble structured input context for Track 1 (TECH_AI) or Track 3 (BUSINESS)."""
    triage_json = article.get("triage_json") or {}
    body_excerpt = str(article.get("raw_markdown") or "")[:MAX_ENGINE_A_INPUT_CHARS]
    return (
        f"Engine: Engine_A\n"
        f"Track: {resolve_article_track(article)}\n"
        f"Sub-Category: {triage_json.get('sub_category', '')}\n"
        f"Big News: {bool(triage_json.get('is_big_news', False))}\n"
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
    slug = str(node.get("slug") or "")
    series_label = "Season 1: Upstream CPF" if slug.startswith("s1-ep") else "Evergreen Reference"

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
        f"Track: PLANT_DISSECTION\n"
        f"Series: {series_label}\n"
        f"Pillar: 5_PLANT_DISSECTION\n"
        f"Segment: {node.get('segment', '')}\n"
        f"Level: {node.get('level', '')}\n"
        f"Node Name: {node.get('node_name', '')}\n"
        f"Slug: {slug}\n"
        f"Full Hierarchy Path: {ancestry_path}\n"
        f"Governing Codes: {codes}\n"
        f"EPC Software Tools: {tools}\n\n"
        f"Live Regional Project Context (Shared Knowledge Bridge):\n{bridge_block}"
    )


def _process_engine_a_track(
    articles: list[dict[str, Any]],
    track: str,
    today_str: str,
    should_call_llm: bool,
    dry_run: bool,
    llm_client: RateLimitedDraftClient | None,
    generated_items: list[dict[str, Any]],
    stats: dict[str, Any],
) -> None:
    """Generate and persist Tech & AI or Business content items."""
    for article in articles:
        article_id = str(article["id"])
        pillar_id = str(article.get("pillar_id") or ("1_OG_TOOLS" if track == "TECH_AI" else "4_OG_BUSINESS_GEO"))
        triage_json = article.get("triage_json") or {}
        sub_category = str(
            triage_json.get("sub_category")
            or ("CAD_TOOLS" if track == "TECH_AI" else "CAPEX_AWARDS")
        )
        is_big_news = bool(triage_json.get("is_big_news", False))
        relevance_score = int(article.get("relevance_score") or 7)
        raw_region = str(article.get("project_region") or "GLOBAL").strip().upper()
        region = raw_region if raw_region in VALID_REGIONS else "GLOBAL"

        if track == "TECH_AI":
            format_type = "full_pack"
            prompt_name = pillar_id
            schema_cls: type[BaseModel] = ContentPack
        elif is_big_news or relevance_score >= 9:
            format_type = "full_pack"
            prompt_name = (
                pillar_id
                if pillar_id in {"2_TIER1_EPC", "3_PURE_DESIGN", "4_OG_BUSINESS_GEO"}
                else "4_OG_BUSINESS_GEO"
            )
            schema_cls = ContentPack
        else:
            format_type = "market_brief"
            prompt_name = "4_BUSINESS_BRIEF"
            schema_cls = MarketBriefPack

        print(
            f"  [STEP][{track}] Fetching entities & building prompt ({format_type} via {prompt_name}.md) "
            f"for: {article.get('title')}",
            flush=True,
        )
        entities = get_article_entities(article_id)
        system_prompt = load_prompt_template(prompt_name)
        user_prompt = build_engine_a_prompt(article, entities)

        if not should_call_llm or llm_client is None:
            print(
                f"  [DRY-RUN][{track}] {article.get('title')} | format={format_type} | "
                f"big_news={is_big_news} | score={relevance_score} | region={region} | "
                f"entities={sum(len(v) for v in entities.values())}",
                flush=True,
            )
            continue

        try:
            pack, provider_tag = llm_client.generate_pack(
                system_prompt, user_prompt, schema_cls=schema_cls
            )
        except Exception as exc:
            print(
                f"[ERROR] {track} generation failed for '{article.get('title')}': {exc}",
                file=sys.stderr,
                flush=True,
            )
            continue

        safe_slug = sanitize_slug(pack.slug or article.get("title") or article_id[:8])
        draft_slug = f"{today_str}-{safe_slug}"

        record: dict[str, Any] = {
            "engine": "Engine_A",
            "track": track,
            "sub_category": sub_category,
            "format_type": format_type,
            "big_news": is_big_news,
            "series": "",
            "date": today_str,
            "slug": safe_slug,
            "title": pack.title,
            "pillar": pillar_id,
            "region": region,
            "country": str(article.get("project_country") or ""),
            "relevance_score": relevance_score,
            "status": "pending_review",
            "companies": entities.get("companies", []),
            "tools": entities.get("tools", []),
            "plant_nodes": entities.get("plant_nodes", []),
            "source_url": str(article.get("canonical_url") or ""),
            "summary_one_liner": pack.summary_one_liner,
        }
        if isinstance(pack, MarketBriefPack):
            record["market_brief_md"] = pack.market_brief_md
        else:
            record["study_brief_md"] = pack.study_brief_md
            record["knowledge_brief_md"] = pack.knowledge_brief_md
            record["linkedin_carousel_md"] = pack.linkedin_carousel_md
            record["short_post_md"] = pack.short_post_md
            record["video_script_60s_md"] = pack.video_script_60s_md

        if dry_run:
            print(
                f"  [DRY-RUN][LIVE-LLM][{track}] {pack.title} "
                f"(format={format_type}, slug={safe_slug}, provider={provider_tag})",
                flush=True,
            )
            continue

        vault_path = write_draft_markdown(record)
        print(f"  [VAULT] Wrote {vault_path}", flush=True)
        record["vault_path"] = vault_path
        draft_json = json.loads(pack.model_dump_json())
        draft_json["provider"] = provider_tag
        draft_json["track"] = track
        draft_json["format_type"] = format_type
        draft_json["big_news"] = is_big_news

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
        stats["vault_files_written"] += 1
        if track == "TECH_AI":
            stats["tech_ai_drafted"] += 1
        elif format_type == "full_pack":
            stats["business_big_news_drafted"] += 1
        else:
            stats["business_brief_drafted"] += 1


def run_generation(
    run_tech: bool,
    run_business: bool,
    run_plant: bool,
    limit_tech: int,
    limit_business: int,
    limit_plant: int,
    dry_run: bool,
    live_llm: bool,
) -> int:
    """Execute 3-Track Content Generation, Supabase persistence, and Obsidian export."""
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    should_call_llm = (not dry_run) or live_llm
    llm_client = RateLimitedDraftClient() if should_call_llm else None

    generated_items: list[dict[str, Any]] = []
    stats: dict[str, Any] = {
        "tech_ai_drafted": 0,
        "business_brief_drafted": 0,
        "business_big_news_drafted": 0,
        "plant_dissections_drafted": 0,
        "vault_files_written": 0,
        "digest_path": "-",
        "gemini_calls": 0,
        "groq_fallback_calls": 0,
    }

    if run_tech or run_business:
        pool_limit = max(50, limit_tech + limit_business + 20)
        approved_pool = get_approved_articles(limit=pool_limit)
        tech_queue = [a for a in approved_pool if resolve_article_track(a) == "TECH_AI"][:limit_tech]
        business_queue = [
            a for a in approved_pool if resolve_article_track(a) == "BUSINESS"
        ][:limit_business]

        if run_tech:
            print(
                f"[INFO] Track TECH_AI queue: {len(tech_queue)} article(s) selected (limit={limit_tech}).",
                flush=True,
            )
            _process_engine_a_track(
                articles=tech_queue,
                track="TECH_AI",
                today_str=today_str,
                should_call_llm=should_call_llm,
                dry_run=dry_run,
                llm_client=llm_client,
                generated_items=generated_items,
                stats=stats,
            )

        if run_business:
            print(
                f"[INFO] Track BUSINESS queue: {len(business_queue)} article(s) selected (limit={limit_business}).",
                flush=True,
            )
            _process_engine_a_track(
                articles=business_queue,
                track="BUSINESS",
                today_str=today_str,
                should_call_llm=should_call_llm,
                dry_run=dry_run,
                llm_client=llm_client,
                generated_items=generated_items,
                stats=stats,
            )

    if run_plant:
        nodes = get_next_queued_plant_nodes(limit=limit_plant)
        print(
            f"[INFO] Track PLANT_DISSECTION queue: {len(nodes)} queued node(s) loaded (limit={limit_plant}).",
            flush=True,
        )
        for node in nodes:
            node_id = str(node["id"])
            node_slug = str(node.get("slug") or "")
            segment = str(node.get("segment") or "UPSTREAM").upper()
            series = "Season 1: Upstream CPF" if node_slug.startswith("s1-ep") else ""
            sub_category = f"{segment}_SERIES"

            print(
                f"  [STEP][PLANT_DISSECTION] Fetching ancestry & linked articles for: {node.get('node_name')}",
                flush=True,
            )
            ancestry = get_plant_node_ancestry(node_id)
            linked_articles = get_linked_articles_for_plant_node(node_id, limit=3)
            system_prompt = load_prompt_template("5_PLANT_DISSECTION")
            user_prompt = build_engine_b_prompt(node, ancestry, linked_articles)

            if not should_call_llm or llm_client is None:
                print(
                    f"  [DRY-RUN][PLANT_DISSECTION] {node.get('node_name')} "
                    f"(slug={node_slug}, series={series or segment}, "
                    f"ancestry_depth={len(ancestry)}, linked_articles={len(linked_articles)})",
                    flush=True,
                )
                continue

            try:
                pack, provider_tag = llm_client.generate_pack(
                    system_prompt, user_prompt, schema_cls=ContentPack
                )
            except Exception as exc:
                print(
                    f"[ERROR] PLANT_DISSECTION generation failed for '{node.get('node_name')}': {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            safe_slug = sanitize_slug(node_slug or pack.slug)
            engine_b_region = "GLOBAL"
            engine_b_country = ""
            record = {
                "engine": "Engine_B",
                "track": "PLANT_DISSECTION",
                "sub_category": sub_category,
                "format_type": "full_pack",
                "big_news": False,
                "series": series,
                "date": today_str,
                "slug": safe_slug,
                "segment": segment,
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
                "study_brief_md": pack.study_brief_md,
                "knowledge_brief_md": pack.knowledge_brief_md,
                "linkedin_carousel_md": pack.linkedin_carousel_md,
                "short_post_md": pack.short_post_md,
                "video_script_60s_md": pack.video_script_60s_md,
            }

            if dry_run:
                print(
                    f"  [DRY-RUN][LIVE-LLM][PLANT_DISSECTION] {pack.title} "
                    f"(slug={safe_slug}, provider={provider_tag})",
                    flush=True,
                )
                continue

            vault_path = write_draft_markdown(record)
            print(f"  [VAULT] Wrote {vault_path}", flush=True)
            record["vault_path"] = vault_path
            draft_json = json.loads(pack.model_dump_json())
            draft_json["provider"] = provider_tag
            draft_json["track"] = "PLANT_DISSECTION"
            draft_json["series"] = series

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
            stats["plant_dissections_drafted"] += 1
            stats["vault_files_written"] += 1

    if not dry_run:
        ensure_content_queue_base()
        if generated_items:
            stats["digest_path"] = update_daily_digest(today_str, generated_items)

    if llm_client is not None:
        stats["gemini_calls"] = llm_client.gemini_calls
        stats["groq_fallback_calls"] = llm_client.groq_fallback_calls

    print("\nContent Generation Summary:")
    print("-" * 50)
    for key, val in stats.items():
        print(f"{key:<28} {str(val):>20}")
    print("-" * 50)
    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the 3-Track Content Conversion Factory."""
    parser = argparse.ArgumentParser(description="CAD SKILL 3-Track Content Factory")
    parser.add_argument(
        "--track",
        choices=("tech", "business", "plant", "all"),
        default=None,
        help="Track(s) to draft: tech, business, plant, or all.",
    )
    parser.add_argument(
        "--limit-tech",
        type=int,
        default=3,
        help="Maximum TECH_AI articles to draft (default: 3).",
    )
    parser.add_argument(
        "--limit-business",
        type=int,
        default=2,
        help="Maximum BUSINESS articles to draft (default: 2).",
    )
    parser.add_argument(
        "--limit-plant",
        type=int,
        default=1,
        help="Maximum PLANT_DISSECTION nodes to dissect (default: 1).",
    )
    # Backward-compatible aliases for legacy --engine invocations
    parser.add_argument(
        "--engine",
        choices=("a", "b", "both"),
        default=None,
        help="Legacy alias for --track (a -> tech+business, b -> plant, both -> all).",
    )
    parser.add_argument("--limit-a", type=int, default=None, help="Legacy alias for Engine A limit.")
    parser.add_argument("--limit-b", type=int, default=None, help="Legacy alias for Engine B limit.")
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
    """CLI entrypoint for 3-Track content generation."""
    args = parse_args()

    limit_tech = args.limit_tech
    limit_business = args.limit_business
    limit_plant = args.limit_plant

    if args.track is not None:
        run_tech = args.track in {"tech", "all"}
        run_business = args.track in {"business", "all"}
        run_plant = args.track in {"plant", "all"}
    elif args.engine is not None:
        run_tech = args.engine in {"a", "both"}
        run_business = args.engine in {"a", "both"}
        run_plant = args.engine in {"b", "both"}
        if args.limit_a is not None:
            limit_tech = args.limit_a
            limit_business = args.limit_a
        if args.limit_b is not None:
            limit_plant = args.limit_b
    else:
        run_tech = True
        run_business = True
        run_plant = False

    return run_generation(
        run_tech=run_tech,
        run_business=run_business,
        run_plant=run_plant,
        limit_tech=limit_tech,
        limit_business=limit_business,
        limit_plant=limit_plant,
        dry_run=args.dry_run,
        live_llm=args.live_llm,
    )


if __name__ == "__main__":
    raise SystemExit(main())
