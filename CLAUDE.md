# saas-radar

Claude Code skill that discovers micro-SaaS ideas from Reddit, X, and Hacker News threads over the past 180 days, with subreddit growth prioritization, cross-source validation, and actionable next steps.

## Quick Reference

```bash
# Mock mode (no API keys needed)
python3 scripts/saas_radar.py "micro SaaS ideas" --mock

# Live mode (needs keys in ~/.config/saas-radar/.env)
python3 scripts/saas_radar.py "micro SaaS ideas"

# Options
--mock          Use fixtures instead of real API calls
--emit=compact  Default output for Claude synthesis
--emit=json     Structured JSON output
--sources=auto  Auto-detect available keys (default)
--sources=both  Require both Reddit + X
--quick         Fewer results, faster (1 query per source)
--deep          More results, slower (3 queries per source)
--no-cache      Bypass pipeline cache
--debug         Verbose HTTP logging
```

## Architecture

6-phase pipeline in `scripts/saas_radar.py`:

1. **Config** — Load keys from `~/.config/saas-radar/.env`, auto-select models
2. **Growth Scan** — Fetch growth signals for SaaS subreddits via Reddit public JSON API (~20s). Cached for 6 hours. Dynamic subreddit discovery merges topic-relevant subs with base list (capped at 15).
3. **Parallel Search** — Reddit (OpenAI `web_search`) + X (xAI `x_search`) + HN (Algolia API) in 3 threads. Multi-query strategy: 2-3 focused prompts per source targeting pain points, builders, and niche topics.
4. **Enrichment** — Parallel fetch of engagement metrics + recursive comment parsing (depth 3) for Reddit threads. Rate-limited at 1 req/s. Comments tagged with signal labels: `[PRICE]`, `[WORKAROUND]`, `[DEMAND]`, `[PAIN]`, `[COMPETITOR]`.
5. **Processing** — Normalize all sources -> date filter -> extract competitor mentions -> cluster ideas (word-level Jaccard) -> detect cross-source correlation -> detect trends -> absolute engagement scoring -> 5-factor score -> sort -> dedupe -> generate validation steps
6. **Output** — Compact markdown or JSON. Pipeline results cached for 2 hours.

## Scoring (5-Factor + Bonuses)

| Factor | Weight | Source |
|--------|--------|--------|
| Idea quality | 30% | Signal type: wish=90, problem=80, feature_gap=75, building=70, workflow=65. +10 for specific audience |
| Engagement | 25% | Absolute log-scale thresholds (comparable across runs). Reddit: log1p(score, comments, ratio). X: log1p(likes, reposts, replies, quotes). HN: log1p(points, comments) |
| Market signal | 20% | Cluster size from idea_cluster.py (1=25, 2=50, 3=75, 4+=100) |
| Growth rate | 15% | Subreddit acceleration: >=3x=100, >=2x=80, >=1.5x=60, >=1.2x=40, >=1x=20 |
| Recency | 10% | Linear decay over 180 days |

**Bonuses:** Cross-source validation +8, Trending cluster +5

## Key Modules

| File | Purpose |
|------|---------|
| `scripts/saas_radar.py` | Main orchestrator (parallel search, parallel enrichment, caching) |
| `scripts/lib/subreddit_growth.py` | Growth scan + dynamic subreddit discovery |
| `scripts/lib/idea_cluster.py` | Word-level Jaccard clustering, cross-source detection, trend detection |
| `scripts/lib/openai_reddit.py` | Reddit discovery via OpenAI web_search (multi-query) |
| `scripts/lib/xai_x.py` | X discovery via xAI x_search |
| `scripts/lib/hn_search.py` | Hacker News discovery via Algolia API (free, no key) |
| `scripts/lib/reddit_enrich.py` | Thread enrichment (recursive comments, signal tagging, error recovery) |
| `scripts/lib/competitor_extract.py` | Product/competitor mention extraction (125-product dictionary) |
| `scripts/lib/validation.py` | Rule-based validation step generator (3-5 steps per idea) |
| `scripts/lib/score.py` | 5-factor scoring with absolute engagement thresholds |
| `scripts/lib/schema.py` | SaaSIdeaItem, GrowthSignal, SaaSReport |
| `scripts/lib/render.py` | Compact output formatting (badges, products, validation steps) |
| `scripts/lib/http.py` | HTTP client with thread-safe rate limiting |
| `scripts/lib/dedupe.py` | Word-level Jaccard deduplication |
| `scripts/lib/ui.py` | Terminal UI with spinner animations |
| `SKILL.md` | Claude Code skill definition |

## Paths

- Config: `~/.config/saas-radar/.env`
- Cache: `~/.cache/saas-radar/`
- Output: `~/.local/share/saas-radar/out/`
- Skill install: `~/.claude/skills/saas-radar` -> junction/symlink to this repo

## Testing

```bash
# Full pipeline with mock data
python3 scripts/saas_radar.py "micro SaaS ideas" --mock

# Verify JSON output
python3 scripts/saas_radar.py "micro SaaS ideas" --mock --emit=json

# Verify specific features in JSON:
# - cross_source: true items (same idea on multiple platforms)
# - mentioned_products: competitor/product extraction
# - validation_steps: actionable next steps
# - source: "hn" items (Hacker News)
# - trending: true items (temporal density detection)
```

Mock fixtures are in `fixtures/`. The `reddit_thread_sample.json` must use recent `created_utc` timestamps (within 180 days) or items get date-filtered out. The `hn_sample.json` must use recent `created_at_i` timestamps similarly.
