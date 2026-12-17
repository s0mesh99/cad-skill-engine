"""Engine A multi-channel collector for CAD SKILL (RSS, YouTube XML, Google News, HTML)."""

from __future__ import annotations

import argparse
import calendar
import hashlib
import importlib.util
import json
import re
import sys
import time
import warnings
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
import requests
import trafilatura
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.db import get_active_sources, mark_source_fetched, upsert_raw_article  # noqa: E402

SOURCES_CONFIG_PATH = PROJECT_ROOT / "config" / "sources.json"

DEFAULT_TIMEOUT = 15
REDIRECT_TIMEOUT = 5
MIN_MARKDOWN_CHARS = 60
MAX_MARKDOWN_CHARS = 12_000
TRUNCATION_MARKER = "\n\n...[truncated]"

TRACKING_PARAMS_EXACT = {"fbclid", "gclid", "ref", "mc_cid", "mc_eid"}

NON_ARTICLE_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp",
    ".mp4", ".mp3", ".zip", ".tar", ".gz", ".css", ".js", ".xml", ".ico",
)
SKIP_PATH_FRAGMENTS = (
    "/login", "/signin", "/sign-in", "/signup", "/register", "/account",
    "/privacy", "/terms", "/cookie", "/cookies", "/legal", "/contact",
    "/careers", "/jobs", "/tag/", "/tags/", "/category/", "/categories/",
    "/author/", "/page/", "/search", "/wp-login", "/feed",
)
HTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9:-]*(?:\s+[^>]*)?>")


def build_session() -> requests.Session:
    """Create a shared requests session with browser-like headers."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )
    return session


def normalize_url(raw_url: str) -> str:
    """Canonicalize URL by normalizing case, stripping tracking params, fragments, and trailing slash."""
    raw = (raw_url or "").strip()
    if not raw:
        return ""

    parts = urlsplit(raw)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if (scheme == "http" and netloc.endswith(":80")) or (
        scheme == "https" and netloc.endswith(":443")
    ):
        netloc = netloc.rsplit(":", 1)[0]

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS_EXACT
    ]
    query = urlencode(filtered_query, doseq=True)
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, query, ""))


def compute_url_hash(canonical_url: str) -> str:
    """Return SHA-256 hex digest of a canonical URL."""
    return hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()


def strip_html_to_text(raw_html: str) -> str:
    """Convert HTML snippets into clean plain text with zero residual HTML tags."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    # Defense-in-depth removal for any literal angle-bracket HTML remnants
    text = HTML_TAG_RE.sub("", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def cap_markdown(text: str, max_chars: int = MAX_MARKDOWN_CHARS) -> str:
    """Cap Markdown length cleanly at a paragraph boundary to protect DB storage."""
    cleaned = HTML_TAG_RE.sub("", (text or "")).strip()
    if len(cleaned) <= max_chars:
        return cleaned

    budget = max_chars - len(TRUNCATION_MARKER)
    window = cleaned[:budget]
    para_break = window.rfind("\n\n")
    if para_break >= int(budget * 0.5):
        cut = window[:para_break].rstrip()
    else:
        space_break = window.rfind(" ")
        cut = window[:space_break].rstrip() if space_break > 0 else window.rstrip()
    return f"{cut}{TRUNCATION_MARKER}"


def parse_entry_datetime(entry: Any) -> datetime | None:
    """Extract a timezone-aware UTC datetime from a feedparser entry if available."""
    for key in ("published_parsed", "updated_parsed"):
        struct_val = entry.get(key)
        if struct_val:
            try:
                return datetime.fromtimestamp(calendar.timegm(struct_val), tz=timezone.utc)
            except (OverflowError, TypeError, ValueError):
                pass

    for key in ("published", "updated"):
        raw_date = entry.get(key)
        if raw_date:
            try:
                dt = parsedate_to_datetime(raw_date)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (TypeError, ValueError):
                pass
            try:
                dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except ValueError:
                pass
    return None


def is_within_max_age(published_dt: datetime | None, max_age_days: int) -> bool:
    """Return True if item has no date or falls within the max_age_days cutoff."""
    if published_dt is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    return published_dt >= cutoff


def extract_markdown_from_url(session: requests.Session, url: str) -> str | None:
    """Fetch a webpage and extract clean Markdown via trafilatura."""
    try:
        resp = session.get(url, timeout=DEFAULT_TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException:
        return None

    content_type = resp.headers.get("Content-Type", "").lower()
    if content_type and "html" not in content_type and "xml" not in content_type:
        return None

    extracted = trafilatura.extract(
        resp.text,
        url=resp.url,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
    )
    if not extracted:
        return None
    return HTML_TAG_RE.sub("", extracted).strip()


def _entry_summary_html(entry: Any) -> str:
    """Return best available HTML/text summary from a feedparser entry."""
    content_list = entry.get("content")
    if isinstance(content_list, list) and content_list:
        val = content_list[0].get("value")
        if val:
            return str(val)
    return str(entry.get("summary") or entry.get("description") or "")


def _build_record(
    source: dict[str, Any],
    canonical_url: str,
    title: str,
    published_dt: datetime | None,
    raw_markdown: str,
) -> dict[str, Any] | None:
    """Validate thresholds and build a raw_articles DB record."""
    clean_title = strip_html_to_text(title).replace("\n", " ").strip()
    clean_md = cap_markdown(raw_markdown)
    if not clean_title or len(clean_md) < MIN_MARKDOWN_CHARS:
        return None

    return {
        "source_id": source.get("id"),
        "url_hash": compute_url_hash(canonical_url),
        "canonical_url": canonical_url,
        "title": clean_title,
        "published_at": published_dt.isoformat() if published_dt else None,
        "raw_markdown": clean_md,
        "triage_status": "new",
        "pillar_id": source["pillar_id"],
        "project_region": source["region"],
    }


def collect_rss(
    session: requests.Session,
    source: dict[str, Any],
    max_per_source: int,
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Collect articles from a standard RSS/Atom feed with trafilatura + summary fallback."""
    resp = session.get(source["feed_url"], timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    records: list[dict[str, Any]] = []
    for entry in feed.entries[:40]:
        if len(records) >= max_per_source:
            break
        published_dt = parse_entry_datetime(entry)
        if not is_within_max_age(published_dt, max_age_days):
            continue

        canonical_url = normalize_url(entry.get("link", ""))
        if not canonical_url:
            continue

        title = str(entry.get("title") or "").strip()
        markdown = extract_markdown_from_url(session, canonical_url)
        if not markdown or len(markdown) < MIN_MARKDOWN_CHARS:
            fallback_text = strip_html_to_text(_entry_summary_html(entry))
            if fallback_text:
                markdown = f"# {strip_html_to_text(title)}\n\n{fallback_text}"

        record = _build_record(source, canonical_url, title, published_dt, markdown or "")
        if record:
            records.append(record)
    return records


def collect_youtube(
    session: requests.Session,
    source: dict[str, Any],
    max_per_source: int,
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Collect video metadata and clean Markdown descriptions from YouTube XML feeds."""
    resp = session.get(source["feed_url"], timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)
    channel_name = strip_html_to_text(str(feed.feed.get("title") or source["name"]))

    records: list[dict[str, Any]] = []
    for entry in feed.entries[:40]:
        if len(records) >= max_per_source:
            break
        published_dt = parse_entry_datetime(entry)
        if not is_within_max_age(published_dt, max_age_days):
            continue

        canonical_url = normalize_url(entry.get("link", ""))
        title = strip_html_to_text(str(entry.get("title") or "")).replace("\n", " ").strip()
        if not canonical_url or not title:
            continue

        author = strip_html_to_text(str(entry.get("author") or channel_name))
        description = strip_html_to_text(
            str(entry.get("media_description") or _entry_summary_html(entry))
        )
        pub_str = published_dt.strftime("%Y-%m-%d") if published_dt else "Unknown"
        markdown = (
            f"# {title}\n\n"
            f"- **Channel:** {author}\n"
            f"- **Published:** {pub_str}\n\n"
            f"{description}"
        ).strip()

        record = _build_record(source, canonical_url, title, published_dt, markdown)
        if record:
            records.append(record)
    return records


def _resolve_gnews_redirect(session: requests.Session, url: str) -> str:
    """Attempt a quick 5s redirect probe for Google News wrapper URLs."""
    try:
        with session.get(url, timeout=REDIRECT_TIMEOUT, allow_redirects=True, stream=True) as resp:
            resolved = normalize_url(resp.url)
            resolved_host = urlsplit(resolved).netloc
            if resolved and "news.google.com" not in resolved_host:
                return resolved
    except requests.RequestException:
        pass
    return normalize_url(url)


def collect_gnews(
    session: requests.Session,
    source: dict[str, Any],
    max_per_source: int,
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Collect leads from Google News RSS with redirect resolution and clean fallback."""
    resp = session.get(source["feed_url"], timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    records: list[dict[str, Any]] = []
    for entry in feed.entries[:40]:
        if len(records) >= max_per_source:
            break
        published_dt = parse_entry_datetime(entry)
        if not is_within_max_age(published_dt, max_age_days):
            continue

        raw_link = str(entry.get("link") or "").strip()
        if not raw_link:
            continue

        target_url = _resolve_gnews_redirect(session, raw_link)
        target_host = urlsplit(target_url).netloc
        title = strip_html_to_text(str(entry.get("title") or "")).replace("\n", " ").strip()

        markdown: str | None = None
        if "news.google.com" not in target_host:
            markdown = extract_markdown_from_url(session, target_url)

        if not markdown or len(markdown) < MIN_MARKDOWN_CHARS:
            publisher = ""
            src_meta = entry.get("source")
            if isinstance(src_meta, dict):
                publisher = strip_html_to_text(str(src_meta.get("title") or ""))
            summary_text = strip_html_to_text(_entry_summary_html(entry))
            pub_str = published_dt.strftime("%Y-%m-%d") if published_dt else "Unknown"
            lines = [f"# {title}", ""]
            lines.append(f"- **Publisher:** {publisher or 'Google News Aggregator'}")
            lines.append(f"- **Published:** {pub_str}")
            lines.append(f"- **Source Feed:** {source['name']}")
            if summary_text and summary_text != title:
                lines.append(f"\n{summary_text}")
            markdown = "\n".join(lines)

        record = _build_record(source, target_url, title, published_dt, markdown)
        if record:
            records.append(record)
    return records


def _is_candidate_article_link(listing_url: str, candidate_url: str) -> bool:
    """Filter candidate links on HTML newsroom pages to same-domain article URLs."""
    listing_parts = urlsplit(listing_url)
    cand_parts = urlsplit(candidate_url)

    if cand_parts.scheme not in {"http", "https"}:
        return False
    if cand_parts.netloc != listing_parts.netloc:
        return False

    path_lower = cand_parts.path.lower()
    if not path_lower or cand_parts.path == listing_parts.path.rstrip("/"):
        return False
    if any(path_lower.endswith(ext) for ext in NON_ARTICLE_EXTENSIONS):
        return False
    if any(frag in path_lower for frag in SKIP_PATH_FRAGMENTS):
        return False

    segments = [seg for seg in cand_parts.path.split("/") if seg]
    return len(segments) >= 2


def _extract_html_title_and_date(html_text: str, fallback_title: str) -> tuple[str, datetime | None]:
    """Extract clean article title and optional published timestamp from HTML metadata."""
    soup = BeautifulSoup(html_text, "html.parser")
    title = ""
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = str(og_title["content"])
    elif soup.find("h1"):
        title = soup.find("h1").get_text(" ", strip=True)
    elif soup.title:
        title = soup.title.get_text(" ", strip=True)
    else:
        title = fallback_title

    pub_dt: datetime | None = None
    for attr_name, attr_val in (
        ("property", "article:published_time"),
        ("name", "pubdate"),
        ("name", "publish-date"),
        ("name", "date"),
    ):
        meta = soup.find("meta", attrs={attr_name: attr_val})
        if meta and meta.get("content"):
            try:
                dt = datetime.fromisoformat(str(meta["content"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                pub_dt = dt.astimezone(timezone.utc)
                break
            except ValueError:
                pass

    return strip_html_to_text(title).replace("\n", " ").strip(), pub_dt


def collect_html(
    session: requests.Session,
    source: dict[str, Any],
    max_per_source: int,
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Collect press releases / articles from static HTML newsroom listing pages."""
    listing_url = normalize_url(source["feed_url"])
    resp = session.get(listing_url, timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    for chrome in soup(["nav", "footer", "header"]):
        chrome.decompose()

    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        resolved = normalize_url(urljoin(resp.url, href))
        if not resolved or resolved in seen_urls:
            continue
        if not _is_candidate_article_link(listing_url, resolved):
            continue
        seen_urls.add(resolved)
        link_text = anchor.get_text(" ", strip=True)
        candidates.append((resolved, link_text))
        if len(candidates) >= max_per_source * 2:
            break

    records: list[dict[str, Any]] = []
    for cand_url, link_text in candidates:
        if len(records) >= max_per_source:
            break
        try:
            page_resp = session.get(cand_url, timeout=DEFAULT_TIMEOUT)
            page_resp.raise_for_status()
        except requests.RequestException:
            continue

        title, pub_dt = _extract_html_title_and_date(page_resp.text, link_text)
        if not is_within_max_age(pub_dt, max_age_days):
            continue

        markdown = trafilatura.extract(
            page_resp.text,
            url=page_resp.url,
            output_format="markdown",
            include_comments=False,
            include_tables=True,
        )
        if not markdown:
            continue

        record = _build_record(source, cand_url, title, pub_dt, markdown)
        if record:
            records.append(record)

    return records


def collect_source(
    session: requests.Session,
    source: dict[str, Any],
    max_per_source: int,
    max_age_days: int,
) -> tuple[list[dict[str, Any]], bool]:
    """Dispatch a single source to its fetch_method handler. Returns (records, skipped)."""
    method = source.get("fetch_method", "").lower()
    if method == "rss":
        return collect_rss(session, source, max_per_source, max_age_days), False
    if method == "youtube":
        return collect_youtube(session, source, max_per_source, max_age_days), False
    if method == "gnews":
        return collect_gnews(session, source, max_per_source, max_age_days), False
    if method == "html":
        return collect_html(session, source, max_per_source, max_age_days), False
    if method == "crawl4ai":
        if importlib.util.find_spec("crawl4ai") is None:
            print(f"[SKIP] crawl4ai not installed — skipping '{source['name']}'")
            return [], True
        print(f"[SKIP] crawl4ai handler not yet enabled — skipping '{source['name']}'")
        return [], True

    raise ValueError(f"Unsupported fetch_method '{method}' for source '{source.get('name')}'")


def load_sources(dry_run: bool, limit_sources: int | None) -> list[dict[str, Any]]:
    """Load active sources from Supabase, with config/sources.json fallback only in --dry-run."""
    try:
        sources = get_active_sources()
        if not sources and dry_run and SOURCES_CONFIG_PATH.exists():
            print("[WARN] Supabase sources table is empty; loading config/sources.json for --dry-run.")
            with SOURCES_CONFIG_PATH.open("r", encoding="utf-8") as handle:
                sources = [s for s in json.load(handle) if s.get("active", True)]
    except Exception as exc:
        if not dry_run or not SOURCES_CONFIG_PATH.exists():
            raise
        print(f"[WARN] Supabase unreachable in --dry-run ({exc}); using config/sources.json.")
        with SOURCES_CONFIG_PATH.open("r", encoding="utf-8") as handle:
            sources = [s for s in json.load(handle) if s.get("active", True)]

    if limit_sources is not None and limit_sources > 0:
        return sources[:limit_sources]
    return sources


def run_health_check(session: requests.Session, sources: list[dict[str, Any]]) -> int:
    """Probe every active source without writing to Supabase and print a status table."""
    print(f"\nHealth Check ({len(sources)} active sources):")
    print("-" * 96)
    print(f"{'STATUS':<8} {'METHOD':<9} {'ITEMS':>5}  {'HTTP':<6} {'SOURCE'}")
    print("-" * 96)

    error_count = 0
    for source in sources:
        name = source.get("name", "unknown")
        method = source.get("fetch_method", "").lower()
        url = source.get("feed_url", "")

        if method == "crawl4ai" and importlib.util.find_spec("crawl4ai") is None:
            print(f"{'SKIP':<8} {method:<9} {0:>5}  {'-':<6} {name} (crawl4ai not installed)")
            continue

        try:
            if method == "gnews":
                time.sleep(1.0)
            resp = session.get(url, timeout=DEFAULT_TIMEOUT)
            code = str(resp.status_code)
            if resp.status_code >= 400:
                error_count += 1
                print(f"{'ERROR':<8} {method:<9} {0:>5}  {code:<6} {name} ({resp.reason})")
                continue

            if method in {"rss", "youtube", "gnews"}:
                count = len(feedparser.parse(resp.content).entries)
            elif method == "html":
                soup = BeautifulSoup(resp.text, "html.parser")
                listing = normalize_url(url)
                count = sum(
                    1
                    for a in soup.find_all("a", href=True)
                    if _is_candidate_article_link(listing, normalize_url(urljoin(resp.url, a["href"])))
                )
            else:
                count = 0

            status = "OK" if count > 0 else "EMPTY"
            print(f"{status:<8} {method:<9} {count:>5}  {code:<6} {name}")
        except Exception as exc:
            error_count += 1
            print(f"{'ERROR':<8} {method:<9} {0:>5}  {'ERR':<6} {name} ({exc})")

    print("-" * 96)
    return 1 if error_count == len(sources) and sources else 0


def run_collection(
    dry_run: bool,
    limit_sources: int | None,
    max_per_source: int,
    max_age_days: int,
) -> int:
    """Execute Engine A collection across active sources and report summary metrics."""
    session = build_session()
    sources = load_sources(dry_run=dry_run, limit_sources=limit_sources)

    metrics = {
        "sources_processed": 0,
        "sources_ok": 0,
        "sources_failed": 0,
        "candidates_found": 0,
        "new_inserted": 0,
        "duplicates_skipped": 0,
    }

    for source in sources:
        metrics["sources_processed"] += 1
        name = source.get("name", "unknown")
        try:
            records, skipped = collect_source(
                session=session,
                source=source,
                max_per_source=max_per_source,
                max_age_days=max_age_days,
            )
            if skipped:
                continue

            metrics["sources_ok"] += 1
            metrics["candidates_found"] += len(records)

            if dry_run:
                print(f"\n[DRY-RUN] {name} ({source.get('fetch_method')} | {len(records)} items)")
                for rec in records:
                    snippet = rec["raw_markdown"][:160].replace("\n", " ")
                    print(
                        f"  - Title: {rec['title']}\n"
                        f"    URL:   {rec['canonical_url']}\n"
                        f"    Chars: {len(rec['raw_markdown'])} | Pillar: {rec['pillar_id']} | Region: {rec['project_region']}\n"
                        f"    Text:  {snippet}..."
                    )
            else:
                for rec in records:
                    if upsert_raw_article(rec):
                        metrics["new_inserted"] += 1
                    else:
                        metrics["duplicates_skipped"] += 1
                if source.get("id"):
                    mark_source_fetched(str(source["id"]))
                print(f"[OK] {name}: {len(records)} candidates processed")
        except Exception as exc:
            metrics["sources_failed"] += 1
            print(f"[ERROR] {name}: {exc}", file=sys.stderr)

    print("\nCollection Summary:")
    print("-" * 34)
    for key, val in metrics.items():
        print(f"{key:<22} {val:>10}")
    print("-" * 34)
    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for Engine A collection."""
    parser = argparse.ArgumentParser(description="CAD SKILL Engine A Data Collector")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Collect and print sample titles/char lengths without writing to Supabase.",
    )
    parser.add_argument(
        "--health-check",
        action="store_true",
        help="Test every active source and print status table without inserting articles.",
    )
    parser.add_argument(
        "--limit-sources",
        type=int,
        default=None,
        help="Process only the first N active sources.",
    )
    parser.add_argument(
        "--max-per-source",
        type=int,
        default=8,
        help="Maximum candidate items to collect per source (default: 8).",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=14,
        help="Skip items older than N days when publish date is known (default: 14).",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entrypoint for Engine A collector."""
    args = parse_args()
    if args.health_check:
        session = build_session()
        sources = load_sources(dry_run=False, limit_sources=args.limit_sources)
        return run_health_check(session, sources)

    return run_collection(
        dry_run=args.dry_run,
        limit_sources=args.limit_sources,
        max_per_source=args.max_per_source,
        max_age_days=args.max_age_days,
    )


if __name__ == "__main__":
    raise SystemExit(main())
