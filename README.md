# SaaS Radar

A [Claude Code](https://docs.anthropic.com/en/docs/claude-code) skill that discovers micro-SaaS ideas from Reddit, X (Twitter), and Hacker News.

It scans SaaS-relevant subreddits for growth signals, searches all three platforms for pain points and wishes, then scores and ranks ideas using engagement metrics, market signals, cross-source validation, competitor analysis, and community growth data.

## Install

**1. Clone the repo**

```bash
git clone https://github.com/youruser/saas-radar.git
cd saas-radar
```

**2. Link it as a Claude Code skill**

On macOS/Linux:
```bash
ln -s "$(pwd)" ~/.claude/skills/saas-radar
```

On Windows (PowerShell as admin):
```powershell
New-Item -ItemType Junction -Path "$env:USERPROFILE\.claude\skills\saas-radar" -Target (Get-Location)
```

**3. Add API keys**

You need at least one key. Both is better. Hacker News data is always included (free, no key needed).

```bash
mkdir -p ~/.config/saas-radar

cat > ~/.config/saas-radar/.env << 'EOF'
# For Reddit search (uses OpenAI's web_search tool)
OPENAI_API_KEY=sk-...

# For X/Twitter search (uses xAI's x_search tool)
XAI_API_KEY=xai-...
EOF

chmod 600 ~/.config/saas-radar/.env
```

## Usage

In Claude Code, type:

```
/saasradar micro SaaS ideas
```

Or with options:

```
/saasradar developer tools --quick
/saasradar automation for small businesses --deep
```

### Options

| Flag | What it does |
|------|-------------|
| `--quick` | Fewer results, faster (1 query per source) |
| `--deep` | More results, slower (3 queries per source) |
| `--sources=reddit` | Reddit only (skip X) |
| `--sources=x` | X only (skip Reddit) |
| `--no-cache` | Bypass pipeline cache |

### What you get

1. **Growing subreddits** — Which SaaS communities are accelerating (with dynamic discovery for niche topics)
2. **Ranked ideas** — Scored by idea quality, engagement, market signal, growth, and recency. Cross-source and trending bonuses applied.
3. **Signal types** — Each idea classified as wish, problem, feature gap, building, or workflow
4. **Cross-source validation** — `[CROSS]` badge when the same idea appears on multiple platforms (strongest signal)
5. **Trend detection** — `[TRENDING]` badge when ideas are gaining momentum recently
6. **Competitor mentions** — Products mentioned in threads (e.g. Stripe, ChartMogul) extracted automatically
7. **Comment insights** — Signal-tagged quotes: `[PRICE]` willingness to pay, `[WORKAROUND]` current hacks, `[DEMAND]` need signals, `[PAIN]` frustrations, `[COMPETITOR]` comparisons
8. **Validation steps** — 3-5 actionable next steps per idea tailored to signal type, engagement, and competitor landscape

### Example output

```
R1 (91) [CROSS] [WISH] r/microsaas | 2026-01-15 | growth:3.1x | 482pts 67cmt
  "Why isn't there a simple tool to track SaaS churn by cohort?"
  Idea: Cohort churn analytics dashboard for small SaaS
  Audience: SaaS founders with 100-1000 customers
  Market signal: 2 similar threads (cluster:50)
  Mentioned: Baremetrics, Chartmogul, Stripe
  Insights:
    - "[WORKAROUND] I built a spreadsheet but it breaks every month"
    - "[PRICE] ChartMogul is too expensive for early-stage"
  Next steps:
    -> Reply to the original thread offering to build this
    -> Mine the 67 comments for feature requirements
    -> Analyze pricing of Baremetrics, Chartmogul, Stripe
```

## Test without API keys

Mock mode runs the full pipeline with fixture data:

```bash
python3 scripts/saas_radar.py "micro SaaS ideas" --mock
```

## How it works

1. **Growth scan** — Checks SaaS subreddits for posting velocity and engagement trends. Dynamically discovers topic-relevant subreddits via Reddit search API (cached 6h).
2. **Search** — Queries Reddit via OpenAI, X via xAI, and Hacker News via Algolia in 3 parallel threads. Uses 2-3 focused query prompts per source (pain points, builders, niche-specific).
3. **Enrich** — Parallel fetch of real upvotes, comments (recursive depth 3), and signal-tagged insights from each Reddit thread. Rate-limited at 1 req/s.
4. **Extract** — Scans all text for competitor/product mentions using a 125-product dictionary.
5. **Cluster** — Groups similar ideas using word-level Jaccard similarity to detect market signals. Detects cross-source correlation and temporal trends.
6. **Score** — 5-factor formula: idea quality (30%), engagement (25%), market signal (20%), growth (15%), recency (10%). Plus cross-source (+8) and trending (+5) bonuses. Absolute engagement scoring (comparable across runs).
7. **Validate** — Generates 3-5 actionable next steps per idea based on signal type, engagement, competitors, and market signal strength.
8. **Render** — Outputs a compact report that Claude synthesizes into actionable insights. Results cached for 2h.

## Data Sources

| Source | API Key Required | What it finds |
|--------|-----------------|---------------|
| Reddit | `OPENAI_API_KEY` | Pain points, wishes, feature gaps from subreddit threads |
| X / Twitter | `XAI_API_KEY` | Indie hacker discussions, builder launches, wish-list posts |
| Hacker News | None (free) | Show HN launches, Ask HN discussions, builder threads |

HN data is always included. At least one of the other two keys is recommended for best results.

## Requirements

- Python 3.9+
- Claude Code
- At least one API key (OpenAI or xAI) recommended; HN works without keys
- No pip dependencies (stdlib only)
