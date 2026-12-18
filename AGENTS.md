# CAD SKILL — Workspace Rules (`AGENTS.md`)

This file is the root Antigravity rule file for `cad-skill-engine` and applies on every turn.

## 1. Project Overview: Dual-Engine Oil & Gas Automation

**CAD SKILL** is a 100% Oil & Gas automated intelligence and content production system built around a 3-Track architecture backed by a shared Supabase PostgreSQL database (`entity_links` join table) and an Obsidian `cad-skill-engine/` knowledge hub:

- **Track 1 — `TECH_AI` (Engine A Primary Focus):**
  - CAD tools, 3D plant design, P&ID automation, piping stress, process simulation, digital twins, and AI/MCP/CAD scripting workflows (`1_OG_TOOLS`) → `cad-skill-engine/01_Tech_and_AI/` (always Full 4-Format Pack).
- **Track 2 — `PLANT_DISSECTION` (Proactive Engine B Series):**
  - Pillar `5_PLANT_DISSECTION`: Walks sequentially through the pre-seeded **Master Plant Hierarchy** dequeued from Supabase `plant_taxonomy` (`Season 1: Upstream — Onshore CPF` episodes `s1-ep01`..`s1-ep12` at `sequence_order` `1..12`, followed by evergreen Upstream/Midstream/Downstream nodes at `101..205`) → `cad-skill-engine/02_Plant_Dissections/` (including `season_01_upstream_cpf/`).
  - Every Engine B episode uses the **Learn-First Personal Study Brief (`## 0`) + 7-Lens Multi-Disciplinary Breakdown** ("Same Asset, Different Eyes", Job Opportunities, and "Earn More" Playbook + Live Regional Project Context via `entity_links`).
- **Track 3 — `BUSINESS` (Market & Money-Flow Radar):**
  - Tier-1 EPC execution (`2_TIER1_EPC`), Pure Design / FEED / PMC (`3_PURE_DESIGN`), and Regional O&G CAPEX (`4_OG_BUSINESS_GEO`) across **Middle East**, **Asia-Pacific**, **Americas**, **Europe**, and **Africa** → `cad-skill-engine/04_Business_Markets/`:
    - Standard items (`score` 7–8 and `is_big_news=false`) → concise **Market Intelligence Brief** (`200–350` words).
    - Big News (`is_big_news=true` or `score >= 9`) and Sunday Weekly Roundups → **Full 4-Format Pack** (`big_news: true`).
  - Engine A uses a 3-layer filtering funnel: Layer 1 deterministic dedup (canonical URL SHA-256 + `rapidfuzz` >= 80%), Layer 2 Oil & Gas regex whitelist/blacklist gate, Layer 3 structured LLM triage (`is_oil_and_gas = true` and `relevance_score >= 7`) with `track`, `sub_category`, and `is_big_news` classification.

---

## 2. Strict $0 Free-Tier Constraints

All architecture, scripts, and workflows MUST operate at **$0/month** with zero paid APIs:

- **GitHub Actions (Private Repo):** `2,000 min/mo` max (`ubuntu-latest`); keep default `$0` spending cap and avoid heavy/slow dependencies in default workflows.
- **Supabase Free Tier:** `500 MB` DB max — store **clean Markdown only**, **NEVER raw HTML**. Daily cron prevents 7-day project pause; Sunday job prunes raw Markdown older than 90 days and commits compressed JSON backups to `/backups/`.
- **Gemini API Free Tier (Primary Cloud AI):**
  - **Gemini Flash-Lite (`15 RPM`):** Used for Layer 3 triage — enforce `>= 5s` sleep between requests.
  - **Gemini Flash (`5 RPM`):** Used for 4-format content drafting — enforce `>= 14s` sleep between requests, plus exponential backoff on HTTP `429`.
- **Groq API Free Tier (Automatic Fallback Only):** `10 RPM` / `100 RPD` per model with `>= 7s` sleep — invoke strictly as an automatic fallback when Gemini hits its daily cap.
- **Zero Paid APIs:** Never introduce paid APIs, paid SaaS connectors, or non-free-tier dependencies.

---

## 3. Output Convention (Mandatory Obsidian YAML Frontmatter)

Every generated Obsidian draft in `cad-skill-engine/` MUST start with this exact YAML frontmatter schema so Obsidian **Bases** Kanban and Table views work automatically:

```yaml
---
title: ""
date: YYYY-MM-DD
engine: Engine_A # Engine_A | Engine_B | Weekly_Roundup
track: TECH_AI # TECH_AI | PLANT_DISSECTION | BUSINESS
sub_category: CAD_TOOLS # CAD_TOOLS | AI_AUTOMATION | ENG_METHODS | CAPEX_AWARDS | CONTRACT_ECONOMICS | MARKET_SHIFT | UPSTREAM_SERIES
pillar: 1_OG_TOOLS # 1_OG_TOOLS | 2_TIER1_EPC | 3_PURE_DESIGN | 4_OG_BUSINESS_GEO | 5_PLANT_DISSECTION
format_type: full_pack # full_pack | market_brief
big_news: false
series: "" # e.g. "Season 1: Upstream CPF"
region: MIDDLE_EAST # MIDDLE_EAST | ASIA_PACIFIC | AMERICAS | EUROPE_NORTH_SEA | AFRICA | GLOBAL
country: ""
relevance_score: 0
status: pending_review
companies: []
tools: []
plant_nodes: []
source_url: ""
---
```

Approved `full_pack` items generate a synchronized 4-format Content Pack in one structured LLM call (Knowledge Brief, LinkedIn Carousel, Short Post / X Thread, 60s Video Script — plus `## 0. Personal Study Brief` for Engine B), standard `market_brief` items generate a 200–350 word Market Intelligence Brief, and daily briefings are written to `cad-skill-engine/00_Daily_Digests/YYYY-MM-DD.md` alongside entity stubs in `cad-skill-engine/03_Entities/`.

---

## 4. Security Rule

- **Never hardcode API keys, tokens, or database credentials** in any script, config, prompt, or workflow.
- Always load secrets locally from `.env` via `python-dotenv` (`SUPABASE_URL`, `SUPABASE_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`) and from GitHub Repository Secrets in GitHub Actions.
- `.env` must always remain listed in `.gitignore`.

---

## 5. Git Sync Safety Rule

- Every GitHub Actions workflow that commits generated content or backups MUST run `git pull --rebase` before pushing to `cad-skill-engine/` (or the repository) to prevent conflicts with Obsidian Git Sync edits.
