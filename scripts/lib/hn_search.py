"""Hacker News search via Algolia API for saas-radar skill."""

import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from . import http


HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"

# Multiple query angles per depth
DEPTH_QUERIES = {
    "quick": 1,
    "default": 2,
    "deep": 3,
}

# Per-query result limit
RESULTS_PER_QUERY = 30


def _log(msg: str):
    """Log to stderr."""
    sys.stderr.write(f"[HN] {msg}\n")
    sys.stderr.flush()


def _build_queries(topic: str) -> List[str]:
    """Build search queries for the topic.

    Returns queries in priority order (most targeted first).
    """
    return [
        f'{topic} (saas OR "micro-saas" OR tool OR software)',
        f'"wish there was" OR "someone build" OR "looking for" {topic}',
        f'"Show HN" {topic}',
    ]


def _classify_signal(title: str, story_text: str = "") -> str:
    """Classify HN post signal type from title and text.

    Returns: problem|wish|building|feature_gap|workflow
    """
    title_lower = title.lower()
    text_lower = (story_text or "").lower()
    combined = title_lower + " " + text_lower

    if title_lower.startswith("show hn"):
        return "building"

    if any(w in combined for w in ["wish there was", "looking for", "i need", "does anyone know"]):
        return "wish"

    if any(w in combined for w in ["alternative to", "vs ", "versus", "compared to", "better than"]):
        return "feature_gap"

    if any(w in combined for w in ["automate", "automation", "manual process", "workflow", "repetitive"]):
        return "workflow"

    if any(w in combined for w in ["problem", "pain", "frustrat", "struggle", "annoy"]):
        return "problem"

    if any(w in combined for w in ["launched", "built", "shipping", "just released", "i made"]):
        return "building"

    return "problem"


def search_hn(
    topic: str,
    from_date: str,
    to_date: str,
    depth: str = "default",
    mock_data: Optional[List[Dict]] = None,
) -> List[Dict[str, Any]]:
    """Search Hacker News for SaaS-related posts via Algolia API.

    No API key required. Uses the free Algolia HN Search API.

    Args:
        topic: Search topic
        from_date: Start date (YYYY-MM-DD)
        to_date: End date (YYYY-MM-DD)
        depth: Research depth
        mock_data: Mock hits for testing

    Returns:
        List of raw Algolia hit dicts
    """
    if mock_data is not None:
        return mock_data

    # Convert date to unix timestamp
    try:
        from_ts = int(datetime.strptime(from_date, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        ).timestamp())
    except ValueError:
        from_ts = 0

    queries = _build_queries(topic)
    num_queries = DEPTH_QUERIES.get(depth, 2)
    queries = queries[:num_queries]

    all_hits = []
    seen_ids = set()

    for query in queries:
        try:
            params = urlencode({
                "query": query,
                "tags": "story",
                "numericFilters": f"created_at_i>{from_ts}",
                "hitsPerPage": RESULTS_PER_QUERY,
            })
            url = f"{HN_SEARCH_URL}?{params}"

            data = http.get(url, timeout=15)
            hits = data.get("hits", [])

            for hit in hits:
                obj_id = hit.get("objectID", "")
                if obj_id and obj_id not in seen_ids:
                    seen_ids.add(obj_id)
                    all_hits.append(hit)

        except http.HTTPError as e:
            _log(f"HN search failed for query: {e}")
            continue

    return all_hits


def parse_hn_hits(hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse Algolia HN hits into normalized item dicts.

    Args:
        hits: Raw hits from Algolia API

    Returns:
        List of item dicts compatible with normalize pipeline
    """
    items = []

    for i, hit in enumerate(hits):
        title = hit.get("title", "")
        if not title:
            continue

        # Build URL
        obj_id = hit.get("objectID", "")
        hn_url = f"https://news.ycombinator.com/item?id={obj_id}"

        # Parse date
        created_at_i = hit.get("created_at_i")
        date_str = None
        if created_at_i:
            try:
                dt = datetime.fromtimestamp(int(created_at_i), tz=timezone.utc)
                date_str = dt.date().isoformat()
            except (ValueError, TypeError, OSError):
                pass

        # Classify signal type
        story_text = hit.get("story_text", "") or ""
        signal_type = _classify_signal(title, story_text)

        # Build idea summary from title + story_text
        idea_summary = title
        if story_text and len(story_text) > 20:
            # Use first sentence of story_text as summary
            first_sentence = story_text[:200]
            for j, char in enumerate(first_sentence):
                if char in '.!?' and j > 30:
                    first_sentence = first_sentence[:j + 1]
                    break
            idea_summary = first_sentence

        items.append({
            "id": f"HN{i + 1}",
            "title": title[:200],
            "url": hn_url,
            "source": "hn",
            "date": date_str,
            "signal_type": signal_type,
            "idea_summary": idea_summary[:300],
            "target_audience": "",
            "why_relevant": f"HN discussion with {hit.get('points', 0)} points",
            "relevance": 0.7,
            "engagement": {
                "score": hit.get("points", 0),
                "num_comments": hit.get("num_comments", 0),
            },
            "author_handle": hit.get("author", ""),
        })

    return items
