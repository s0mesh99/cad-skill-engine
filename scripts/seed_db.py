"""Idempotent Supabase database seeder for CAD SKILL registries and plant taxonomy."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from supabase import Client

# Allow running both as `python scripts/seed_db.py` and `python -m scripts.seed_db`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.db import get_client  # noqa: E402

SOURCES_PATH = PROJECT_ROOT / "config" / "sources.json"
TAXONOMY_CSV_PATH = PROJECT_ROOT / "config" / "plant_taxonomy_seed.csv"

COMPANIES_SEED: list[dict[str, Any]] = [
    # Tier-1 EPC Contractors
    {"name": "Bechtel", "category": "TIER1_EPC", "hq_country": "USA", "primary_regions": ["AMERICAS", "MIDDLE_EAST", "ASIA_PACIFIC"]},
    {"name": "Fluor", "category": "TIER1_EPC", "hq_country": "USA", "primary_regions": ["AMERICAS", "MIDDLE_EAST", "EUROPE_NORTH_SEA"]},
    {"name": "Technip Energies", "category": "TIER1_EPC", "hq_country": "France", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "AMERICAS", "AFRICA"]},
    {"name": "Saipem", "category": "TIER1_EPC", "hq_country": "Italy", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "AFRICA", "AMERICAS"]},
    {"name": "McDermott", "category": "TIER1_EPC", "hq_country": "USA", "primary_regions": ["MIDDLE_EAST", "AMERICAS", "ASIA_PACIFIC"]},
    {"name": "L&T Energy Hydrocarbon", "category": "TIER1_EPC", "hq_country": "India", "primary_regions": ["MIDDLE_EAST", "ASIA_PACIFIC"]},
    {"name": "Samsung E&A", "category": "TIER1_EPC", "hq_country": "South Korea", "primary_regions": ["MIDDLE_EAST", "ASIA_PACIFIC", "AMERICAS"]},
    {"name": "JGC Holdings", "category": "TIER1_EPC", "hq_country": "Japan", "primary_regions": ["ASIA_PACIFIC", "MIDDLE_EAST", "AFRICA"]},
    {"name": "Chiyoda", "category": "TIER1_EPC", "hq_country": "Japan", "primary_regions": ["ASIA_PACIFIC", "MIDDLE_EAST", "AMERICAS"]},
    {"name": "Técnicas Reunidas", "category": "TIER1_EPC", "hq_country": "Spain", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "AMERICAS"]},
    {"name": "MAIRE / Tecnimont", "category": "TIER1_EPC", "hq_country": "Italy", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "ASIA_PACIFIC"]},
    {"name": "NMDC Energy", "category": "TIER1_EPC", "hq_country": "UAE", "primary_regions": ["MIDDLE_EAST", "ASIA_PACIFIC"]},
    {"name": "Petrofac", "category": "TIER1_EPC", "hq_country": "UK", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "AFRICA"]},
    {"name": "Toyo Engineering", "category": "TIER1_EPC", "hq_country": "Japan", "primary_regions": ["ASIA_PACIFIC", "AMERICAS"]},
    {"name": "Hyundai Engineering", "category": "TIER1_EPC", "hq_country": "South Korea", "primary_regions": ["MIDDLE_EAST", "ASIA_PACIFIC"]},
    # Pure Engineering & Design (FEED / PMC)
    {"name": "Worley", "category": "PURE_DESIGN", "hq_country": "Australia", "primary_regions": ["GLOBAL", "MIDDLE_EAST", "AMERICAS", "ASIA_PACIFIC"]},
    {"name": "Wood", "category": "PURE_DESIGN", "hq_country": "UK", "primary_regions": ["EUROPE_NORTH_SEA", "MIDDLE_EAST", "AMERICAS"]},
    {"name": "KBR", "category": "PURE_DESIGN", "hq_country": "USA", "primary_regions": ["AMERICAS", "MIDDLE_EAST", "ASIA_PACIFIC"]},
    {"name": "Kent", "category": "PURE_DESIGN", "hq_country": "UAE", "primary_regions": ["MIDDLE_EAST", "EUROPE_NORTH_SEA", "AMERICAS"]},
    {"name": "AtkinsRéalis", "category": "PURE_DESIGN", "hq_country": "Canada", "primary_regions": ["AMERICAS", "MIDDLE_EAST", "EUROPE_NORTH_SEA"]},
    {"name": "Jacobs", "category": "PURE_DESIGN", "hq_country": "USA", "primary_regions": ["AMERICAS", "EUROPE_NORTH_SEA", "MIDDLE_EAST"]},
    {"name": "Aker Solutions", "category": "PURE_DESIGN", "hq_country": "Norway", "primary_regions": ["EUROPE_NORTH_SEA", "AMERICAS", "AFRICA"]},
    {"name": "Engineers India Ltd (EIL)", "category": "PURE_DESIGN", "hq_country": "India", "primary_regions": ["ASIA_PACIFIC", "MIDDLE_EAST", "AFRICA"]},
    {"name": "L&T Technology Services (LTTS)", "category": "PURE_DESIGN", "hq_country": "India", "primary_regions": ["ASIA_PACIFIC", "AMERICAS", "EUROPE_NORTH_SEA"]},
    {"name": "QuEST Global", "category": "PURE_DESIGN", "hq_country": "Singapore", "primary_regions": ["ASIA_PACIFIC", "AMERICAS", "EUROPE_NORTH_SEA"]},
    # Major Operators (NOCs & IOCs)
    {"name": "Saudi Aramco", "category": "OPERATOR_NOC_IOC", "hq_country": "Saudi Arabia", "primary_regions": ["MIDDLE_EAST"]},
    {"name": "ADNOC", "category": "OPERATOR_NOC_IOC", "hq_country": "UAE", "primary_regions": ["MIDDLE_EAST"]},
    {"name": "QatarEnergy", "category": "OPERATOR_NOC_IOC", "hq_country": "Qatar", "primary_regions": ["MIDDLE_EAST", "AFRICA"]},
    {"name": "ONGC", "category": "OPERATOR_NOC_IOC", "hq_country": "India", "primary_regions": ["ASIA_PACIFIC"]},
    {"name": "IOCL", "category": "OPERATOR_NOC_IOC", "hq_country": "India", "primary_regions": ["ASIA_PACIFIC"]},
    {"name": "Petronas", "category": "OPERATOR_NOC_IOC", "hq_country": "Malaysia", "primary_regions": ["ASIA_PACIFIC", "AMERICAS", "AFRICA"]},
    {"name": "ExxonMobil", "category": "OPERATOR_NOC_IOC", "hq_country": "USA", "primary_regions": ["AMERICAS", "AFRICA", "ASIA_PACIFIC"]},
    {"name": "Chevron", "category": "OPERATOR_NOC_IOC", "hq_country": "USA", "primary_regions": ["AMERICAS", "ASIA_PACIFIC", "AFRICA"]},
    {"name": "Equinor", "category": "OPERATOR_NOC_IOC", "hq_country": "Norway", "primary_regions": ["EUROPE_NORTH_SEA", "AMERICAS"]},
    {"name": "TotalEnergies", "category": "OPERATOR_NOC_IOC", "hq_country": "France", "primary_regions": ["AFRICA", "MIDDLE_EAST", "EUROPE_NORTH_SEA", "AMERICAS"]},
    # Core CAD / EPC / Simulation Software Vendors
    {"name": "Octave (Hexagon PPM)", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
    {"name": "AVEVA", "category": "SOFTWARE_VENDOR", "hq_country": "UK", "primary_regions": ["GLOBAL"]},
    {"name": "Autodesk", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
    {"name": "Bentley Systems", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
    {"name": "AspenTech", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
    {"name": "SLB", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
    {"name": "DNV", "category": "SOFTWARE_VENDOR", "hq_country": "Norway", "primary_regions": ["GLOBAL", "EUROPE_NORTH_SEA"]},
    {"name": "Ansys", "category": "SOFTWARE_VENDOR", "hq_country": "USA", "primary_regions": ["GLOBAL"]},
]

TOOLS_SEED: list[dict[str, Any]] = [
    {"name": "Octave Forte 3D", "legacy_names": ["Intergraph Smart 3D", "SP3D", "SmartPlant 3D"], "vendor": "Octave (Hexagon PPM)", "discipline": "3D Plant Design"},
    {"name": "Octave Facets", "legacy_names": ["Smart P&ID", "SPPID", "SmartPlant Instrumentation", "SPI", "SEL"], "vendor": "Octave (Hexagon PPM)", "discipline": "P&ID & Instrumentation"},
    {"name": "Octave Forte 3DWorx", "legacy_names": ["CADWorx Plant Professional", "CADWorx"], "vendor": "Octave (Hexagon PPM)", "discipline": "3D Plant Design"},
    {"name": "AVEVA E3D", "legacy_names": ["AVEVA Everything3D", "PDMS"], "vendor": "AVEVA", "discipline": "3D Plant Design"},
    {"name": "AVEVA AIM", "legacy_names": ["AVEVA Asset Information Management", "AVEVA NET"], "vendor": "AVEVA", "discipline": "Digital Twin & Handover"},
    {"name": "AutoCAD", "legacy_names": ["AutoCAD Plant 3D", "AutoCAD P&ID"], "vendor": "Autodesk", "discipline": "2D/3D CAD & Drafting"},
    {"name": "Navisworks", "legacy_names": ["Autodesk Navisworks Manage"], "vendor": "Autodesk", "discipline": "3D Model Review & Clash Detection"},
    {"name": "Revit", "legacy_names": ["Autodesk Revit"], "vendor": "Autodesk", "discipline": "BIM & Buildings"},
    {"name": "Civil 3D", "legacy_names": ["Autodesk Civil 3D"], "vendor": "Autodesk", "discipline": "Civil & Pipeline Grading"},
    {"name": "OpenPlant", "legacy_names": ["Bentley OpenPlant Modeler", "OpenPlant PID"], "vendor": "Bentley Systems", "discipline": "3D Plant Design & P&ID"},
    {"name": "MicroStation", "legacy_names": ["Bentley MicroStation"], "vendor": "Bentley Systems", "discipline": "2D/3D CAD"},
    {"name": "Siemens COMOS", "legacy_names": ["COMOS"], "vendor": "Siemens", "discipline": "Integrated Plant Engineering"},
    {"name": "Octave Aspect Pipe Stress", "legacy_names": ["CAESAR II", "Hexagon CAESAR II"], "vendor": "Octave (Hexagon PPM)", "discipline": "Piping Stress"},
    {"name": "AFT Fathom", "legacy_names": ["Applied Flow Technology Fathom"], "vendor": "AFT", "discipline": "Piping Hydraulics"},
    {"name": "PIPENET", "legacy_names": ["Sunrise PIPENET"], "vendor": "Sunrise Systems", "discipline": "Firewater & Surge Hydraulics"},
    {"name": "PV Elite", "legacy_names": ["Octave Aspect Pressure Vessel", "Intergraph PV Elite"], "vendor": "Octave (Hexagon PPM)", "discipline": "Static Equipment"},
    {"name": "COMPRESS", "legacy_names": ["Codeware COMPRESS"], "vendor": "Codeware", "discipline": "Static Equipment"},
    {"name": "HTRI", "legacy_names": ["HTRI Xchanger Suite"], "vendor": "HTRI", "discipline": "Thermal & Heat Exchanger Design"},
    {"name": "Aspen HYSYS", "legacy_names": ["HYSYS"], "vendor": "AspenTech", "discipline": "Process Simulation"},
    {"name": "UniSim Design", "legacy_names": ["Honeywell UniSim"], "vendor": "Honeywell", "discipline": "Process Simulation"},
    {"name": "ProMax", "legacy_names": ["BR&E ProMax"], "vendor": "Bryan Research & Engineering", "discipline": "Gas Treating Simulation"},
    {"name": "OLGA", "legacy_names": ["SLB OLGA"], "vendor": "SLB", "discipline": "Multiphase Flow Assurance"},
    {"name": "PIPESIM", "legacy_names": ["SLB PIPESIM"], "vendor": "SLB", "discipline": "Steady-State Flow Assurance"},
    {"name": "STAAD.Pro", "legacy_names": ["Bentley STAAD.Pro"], "vendor": "Bentley Systems", "discipline": "Civil & Structural"},
    {"name": "SACS", "legacy_names": ["Bentley SACS"], "vendor": "Bentley Systems", "discipline": "Offshore Structural"},
    {"name": "Tekla Structures", "legacy_names": ["Trimble Tekla Structures"], "vendor": "Trimble", "discipline": "Structural Detailing"},
    {"name": "OrcaFlex", "legacy_names": ["Orcina OrcaFlex"], "vendor": "Orcina", "discipline": "Offshore Risers & Mooring"},
    {"name": "ETAP", "legacy_names": ["ETAP Electrical Digital Twin"], "vendor": "ETAP", "discipline": "Electrical Power Systems"},
    {"name": "DNV Phast/Safeti", "legacy_names": ["Phast", "Safeti"], "vendor": "DNV", "discipline": "Process Safety & Dispersion"},
    {"name": "Ansys Fluent", "legacy_names": ["Fluent", "Ansys Mechanical"], "vendor": "Ansys", "discipline": "CFD & FEA Simulation"},
]


def _split_pipe_list(raw_value: str) -> list[str]:
    """Split a pipe-delimited CSV field into stripped non-empty tokens."""
    return [item.strip() for item in raw_value.split("|") if item.strip()]


def load_and_validate_taxonomy(csv_path: Path = TAXONOMY_CSV_PATH) -> list[dict[str, Any]]:
    """Load plant_taxonomy_seed.csv and validate parent links, levels, and uniqueness."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    seen_slugs: set[str] = set()
    seen_seq: set[int] = set()
    slug_to_level: dict[str, int] = {}
    parsed: list[dict[str, Any]] = []

    for row in rows:
        slug = row["slug"].strip()
        parent_slug = row["parent_slug"].strip()
        level = int(row["level"])
        segment = row["segment"].strip()
        seq = int(row["sequence_order"])

        if not slug:
            raise ValueError("Found plant_taxonomy row with empty slug.")
        if slug in seen_slugs:
            raise ValueError(f"Duplicate slug in plant_taxonomy_seed.csv: {slug}")
        if seq in seen_seq:
            raise ValueError(f"Duplicate sequence_order in plant_taxonomy_seed.csv: {seq}")
        if level < 1 or level > 5:
            raise ValueError(f"Invalid level {level} for slug {slug}.")
        if segment not in {"UPSTREAM", "MIDSTREAM", "DOWNSTREAM"}:
            raise ValueError(f"Invalid segment {segment} for slug {slug}.")

        seen_slugs.add(slug)
        seen_seq.add(seq)
        slug_to_level[slug] = level

        parsed.append(
            {
                "slug": slug,
                "parent_slug": parent_slug or None,
                "level": level,
                "segment": segment,
                "node_name": row["node_name"].strip(),
                "governing_codes": _split_pipe_list(row["governing_codes"]),
                "epc_tools": _split_pipe_list(row["epc_tools"]),
                "sequence_order": seq,
            }
        )

    for item in parsed:
        parent_slug = item["parent_slug"]
        if item["level"] == 1 and parent_slug is not None:
            raise ValueError(f"Level 1 node '{item['slug']}' must not have a parent_slug.")
        if item["level"] > 1:
            if not parent_slug or parent_slug not in slug_to_level:
                raise ValueError(
                    f"Broken parent_slug '{parent_slug}' on node '{item['slug']}'."
                )
            if slug_to_level[parent_slug] != item["level"] - 1:
                raise ValueError(
                    f"Parent '{parent_slug}' (level {slug_to_level[parent_slug]}) "
                    f"does not match child '{item['slug']}' (level {item['level']})."
                )

    return parsed


def seed_sources(client: Client) -> int:
    """Upsert Engine A sources from config/sources.json and deactivate removed feeds."""
    with SOURCES_PATH.open("r", encoding="utf-8") as handle:
        sources = json.load(handle)

    response = client.table("sources").upsert(sources, on_conflict="feed_url").execute()

    active_urls = {src["feed_url"] for src in sources}
    existing = client.table("sources").select("id, feed_url, active").execute().data or []
    stale_ids = [
        row["id"]
        for row in existing
        if row.get("active") and row.get("feed_url") not in active_urls
    ]
    if stale_ids:
        client.table("sources").update({"active": False}).in_("id", stale_ids).execute()
        print(f"[INFO] Deactivated {len(stale_ids)} stale source(s) no longer in config/sources.json.")

    return len(response.data or sources)


def seed_companies(client: Client) -> int:
    """Upsert starter companies registry on unique name."""
    response = client.table("companies").upsert(COMPANIES_SEED, on_conflict="name").execute()
    return len(response.data or COMPANIES_SEED)


def seed_tools(client: Client) -> int:
    """Upsert starter CAD/EPC tools registry on unique name."""
    response = client.table("tools").upsert(TOOLS_SEED, on_conflict="name").execute()
    return len(response.data or TOOLS_SEED)


def seed_plant_taxonomy(client: Client) -> int:
    """Upsert plant_taxonomy level-by-level (1 -> 2 -> 3 -> 4), resolving parent_id UUIDs."""
    rows = load_and_validate_taxonomy()

    # Guard against UNIQUE(sequence_order) collisions when re-sequencing existing nodes
    existing_rows = (
        client.table("plant_taxonomy")
        .select(
            "slug, parent_id, level, segment, node_name, "
            "governing_codes, epc_tools, sequence_order"
        )
        .execute()
        .data
        or []
    )
    target_seq_by_slug = {item["slug"]: item["sequence_order"] for item in rows}
    target_seqs = set(target_seq_by_slug.values())
    has_conflict = any(
        (
            r.get("sequence_order") in target_seqs
            and target_seq_by_slug.get(r.get("slug", "")) != r.get("sequence_order")
        )
        for r in existing_rows
    )
    if has_conflict:
        shift_payload = [
            {
                "slug": r["slug"],
                "parent_id": r.get("parent_id"),
                "level": r["level"],
                "segment": r["segment"],
                "node_name": r["node_name"],
                "governing_codes": r.get("governing_codes") or [],
                "epc_tools": r.get("epc_tools") or [],
                "sequence_order": (
                    int(r["sequence_order"]) + 100_000
                    if int(r["sequence_order"]) < 100_000
                    else int(r["sequence_order"])
                ),
            }
            for r in existing_rows
        ]
        client.table("plant_taxonomy").upsert(shift_payload, on_conflict="slug").execute()
        print(
            f"[INFO] Temporarily shifted {len(shift_payload)} existing plant_taxonomy "
            "sequence_order values by +100000 to avoid UNIQUE collisions."
        )

    slug_to_id: dict[str, str] = {}
    total_seeded = 0

    for level in sorted({item["level"] for item in rows}):
        level_rows = [item for item in rows if item["level"] == level]
        payload: list[dict[str, Any]] = []
        for item in level_rows:
            parent_slug = item["parent_slug"]
            parent_id = slug_to_id.get(parent_slug) if parent_slug else None
            if parent_slug and not parent_id:
                raise RuntimeError(
                    f"Failed to resolve parent_id UUID for parent_slug '{parent_slug}'."
                )
            # Omit "status" so new rows use DB DEFAULT 'queued' and existing rows keep their status
            payload.append(
                {
                    "slug": item["slug"],
                    "parent_id": parent_id,
                    "level": item["level"],
                    "segment": item["segment"],
                    "node_name": item["node_name"],
                    "governing_codes": item["governing_codes"],
                    "epc_tools": item["epc_tools"],
                    "sequence_order": item["sequence_order"],
                }
            )

        response = client.table("plant_taxonomy").upsert(payload, on_conflict="slug").execute()
        upserted = response.data or []
        if upserted:
            for record in upserted:
                slug_to_id[record["slug"]] = record["id"]
        else:
            # Fallback lookup if representation is omitted
            slugs = [row["slug"] for row in payload]
            fetched = (
                client.table("plant_taxonomy")
                .select("id, slug")
                .in_("slug", slugs)
                .execute()
            )
            for record in fetched.data or []:
                slug_to_id[record["slug"]] = record["id"]

        total_seeded += len(payload)

    return total_seeded


def main() -> int:
    """Run all idempotent database seeds and print a summary table."""
    try:
        client = get_client()
        summary = {
            "sources": seed_sources(client),
            "companies": seed_companies(client),
            "tools": seed_tools(client),
            "plant_taxonomy": seed_plant_taxonomy(client),
        }
    except Exception as exc:
        print(f"[ERROR] Database seeding failed: {exc}", file=sys.stderr)
        return 1

    print("[OK] CAD SKILL database seeding completed:")
    print("-" * 34)
    for table, count in summary.items():
        print(f"{table:<22} {count:>10}")
    print("-" * 34)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
