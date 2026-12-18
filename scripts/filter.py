"""Engine A 3-layer filtering funnel: rapidfuzz dedup, regex gate, LLM triage & entity linking."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Literal

import groq
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field, field_validator
from rapidfuzz import fuzz

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

from scripts.db import (  # noqa: E402
    get_recent_titles,
    get_reference_lookups,
    get_unfiltered_articles,
    insert_entity_links,
    update_article_triage,
)

FUZZY_SIMILARITY_THRESHOLD = 80.0
GEMINI_MIN_SLEEP_SEC = 5.0
GROQ_MIN_SLEEP_SEC = 7.0
MAX_LLM_WORDS = 600

BLACKLIST_TERMS: tuple[str, ...] = (
    "residential",
    "commercial building",
    "highway",
    "railway",
    "metro rail",
    "airport",
    "hospital",
    "mining",
    "dividend",
    "quarterly earnings",
    "earnings call",
    "stock split",
    "board appointment",
    "webinar registration",
    "crypto",
    "real estate",
)

WHITELIST_TERMS: tuple[str, ...] = (
    "oil",
    "gas",
    "hydrocarbon",
    "lng",
    "flng",
    "fpso",
    "refinery",
    "refining",
    "petrochemical",
    "offshore",
    "subsea",
    "upstream",
    "midstream",
    "downstream",
    "pipeline",
    "feed",
    "pre-feed",
    "epc",
    "epcm",
    "pmc",
    "turnaround",
    "brownfield",
    "sp3d",
    "smart 3d",
    "octave forte",
    "aveva e3d",
    "e3d",
    "caesar ii",
    "openplant",
    "hysys",
    "pipesim",
    "pv elite",
    "staad",
    "tekla",
    "p&id",
    "digital twin",
    "autocad",
    "navisworks",
    "bentley",
    "aspen",
    "slb",
    "aramco",
    "adnoc",
    "qatarenergy",
    "saipem",
    "technip",
    "bechtel",
    "fluor",
    "mcdermott",
    "worley",
    "wood",
    "kbr",
    "kent",
    "eil",
    "freecad",
    "cadquery",
    "ezdxf",
    "mcp",
    "bim",
    "clash detection",
    "laser scan",
    "point cloud",
    "modularization",
)

BLACKLIST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE))
    for term in BLACKLIST_TERMS
]
WHITELIST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE))
    for term in WHITELIST_TERMS
]

TRIAGE_SYSTEM_PROMPT = (
    "You are an Oil & Gas EPC, plant engineering, and CAD/CAE intelligence analyst. "
    "Classify each article strictly as JSON matching the required schema. "
    "Only mark is_oil_and_gas=true for upstream, midstream, downstream, refining, "
    "petrochemical, LNG, offshore, EPC/FEED/PMC, or O&G CAD/simulation/AI software topics. "
    "Route CAD/BIM software, AI/MCP/automation, digital twins, simulation, modularization, "
    "and design workflows to track='TECH_AI'. Route CAPEX awards, EPC/FEED contracts, M&A, "
    "LSTK/reimbursable economics, and macro market moves to track='BUSINESS'. "
    "Scoring & Big-News Rubric (strict): "
    "Score 7 or 8 with is_big_news=false MUST be the default for normal business news "
    "(routine contract wins under $1B, brokerage/analyst commentary, stock notes, regional "
    "capex updates, and quarterly operational updates). "
    "Score 9 or 10 and/or is_big_news=true is STRICTLY reserved for rare, industry-moving events: "
    "megaproject EPC awards >= $1B, major FIDs, top-tier EPC/software M&A, major CAD platform "
    "releases/rebrands, or major geopolitical energy shifts."
)


class TriageResult(BaseModel):
    """Structured Layer 3 triage output returned by Gemini or Groq."""

    is_oil_and_gas: bool
    track: Literal["TECH_AI", "BUSINESS"]
    sub_category: Literal[
        "CAD_TOOLS",
        "AI_AUTOMATION",
        "ENG_METHODS",
        "CAPEX_AWARDS",
        "CONTRACT_ECONOMICS",
        "MARKET_SHIFT",
    ]
    is_big_news: bool = False
    pillar_id: Literal["1_OG_TOOLS", "2_TIER1_EPC", "3_PURE_DESIGN", "4_OG_BUSINESS_GEO"]
    project_region: Literal[
        "MIDDLE_EAST", "ASIA_PACIFIC", "AMERICAS", "EUROPE_NORTH_SEA", "AFRICA", "GLOBAL"
    ]
    project_country: str = ""
    contractor_origin: str = ""
    companies: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    linked_plant_slugs: list[str] = Field(default_factory=list)
    relevance_score: int = Field(ge=1, le=10)
    reason: str = ""

    @field_validator("relevance_score", mode="before")
    @classmethod
    def _clamp_score(cls, value: Any) -> int:
        try:
            score = int(value)
        except (TypeError, ValueError):
            return 1
        return max(1, min(10, score))


def normalize_title(title: str) -> str:
    """Normalize article title for deterministic fuzzy comparison."""
    return re.sub(r"\s+", " ", (title or "").lower()).strip()


def first_n_words(text: str, limit: int = MAX_LLM_WORDS) -> str:
    """Return at most `limit` whitespace-delimited words from text."""
    words = (text or "").split()
    return " ".join(words[:limit])


def check_layer1_duplicate(
    article_id: str,
    title: str,
    known_titles: list[tuple[str, str]],
) -> tuple[bool, dict[str, Any]]:
    """Compare normalized title against recent non-duplicate titles via rapidfuzz."""
    norm_title = normalize_title(title)
    if not norm_title:
        return False, {}

    best_score = 0.0
    best_match_id = ""
    norm_tokens = norm_title.split()
    if len(norm_tokens) < 3:
        return False, {}

    for other_id, other_title in known_titles:
        if other_id == article_id or not other_title:
            continue
        if len(other_title.split()) < 3:
            continue
        score = float(fuzz.token_set_ratio(norm_title, other_title))
        if score > best_score:
            best_score = score
            best_match_id = other_id

    if best_score >= FUZZY_SIMILARITY_THRESHOLD:
        return True, {"duplicate_of_id": best_match_id, "similarity": round(best_score, 2)}
    return False, {}


def check_layer2_regex(title: str, raw_markdown: str) -> tuple[bool, dict[str, Any]]:
    """Run zero-token blacklist and mandatory O&G whitelist word-boundary checks."""
    sample = f"{title}\n{(raw_markdown or '')[:2500]}"

    blacklist_hits = [term for term, pat in BLACKLIST_PATTERNS if pat.search(sample)]
    if blacklist_hits:
        return False, {"gate": "blacklist", "matched": blacklist_hits}

    whitelist_hits = [term for term, pat in WHITELIST_PATTERNS if pat.search(sample)]
    if not whitelist_hits:
        return False, {"gate": "whitelist_miss", "matched": []}

    return True, {"gate": "passed", "matched": whitelist_hits[:10]}


def _build_triage_prompt(
    article: dict[str, Any],
    plant_slugs: list[str],
) -> str:
    """Construct compact Layer 3 prompt containing title, 600 words, and valid enums."""
    excerpt = first_n_words(article.get("raw_markdown") or "", MAX_LLM_WORDS)
    slugs_str = ", ".join(plant_slugs)
    return (
        f"Title: {article.get('title', '')}\n"
        f"Source Hint Pillar: {article.get('pillar_id', '')}\n"
        f"Source Hint Region: {article.get('project_region', '')}\n\n"
        f"Valid track: TECH_AI (CAD/BIM/AI/MCP/digital twins/simulation/design methods), "
        f"BUSINESS (CAPEX/awards/contracts/M&A/market shifts)\n"
        f"Valid sub_category: CAD_TOOLS, AI_AUTOMATION, ENG_METHODS, CAPEX_AWARDS, CONTRACT_ECONOMICS, MARKET_SHIFT\n"
        f"Valid pillar_id: 1_OG_TOOLS, 2_TIER1_EPC, 3_PURE_DESIGN, 4_OG_BUSINESS_GEO\n"
        f"Valid project_region: MIDDLE_EAST, ASIA_PACIFIC, AMERICAS, EUROPE_NORTH_SEA, AFRICA, GLOBAL\n"
        f"Valid plant_taxonomy slugs (choose 0-4 relevant slugs or []):\n{slugs_str}\n\n"
        f"Return JSON with exact keys: is_oil_and_gas (bool), track, sub_category, "
        f"is_big_news (bool), pillar_id, project_region, project_country (str), "
        f"contractor_origin (str), companies (list[str]), tools (list[str]), "
        f"linked_plant_slugs (list[str]), relevance_score (int 1-10), reason (1 sentence).\n\n"
        f"Article Excerpt (max 600 words):\n{excerpt}"
    )


class RateLimitedTriageClient:
    """Free-tier LLM triage runner with Gemini primary and automatic Groq fallback."""

    def __init__(self) -> None:
        self.gemini_model = os.getenv("GEMINI_TRIAGE_MODEL", "gemini-3.5-flash-lite").strip()
        self.groq_model = os.getenv("GROQ_TRIAGE_MODEL", "openai/gpt-oss-20b").strip()
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()

        self._gemini_client: genai.Client | None = (
            genai.Client(api_key=self.gemini_key) if self.gemini_key else None
        )
        self._groq_client: groq.Groq | None = (
            groq.Groq(api_key=self.groq_key) if self.groq_key else None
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

    def _call_gemini(self, prompt: str) -> TriageResult:
        if self._gemini_client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        backoff_delays = (5.0, 10.0)
        last_exc: Exception | None = None
        for attempt in range(len(backoff_delays) + 1):
            self._last_gemini_ts = self._sleep_until(self._last_gemini_ts, GEMINI_MIN_SLEEP_SEC)
            try:
                self.gemini_calls += 1
                response = self._gemini_client.models.generate_content(
                    model=self.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=TRIAGE_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=TriageResult,
                    ),
                )
                raw_text = (response.text or "").strip()
                return TriageResult.model_validate_json(raw_text)
            except genai_errors.APIError as exc:
                last_exc = exc
                status = getattr(exc, "code", None)
                msg = str(exc).lower()
                is_quota_or_rate = status in {429, 503} or "resource_exhausted" in msg or "quota" in msg
                if is_quota_or_rate and attempt < len(backoff_delays):
                    time.sleep(backoff_delays[attempt])
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                if attempt < len(backoff_delays) and "429" in str(exc):
                    time.sleep(backoff_delays[attempt])
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    def _call_groq(self, prompt: str) -> TriageResult:
        if self._groq_client is None:
            raise RuntimeError("GROQ_API_KEY is not configured for fallback.")

        self._last_groq_ts = self._sleep_until(self._last_groq_ts, GROQ_MIN_SLEEP_SEC)
        self.groq_fallback_calls += 1
        response = self._groq_client.chat.completions.create(
            model=self.groq_model,
            messages=[
                {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = (response.choices[0].message.content or "{}").strip()
        return TriageResult.model_validate_json(content)

    def triage(self, prompt: str) -> tuple[TriageResult, str]:
        """Run triage via Gemini, falling back to Groq for the remainder of the batch on quota/error."""
        if not self.use_groq_fallback:
            try:
                return self._call_gemini(prompt), f"gemini:{self.gemini_model}"
            except Exception as exc:
                print(
                    f"[WARN] Gemini triage unavailable ({exc}); switching remainder of batch to Groq fallback.",
                    file=sys.stderr,
                )
                self.use_groq_fallback = True

        return self._call_groq(prompt), f"groq:{self.groq_model}"


def build_lookup_maps(
    lookups: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, str], dict[str, str], dict[str, str], list[str]]:
    """Build case-insensitive lookup maps for companies, tools (+legacy), and plant slugs."""
    company_map: dict[str, str] = {}
    for row in lookups.get("companies", []):
        name = (row.get("name") or "").strip()
        if name:
            company_map[name.lower()] = row["id"]
            # Index short parenthetical acronym/alias if present, e.g. "(EIL)"
            paren_match = re.search(r"\(([^)]+)\)", name)
            if paren_match:
                alias = paren_match.group(1).strip().lower()
                base = re.sub(r"\s*\([^)]+\)", "", name).strip().lower()
                if alias:
                    company_map.setdefault(alias, row["id"])
                if base:
                    company_map.setdefault(base, row["id"])

    tool_map: dict[str, str] = {}
    for row in lookups.get("tools", []):
        name = (row.get("name") or "").strip()
        if name:
            tool_map[name.lower()] = row["id"]
        for legacy in row.get("legacy_names") or []:
            legacy_clean = str(legacy).strip().lower()
            if legacy_clean:
                tool_map.setdefault(legacy_clean, row["id"])

    plant_map: dict[str, str] = {}
    prompt_slugs: list[str] = []
    for row in lookups.get("plant_taxonomy", []):
        slug = (row.get("slug") or "").strip().lower()
        if slug:
            plant_map[slug] = row["id"]
            if int(row.get("level") or 0) >= 2:
                prompt_slugs.append(slug)

    return company_map, tool_map, plant_map, prompt_slugs


def build_entity_links(
    article_id: str,
    triage: TriageResult,
    company_map: dict[str, str],
    tool_map: dict[str, str],
    plant_map: dict[str, str],
) -> list[dict[str, Any]]:
    """Create separate entity_links rows per matched company, tool, and plant node."""
    links: list[dict[str, Any]] = []
    region = triage.project_region

    matched_companies: set[str] = set()
    for raw_name in triage.companies:
        cid = company_map.get(str(raw_name).strip().lower())
        if cid and cid not in matched_companies:
            matched_companies.add(cid)
            links.append(
                {
                    "article_id": article_id,
                    "company_id": cid,
                    "tool_id": None,
                    "plant_taxonomy_id": None,
                    "region": region,
                }
            )

    matched_tools: set[str] = set()
    for raw_tool in triage.tools:
        tid = tool_map.get(str(raw_tool).strip().lower())
        if tid and tid not in matched_tools:
            matched_tools.add(tid)
            links.append(
                {
                    "article_id": article_id,
                    "company_id": None,
                    "tool_id": tid,
                    "plant_taxonomy_id": None,
                    "region": region,
                }
            )

    matched_plants: set[str] = set()
    for raw_slug in triage.linked_plant_slugs:
        pid = plant_map.get(str(raw_slug).strip().lower())
        if pid and pid not in matched_plants:
            matched_plants.add(pid)
            links.append(
                {
                    "article_id": article_id,
                    "company_id": None,
                    "tool_id": None,
                    "plant_taxonomy_id": pid,
                    "region": region,
                }
            )

    return links


def run_filter(limit: int, dry_run: bool, no_llm: bool) -> int:
    """Execute the 3-layer filtering funnel on `new` articles in raw_articles."""
    articles = get_unfiltered_articles(limit=limit)
    recent_rows = get_recent_titles(days=7)
    known_titles: list[tuple[str, str]] = [
        (str(row["id"]), normalize_title(row.get("title") or ""))
        for row in recent_rows
        if row.get("triage_status") != "duplicate" and row.get("title")
    ]

    lookups = get_reference_lookups()
    company_map, tool_map, plant_map, prompt_slugs = build_lookup_maps(lookups)
    llm_runner = None if no_llm else RateLimitedTriageClient()

    stats = {
        "processed": 0,
        "duplicates": 0,
        "rejected_regex": 0,
        "rejected_llm": 0,
        "approved_for_draft": 0,
        "approved_tech_ai": 0,
        "approved_business_brief": 0,
        "approved_business_big_news": 0,
        "entity_links_created": 0,
        "gemini_calls": 0,
        "groq_fallback_calls": 0,
    }

    for article in articles:
        stats["processed"] += 1
        article_id = str(article["id"])
        title = str(article.get("title") or "")
        raw_md = str(article.get("raw_markdown") or "")

        # Layer 1: Deterministic / fuzzy syndication deduplication (0 tokens)
        is_dup, dup_info = check_layer1_duplicate(article_id, title, known_titles)
        if is_dup:
            stats["duplicates"] += 1
            if dry_run:
                print(f"[DRY-RUN][DUPLICATE] {title} -> {dup_info}")
            else:
                update_article_triage(
                    article_id,
                    {"triage_status": "duplicate", "triage_json": dup_info},
                )
            continue

        known_titles.append((article_id, normalize_title(title)))

        # Layer 2: Hard Oil & Gas regex gate (0 tokens)
        passed_l2, regex_info = check_layer2_regex(title, raw_md)
        if not passed_l2:
            stats["rejected_regex"] += 1
            if dry_run:
                print(f"[DRY-RUN][REJECTED_REGEX] {title} -> {regex_info}")
            else:
                update_article_triage(
                    article_id,
                    {"triage_status": "rejected_regex", "triage_json": regex_info},
                )
            continue

        if no_llm or llm_runner is None:
            print(f"[NO-LLM][PASS_L2] {title} -> {regex_info['matched']}")
            continue

        # Layer 3: Structured JSON LLM Triage + Entity Cross-Linking
        prompt = _build_triage_prompt(article, prompt_slugs)
        try:
            triage, provider_tag = llm_runner.triage(prompt)
        except Exception as exc:
            print(f"[ERROR] Layer 3 triage failed for '{title}': {exc}", file=sys.stderr)
            continue

        approved = triage.is_oil_and_gas and triage.relevance_score >= 7
        next_status = "approved_for_draft" if approved else "rejected_llm"
        if approved:
            stats["approved_for_draft"] += 1
            if triage.track == "TECH_AI":
                stats["approved_tech_ai"] += 1
            elif triage.is_big_news or triage.relevance_score >= 9:
                stats["approved_business_big_news"] += 1
            else:
                stats["approved_business_brief"] += 1
        else:
            stats["rejected_llm"] += 1

        triage_payload = json.loads(triage.model_dump_json())
        triage_payload["provider"] = provider_tag
        triage_payload["regex_hits"] = regex_info["matched"]

        links = (
            build_entity_links(article_id, triage, company_map, tool_map, plant_map)
            if approved
            else []
        )

        if dry_run:
            print(
                f"[DRY-RUN][{next_status.upper()}] ({triage.relevance_score}/10 | "
                f"{triage.track}/{triage.sub_category} | big_news={triage.is_big_news} | "
                f"{triage.pillar_id} | {triage.project_region}) {title} -> "
                f"links={len(links)} | {triage.reason}"
            )
            stats["entity_links_created"] += len(links)
        else:
            update_article_triage(
                article_id,
                {
                    "triage_status": next_status,
                    "pillar_id": triage.pillar_id,
                    "project_region": triage.project_region,
                    "project_country": triage.project_country,
                    "contractor_origin": triage.contractor_origin,
                    "relevance_score": triage.relevance_score,
                    "triage_json": triage_payload,
                },
            )
            if links:
                stats["entity_links_created"] += insert_entity_links(links)

    if llm_runner is not None:
        stats["gemini_calls"] = llm_runner.gemini_calls
        stats["groq_fallback_calls"] = llm_runner.groq_fallback_calls

    print("\nFilter Summary:")
    print("-" * 38)
    for key, val in stats.items():
        print(f"{key:<28} {val:>8}")
    print("-" * 38)
    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the 3-layer filtering funnel."""
    parser = argparse.ArgumentParser(description="CAD SKILL Engine A 3-Layer Filtering Funnel")
    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Maximum `new` articles to process per run (default: 30).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run Layers 1-3 and print decisions without writing to Supabase.",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Run Layers 1 & 2 only (zero LLM API calls).",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entrypoint for Engine A filtering."""
    args = parse_args()
    return run_filter(limit=args.limit, dry_run=args.dry_run, no_llm=args.no_llm)


if __name__ == "__main__":
    raise SystemExit(main())
