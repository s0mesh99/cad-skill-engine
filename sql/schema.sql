-- CAD SKILL — Supabase PostgreSQL Schema (7 Normalized Tables)
-- Run this migration once in the Supabase Dashboard SQL Editor.
-- All tables enable Row Level Security (RLS) with NO public/anon policies so
-- only backend service_role / sb_secret_ keys can read or write data.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Shared trigger helper to keep updated_at current on row updates
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------------------
-- 1. sources: Engine A collection channels (RSS, Google News, YouTube, HTML)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    feed_url TEXT NOT NULL UNIQUE,
    pillar_id TEXT NOT NULL CHECK (
        pillar_id IN ('1_OG_TOOLS', '2_TIER1_EPC', '3_PURE_DESIGN', '4_OG_BUSINESS_GEO')
    ),
    region TEXT NOT NULL CHECK (
        region IN ('MIDDLE_EAST', 'ASIA_PACIFIC', 'AMERICAS', 'EUROPE_NORTH_SEA', 'AFRICA', 'GLOBAL')
    ),
    fetch_method TEXT NOT NULL CHECK (
        fetch_method IN ('rss', 'gnews', 'youtube', 'html', 'crawl4ai')
    ),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    last_fetched_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_sources_updated_at ON public.sources;
CREATE TRIGGER trg_sources_updated_at
    BEFORE UPDATE ON public.sources
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. raw_articles: Engine A ingested articles (clean Markdown only, never HTML)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.raw_articles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID REFERENCES public.sources(id) ON DELETE SET NULL,
    url_hash TEXT NOT NULL UNIQUE,
    canonical_url TEXT NOT NULL,
    title TEXT NOT NULL,
    published_at TIMESTAMPTZ,
    raw_markdown TEXT,
    triage_status TEXT NOT NULL DEFAULT 'new' CHECK (
        triage_status IN ('new', 'duplicate', 'rejected_regex', 'rejected_llm', 'approved_for_draft', 'drafted')
    ),
    pillar_id TEXT CHECK (
        pillar_id IN ('1_OG_TOOLS', '2_TIER1_EPC', '3_PURE_DESIGN', '4_OG_BUSINESS_GEO')
    ),
    project_region TEXT CHECK (
        project_region IN ('MIDDLE_EAST', 'ASIA_PACIFIC', 'AMERICAS', 'EUROPE_NORTH_SEA', 'AFRICA', 'GLOBAL')
    ),
    project_country TEXT,
    contractor_origin TEXT,
    relevance_score INTEGER CHECK (relevance_score BETWEEN 0 AND 10),
    triage_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_raw_articles_triage_status
    ON public.raw_articles (triage_status);
CREATE INDEX IF NOT EXISTS idx_raw_articles_published_at
    ON public.raw_articles (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_raw_articles_project_region
    ON public.raw_articles (project_region);

DROP TRIGGER IF EXISTS trg_raw_articles_updated_at ON public.raw_articles;
CREATE TRIGGER trg_raw_articles_updated_at
    BEFORE UPDATE ON public.raw_articles
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. companies: Tier-1 EPCs, Pure Design firms, NOCs/IOCs, Software Vendors
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.companies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK (
        category IN ('TIER1_EPC', 'PURE_DESIGN', 'OPERATOR_NOC_IOC', 'SOFTWARE_VENDOR')
    ),
    hq_country TEXT,
    primary_regions TEXT[] NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_companies_updated_at ON public.companies;
CREATE TRIGGER trg_companies_updated_at
    BEFORE UPDATE ON public.companies
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. tools: Core EPC, CAD, 3D Plant, Piping Stress, Simulation & E&I software
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.tools (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    legacy_names TEXT[] NOT NULL DEFAULT '{}',
    vendor TEXT NOT NULL,
    discipline TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_tools_updated_at ON public.tools;
CREATE TRIGGER trg_tools_updated_at
    BEFORE UPDATE ON public.tools
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. plant_taxonomy: Engine B 5-level Upstream/Midstream/Downstream hierarchy
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.plant_taxonomy (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT NOT NULL UNIQUE,
    parent_id UUID REFERENCES public.plant_taxonomy(id) ON DELETE CASCADE,
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
    segment TEXT NOT NULL CHECK (
        segment IN ('UPSTREAM', 'MIDSTREAM', 'DOWNSTREAM')
    ),
    node_name TEXT NOT NULL,
    governing_codes TEXT[] NOT NULL DEFAULT '{}',
    epc_tools TEXT[] NOT NULL DEFAULT '{}',
    sequence_order INTEGER NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'drafted', 'reviewed', 'published')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_plant_taxonomy_status_seq
    ON public.plant_taxonomy (status, sequence_order);

DROP TRIGGER IF EXISTS trg_plant_taxonomy_updated_at ON public.plant_taxonomy;
CREATE TRIGGER trg_plant_taxonomy_updated_at
    BEFORE UPDATE ON public.plant_taxonomy
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 6. entity_links: Shared Knowledge Bridge connecting Engines A & B
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.entity_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    article_id UUID REFERENCES public.raw_articles(id) ON DELETE CASCADE,
    company_id UUID REFERENCES public.companies(id) ON DELETE CASCADE,
    tool_id UUID REFERENCES public.tools(id) ON DELETE CASCADE,
    plant_taxonomy_id UUID REFERENCES public.plant_taxonomy(id) ON DELETE CASCADE,
    region TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_entity_links_article_id
    ON public.entity_links (article_id);
CREATE INDEX IF NOT EXISTS idx_entity_links_plant_taxonomy_id
    ON public.entity_links (plant_taxonomy_id);

DROP TRIGGER IF EXISTS trg_entity_links_updated_at ON public.entity_links;
CREATE TRIGGER trg_entity_links_updated_at
    BEFORE UPDATE ON public.entity_links
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 7. content_drafts: Generated 4-format Content Packs & Weekly Roundups
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.content_drafts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    engine TEXT NOT NULL CHECK (
        engine IN ('Engine_A', 'Engine_B', 'Weekly_Roundup')
    ),
    article_id UUID REFERENCES public.raw_articles(id) ON DELETE SET NULL,
    plant_taxonomy_id UUID REFERENCES public.plant_taxonomy(id) ON DELETE SET NULL,
    slug TEXT NOT NULL UNIQUE,
    pillar_id TEXT NOT NULL CHECK (
        pillar_id IN ('1_OG_TOOLS', '2_TIER1_EPC', '3_PURE_DESIGN', '4_OG_BUSINESS_GEO', '5_PLANT_DISSECTION')
    ),
    region TEXT NOT NULL CHECK (
        region IN ('MIDDLE_EAST', 'ASIA_PACIFIC', 'AMERICAS', 'EUROPE_NORTH_SEA', 'AFRICA', 'GLOBAL')
    ),
    vault_path TEXT NOT NULL,
    draft_json JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review' CHECK (
        status IN ('pending_review', 'editing', 'approved', 'published')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_content_drafts_updated_at ON public.content_drafts;
CREATE TRIGGER trg_content_drafts_updated_at
    BEFORE UPDATE ON public.content_drafts
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Row Level Security (RLS): Enabled on all 7 tables with NO public policies
-- ---------------------------------------------------------------------------
ALTER TABLE public.sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.raw_articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tools ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.plant_taxonomy ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.entity_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.content_drafts ENABLE ROW LEVEL SECURITY;
