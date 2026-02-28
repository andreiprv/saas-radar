"""Idea clustering for market signal detection."""

import re
from typing import Dict, List, Set

from . import dates, schema


def normalize_text(text: str) -> str:
    """Normalize text for comparison."""
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "shall", "to", "of", "in", "for",
    "on", "with", "at", "by", "from", "as", "into", "about", "like",
    "through", "after", "over", "between", "out", "against", "during",
    "without", "before", "under", "around", "among", "and", "but", "or",
    "nor", "not", "so", "yet", "both", "either", "neither", "each",
    "every", "all", "any", "few", "more", "most", "other", "some", "such",
    "no", "only", "own", "same", "than", "too", "very", "just", "because",
    "if", "when", "where", "how", "what", "which", "who", "whom", "this",
    "that", "these", "those", "it", "its", "my", "your", "his", "her",
    "our", "their", "me", "him", "us", "them", "i",
    # SaaS-specific stop words
    "tool", "software", "platform", "app", "solution", "saas",
    "build", "use", "need", "make", "want",
}


def get_tokens(text: str) -> Set[str]:
    """Get word-level tokens from text, filtering stop words and short tokens."""
    text = normalize_text(text)
    tokens = text.split()
    return {t for t in tokens if t not in STOP_WORDS and len(t) > 2}


def jaccard_similarity(set1: Set[str], set2: Set[str]) -> float:
    """Compute Jaccard similarity between two sets."""
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


def _find_root(parent: List[int], i: int) -> int:
    """Union-Find: find root with path compression."""
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def _union(parent: List[int], rank: List[int], a: int, b: int):
    """Union-Find: union by rank."""
    ra, rb = _find_root(parent, a), _find_root(parent, b)
    if ra == rb:
        return
    if rank[ra] < rank[rb]:
        ra, rb = rb, ra
    parent[rb] = ra
    if rank[ra] == rank[rb]:
        rank[ra] += 1


def cluster_ideas(
    items: List[schema.SaaSIdeaItem],
    threshold: float = 0.2,
) -> List[schema.SaaSIdeaItem]:
    """Group similar ideas using Jaccard similarity on idea_summary.

    Uses Union-Find for transitive clustering. Threshold is lower than
    dedupe (0.2 vs 0.55) to group related ideas, not just duplicates.

    Cluster size determines market_signal score:
    - 1 thread = 25 (single signal)
    - 2 threads = 50
    - 3 threads = 75
    - 4+ threads = 100 (strong market signal)

    Args:
        items: List of SaaSIdeaItem
        threshold: Similarity threshold (default 0.2)

    Returns:
        Items with updated market_signal and cluster_id
    """
    if len(items) <= 1:
        for item in items:
            item.market_signal = 25
            item.cluster_id = 0
        return items

    n = len(items)

    # Pre-compute tokens for idea_summary + title
    ngrams = [get_tokens(item.idea_summary + " " + item.title) for item in items]

    # Union-Find
    parent = list(range(n))
    rank = [0] * n

    # Compare all pairs
    for i in range(n):
        for j in range(i + 1, n):
            sim = jaccard_similarity(ngrams[i], ngrams[j])
            if sim >= threshold:
                _union(parent, rank, i, j)

    # Compute cluster sizes
    clusters = {}
    for i in range(n):
        root = _find_root(parent, i)
        if root not in clusters:
            clusters[root] = []
        clusters[root].append(i)

    # Assign cluster_id and market_signal
    for cluster_id, (root, members) in enumerate(clusters.items()):
        cluster_size = len(members)
        market_signal = min(cluster_size * 25, 100)
        for idx in members:
            items[idx].cluster_id = cluster_id
            items[idx].market_signal = market_signal

    # Detect cross-source clusters
    detect_cross_source(items, clusters)

    # Detect trending clusters
    detect_trends(items, clusters)

    return items


def detect_cross_source(
    items: List[schema.SaaSIdeaItem],
    clusters: Dict[int, List[int]],
) -> None:
    """Mark items in clusters that span multiple sources.

    If a cluster contains items from both Reddit and X (or HN), all items
    in that cluster get cross_source=True. This is a strong validation signal.

    Args:
        items: List of SaaSIdeaItem (modified in-place)
        clusters: {root_index: [member_indices]} from Union-Find
    """
    for root, members in clusters.items():
        sources = {items[idx].source for idx in members}
        if len(sources) > 1:
            for idx in members:
                items[idx].cross_source = True


def detect_trends(
    items: List[schema.SaaSIdeaItem],
    clusters: Dict[int, List[int]],
) -> None:
    """Detect trending clusters based on temporal density.

    A cluster is trending if >=60% of its dated members appeared in the
    last 30 days AND the cluster has at least 2 dated members.

    Args:
        items: List of SaaSIdeaItem (modified in-place)
        clusters: {root_index: [member_indices]} from Union-Find
    """
    for root, members in clusters.items():
        if len(members) < 2:
            continue

        # Get dates for all members
        dated_members = []
        for idx in members:
            age = dates.days_ago(items[idx].date)
            if age is not None:
                dated_members.append((idx, age))

        if len(dated_members) < 2:
            continue

        # Check if most items are within last 30 days
        recent_count = sum(1 for _, age in dated_members if age <= 30)
        recent_ratio = recent_count / len(dated_members)

        if recent_ratio >= 0.6:
            for idx in members:
                items[idx].trending = True
                items[idx].trend_strength = recent_ratio
