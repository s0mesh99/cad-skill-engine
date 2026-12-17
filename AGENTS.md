# CAD SKILL — Workspace Rules (`AGENTS.md`)

This file is the root Antigravity rule file for `cad-skill-engine` and applies on every turn.

## 1. Project Overview: Dual-Engine Oil & Gas Automation

**CAD SKILL** is a 100% Oil & Gas automated intelligence and content production system built around a dual-engine architecture backed by a shared Supabase PostgreSQL database (`entity_links` join table) and an Obsidian `cad-skill-engine/` knowledge hub:

- **Engine A (Reactive / Event-Driven Intelligence):**
  - Collects, deduplicates, filters, and geo-tags live updates across four pillars:
    - `1_OG_TOOLS`: Live CAD, 3D plant design, P&ID, piping stress, process simulation, and AI/MCP updates (Octave/Hexagon, AVEVA, Autodesk, Bentley, AspenTech, SLB, DNV, Ansys).
    - `2_TIER1_EPC`: Tier-1 Oil & Gas EPC contractors executing megaprojects.
    - `3_PURE_DESIGN`: Pure-play engineering, Pre-FEED, FEED, detailed design, and PMC firms.
    - `4_OG_BUSINESS_GEO`: FIDs, EPC/FEED contract awards, CAPEX cycles, and M&A/JVs mapped across **Middle East** (`MIDDLE_EAST`), **Asia-Pacific** (`ASIA_PACIFIC`), **Americas** (`AMERICAS`), **Europe** (`EUROPE_NORTH_SEA`), and **Africa** (`AFRICA`), tracking both `project_region`/`project_country` and `contractor_origin`/`execution_hub`.
  - Uses a 3-layer filtering funnel: Layer 1 deterministic dedup (canonical URL SHA-256 + `rapidfuzz` >= 80%), Layer 2 Oil & Gas regex whitelist/blacklist gate, Layer 3 structured LLM triage (`is_oil_and_gas = true` and `relevance_score >= 7`).

- **Engine B (Proactive / Taxonomy-Driven Plant Dissection):**
  - Pillar `5_PLANT_DISSECTION`: Walks methodically through a pre-seeded 5-level Upstream / Midstream / Downstream **Master Plant Hierarchy** dequeued from Supabase `plant_taxonomy`:
    1. Value Chain Segment (Upstream, Midstream, Downstream)
    2. Plant / Facility Type
    3. Plant Areas & Process Units (ISBL vs. OSBL)
    4. Individual Equipment Nodes (Static, Rotating, Piping, E&I & Structural)
    5. Standardized 5-Lens Engineering & CAD Breakdown (Process Role, Design Codes & Safety, Multi-Discipline Interfaces, Layout & 3D CAD Detailing, EPC Software Map + Live Project Link from Engine A)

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
engine: Engine_A # or Engine_B
pillar: 1_OG_TOOLS # 1_OG_TOOLS | 2_TIER1_EPC | 3_PURE_DESIGN | 4_OG_BUSINESS_GEO | 5_PLANT_DISSECTION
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

Approved items generate a synchronized 4-format Content Pack in one structured LLM call (`01_knowledge_brief.md`, `02_linkedin_carousel.md`, `03_short_post_thread.md`, `04_video_script_60s.md`), alongside daily briefings in `cad-skill-engine/00_Daily_Digests/YYYY-MM-DD.md`.

---

## 4. Security Rule

- **Never hardcode API keys, tokens, or database credentials** in any script, config, prompt, or workflow.
- Always load secrets locally from `.env` via `python-dotenv` (`SUPABASE_URL`, `SUPABASE_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`) and from GitHub Repository Secrets in GitHub Actions.
- `.env` must always remain listed in `.gitignore`.

---

## 5. Git Sync Safety Rule

- Every GitHub Actions workflow that commits generated content or backups MUST run `git pull --rebase` before pushing to `cad-skill-engine/` (or the repository) to prevent conflicts with Obsidian Git Sync edits.
