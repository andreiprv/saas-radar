#!/usr/bin/env python3
"""
saas-radar - Discover micro-SaaS ideas from Reddit + X + HN threads.

Usage:
    python3 saas_radar.py <topic> [options]

Options:
    --mock              Use fixtures instead of real API calls
    --emit=MODE         Output mode: compact|json (default: compact)
    --sources=MODE      Source selection: auto|reddit|x|both (default: auto)
    --quick             Faster research with fewer sources
    --deep              Comprehensive research with more sources
    --debug             Enable verbose debug logging
    --no-cache          Bypass pipeline cache
"""

import argparse
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Force UTF-8 on Windows to handle Unicode from Reddit/X content
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Add lib to path
SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))

from lib import (
    cache,
    competitor_extract,
    dates,
    dedupe,
    env,
    hn_search,
    http,
    idea_cluster,
    models,
    normalize,
    openai_reddit,
    reddit_enrich,
    render,
    schema,
    score,
    subreddit_growth,
    ui,
    validation,
    xai_x,
)


def load_fixture(name: str):
    """Load a fixture file."""
    fixture_path = SCRIPT_DIR.parent / "fixtures" / name
    if fixture_path.exists():
        with open(fixture_path) as f:
            return json.load(f)
    return {}


def _search_reddit(
    topic: str,
    config: dict,
    selected_models: dict,
    from_date: str,
    to_date: str,
    depth: str,
    mock: bool,
    growth_signals: list,
) -> tuple:
    """Search Reddit via OpenAI (runs in thread).

    Returns:
        Tuple of (reddit_items, raw_openai, error)
    """
    raw_openai = None
    reddit_error = None

    if mock:
        raw_openai = load_fixture("openai_sample.json")
    else:
        try:
            raw_openai = openai_reddit.search_reddit(
                config["OPENAI_API_KEY"],
                selected_models["openai"],
                topic,
                from_date,
                to_date,
                depth=depth,
                growth_signals=growth_signals,
            )
        except http.HTTPError as e:
            raw_openai = {"error": str(e)}
            reddit_error = f"API error: {e}"
        except Exception as e:
            raw_openai = {"error": str(e)}
            reddit_error = f"{type(e).__name__}: {e}"

    reddit_items = openai_reddit.parse_reddit_response(raw_openai or {})

    return reddit_items, raw_openai, reddit_error


def _search_x(
    topic: str,
    config: dict,
    selected_models: dict,
    from_date: str,
    to_date: str,
    depth: str,
    mock: bool,
) -> tuple:
    """Search X via xAI (runs in thread).

    Returns:
        Tuple of (x_items, raw_xai, error)
    """
    raw_xai = None
    x_error = None

    if mock:
        raw_xai = load_fixture("xai_sample.json")
    else:
        try:
            raw_xai = xai_x.search_x(
                config["XAI_API_KEY"],
                selected_models["xai"],
                topic,
                from_date,
                to_date,
                depth=depth,
            )
        except http.HTTPError as e:
            raw_xai = {"error": str(e)}
            x_error = f"API error: {e}"
        except Exception as e:
            raw_xai = {"error": str(e)}
            x_error = f"{type(e).__name__}: {e}"

    x_items = xai_x.parse_x_response(raw_xai or {})

    return x_items, raw_xai, x_error


def _search_hn(
    topic: str,
    from_date: str,
    to_date: str,
    depth: str,
    mock: bool,
) -> tuple:
    """Search Hacker News via Algolia (runs in thread).

    Returns:
        Tuple of (hn_items, raw_hits, error)
    """
    raw_hits = None
    hn_error = None

    if mock:
        raw_hits = load_fixture("hn_sample.json")
    else:
        try:
            raw_hits = hn_search.search_hn(
                topic,
                from_date,
                to_date,
                depth=depth,
            )
        except http.HTTPError as e:
            raw_hits = []
            hn_error = f"API error: {e}"
        except Exception as e:
            raw_hits = []
            hn_error = f"{type(e).__name__}: {e}"

    hn_items = hn_search.parse_hn_hits(raw_hits or [])

    return hn_items, raw_hits, hn_error


def _enrich_one(i, item, mock, semaphore):
    """Enrich a single Reddit item (for parallel enrichment)."""
    with semaphore:
        try:
            if mock:
                mock_thread = load_fixture("reddit_thread_sample.json")
                return i, reddit_enrich.enrich_reddit_item(item, mock_thread)
            else:
                return i, reddit_enrich.enrich_reddit_item(item)
        except Exception:
            return i, item  # Return unenriched on failure


def main():
    parser = argparse.ArgumentParser(
        description="Discover micro-SaaS ideas from Reddit + X + HN"
    )
    parser.add_argument("topic", nargs="?", help="Topic to search for SaaS ideas")
    parser.add_argument("--mock", action="store_true", help="Use fixtures")
    parser.add_argument(
        "--emit",
        choices=["compact", "json"],
        default="compact",
        help="Output mode",
    )
    parser.add_argument(
        "--sources",
        choices=["auto", "reddit", "x", "both"],
        default="auto",
        help="Source selection",
    )
    parser.add_argument("--quick", action="store_true", help="Fewer sources")
    parser.add_argument("--deep", action="store_true", help="More sources")
    parser.add_argument("--debug", action="store_true", help="Debug logging")
    parser.add_argument("--no-cache", action="store_true", help="Bypass pipeline cache")

    args = parser.parse_args()

    # Enable debug logging
    if args.debug:
        os.environ["SAAS_RADAR_DEBUG"] = "1"
        from lib import http as http_module
        http_module.DEBUG = True

    # Determine depth
    if args.quick and args.deep:
        print("Error: Cannot use both --quick and --deep", file=sys.stderr)
        sys.exit(1)
    elif args.quick:
        depth = "quick"
    elif args.deep:
        depth = "deep"
    else:
        depth = "default"

    if not args.topic:
        print("Error: Please provide a topic.", file=sys.stderr)
        print("Usage: python3 saas_radar.py <topic> [options]", file=sys.stderr)
        sys.exit(1)

    # -- Phase 1: Config & Setup --

    setup = env.load_setup_cache() if not args.mock and not args.debug else None

    if setup:
        # Fast path: reuse cached source availability + models
        config = env.get_config()
        available = setup["available"]
        missing_keys = setup["missing_keys"]
        selected_models = setup["models"]
    else:
        # Slow path: full env check + model discovery
        config = env.get_config()
        available = env.get_available_sources(config)
        missing_keys = env.get_missing_keys(config)

    if args.mock:
        if args.sources == "auto":
            sources = "both"
        else:
            sources = args.sources
    else:
        sources, error = env.validate_sources(args.sources, available)
        if error:
            print(f"Error: {error}", file=sys.stderr)
            sys.exit(1)

    from_date, to_date = dates.get_date_range(180)

    # Check pipeline cache (2-hour TTL)
    use_cache = not args.no_cache and not args.debug
    if use_cache:
        pipeline_key = cache.get_cache_key(args.topic, from_date, to_date, sources)
        cached_data, cache_age = cache.load_cache_with_age(pipeline_key, ttl_hours=2)
        if cached_data and not args.mock:
            # Serve from cache
            report_dict = cached_data
            report_dict['from_cache'] = True
            report_dict['cache_age_hours'] = round(cache_age, 1) if cache_age else None

            sys.stderr.write(f"[ok] Serving cached results ({cache_age:.1f}h old). Use --no-cache for fresh data.\n")
            sys.stderr.flush()

            if args.emit == "compact":
                # Reconstruct report for compact rendering
                report = _reconstruct_report(report_dict)
                print(render.render_compact(report, missing_keys=missing_keys))
            elif args.emit == "json":
                print(json.dumps(report_dict, indent=2))
            return

    # Initialize progress
    progress = ui.ProgressDisplay(args.topic, show_banner=True)

    if missing_keys != 'none' and not args.mock:
        progress.show_promo(missing_keys)

    # Select models
    if args.mock:
        mock_openai_models = load_fixture("models_openai_sample.json").get("data", [])
        mock_xai_models = load_fixture("models_xai_sample.json").get("data", [])
        selected_models = models.get_models(
            {"OPENAI_API_KEY": "mock", "XAI_API_KEY": "mock", **config},
            mock_openai_models,
            mock_xai_models,
        )
    elif not setup:
        selected_models = models.get_models(config)

        # Cache for next run
        env.save_setup_cache({
            "available": available,
            "missing_keys": missing_keys,
            "models": selected_models,
            "has_openai": bool(config.get("OPENAI_API_KEY")),
            "has_xai": bool(config.get("XAI_API_KEY")),
        })

    # Determine mode string
    if sources == "both":
        mode = "both"
    elif sources == "reddit":
        mode = "reddit-only"
    elif sources == "x":
        mode = "x-only"
    else:
        mode = sources

    # -- Phase 2: Subreddit Growth Scan (with cache) --

    growth_cache_key = cache.get_cache_key("__growth__", from_date, to_date, "growth")
    cached_growth = cache.load_cache(growth_cache_key, ttl_hours=6) if use_cache and not args.mock else None

    if cached_growth:
        growth_signals = [schema.GrowthSignal.from_dict(g) for g in cached_growth]
        progress.start_growth_scan()
        progress.end_growth_scan(len(growth_signals))
    else:
        # Dynamic subreddit discovery for the topic
        if not args.mock:
            discovered_subs = subreddit_growth.discover_subreddits(args.topic)
        else:
            discovered_subs = None

        progress.start_growth_scan()
        growth_signals = subreddit_growth.scan_growth(
            mock=args.mock,
            subreddits=discovered_subs,
            progress_callback=progress.update_growth_scan,
        )
        progress.end_growth_scan(len(growth_signals))

        # Cache growth data
        if use_cache and not args.mock:
            cache.save_cache(growth_cache_key, [g.to_dict() for g in growth_signals])

    growth_map = {g.subreddit: g.acceleration for g in growth_signals}

    # -- Phase 3: Parallel Search (Reddit + X + HN) --

    run_reddit = sources in ("both", "reddit")
    run_x = sources in ("both", "x")

    reddit_items = []
    x_items = []
    hn_items = []
    raw_openai = None
    raw_xai = None
    raw_hn = None
    raw_reddit_enriched = []
    reddit_error = None
    x_error = None
    hn_error = None

    reddit_future = None
    x_future = None
    hn_future = None

    with ThreadPoolExecutor(max_workers=3) as executor:
        if run_reddit:
            progress.start_reddit()
            reddit_future = executor.submit(
                _search_reddit, args.topic, config, selected_models,
                from_date, to_date, depth, args.mock, growth_signals
            )

        if run_x:
            progress.start_x()
            x_future = executor.submit(
                _search_x, args.topic, config, selected_models,
                from_date, to_date, depth, args.mock
            )

        # HN always runs (no API key needed)
        progress.start_hn()
        hn_future = executor.submit(
            _search_hn, args.topic, from_date, to_date, depth, args.mock
        )

        if reddit_future:
            try:
                reddit_items, raw_openai, reddit_error = reddit_future.result()
                if reddit_error:
                    progress.show_error(f"Reddit: {reddit_error}")
            except Exception as e:
                reddit_error = f"{type(e).__name__}: {e}"
                progress.show_error(f"Reddit: {e}")
            progress.end_reddit(len(reddit_items))

        if x_future:
            try:
                x_items, raw_xai, x_error = x_future.result()
                if x_error:
                    progress.show_error(f"X: {x_error}")
            except Exception as e:
                x_error = f"{type(e).__name__}: {e}"
                progress.show_error(f"X: {e}")
            progress.end_x(len(x_items))

        if hn_future:
            try:
                hn_items, raw_hn, hn_error = hn_future.result()
                if hn_error:
                    progress.show_error(f"HN: {hn_error}")
            except Exception as e:
                hn_error = f"{type(e).__name__}: {e}"
                progress.show_error(f"HN: {e}")
            progress.end_hn(len(hn_items))

    # -- Phase 4: Reddit Enrichment (parallel with rate limiting) --

    if reddit_items:
        import threading
        semaphore = threading.Semaphore(3)

        progress.start_reddit_enrich(1, len(reddit_items))

        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [
                pool.submit(_enrich_one, i, item, args.mock, semaphore)
                for i, item in enumerate(reddit_items)
            ]
            completed = 0
            for future in as_completed(futures):
                idx, enriched_item = future.result()
                reddit_items[idx] = enriched_item
                completed += 1
                progress.update_reddit_enrich(completed, len(reddit_items))

        raw_reddit_enriched = list(reddit_items)
        progress.end_reddit_enrich()

    # -- Phase 5: Processing --

    progress.start_processing()

    # Normalize
    normalized_reddit = normalize.normalize_reddit_saas_items(
        reddit_items, from_date, to_date, growth_map
    )
    normalized_x = normalize.normalize_x_saas_items(
        x_items, from_date, to_date
    )
    normalized_hn = normalize.normalize_hn_saas_items(
        hn_items, from_date, to_date
    )

    all_items = normalized_reddit + normalized_x + normalized_hn

    # Date filter
    filtered = normalize.filter_by_date_range(all_items, from_date, to_date)

    # Extract competitor/product mentions
    for item in filtered:
        texts = [item.idea_summary, item.title, item.why_relevant]
        # Add comment insights if available
        texts.extend(item.comment_insights)
        # Add comment excerpts
        for c in item.top_comments:
            texts.append(c.excerpt)
        item.mentioned_products = competitor_extract.extract_products(texts)

    # Cluster similar ideas (also detects cross-source + trends)
    clustered = idea_cluster.cluster_ideas(filtered)

    # Score
    scored = score.score_saas_items(clustered)

    # Sort
    sorted_items = score.sort_items(scored)

    # Dedupe
    deduped = dedupe.dedupe_saas(sorted_items)

    # Generate validation steps for top 10 items
    for item in deduped[:10]:
        item.validation_steps = validation.generate_validation_steps(item)

    progress.end_processing()

    # -- Phase 6: Output --

    report = schema.create_saas_report(
        args.topic,
        from_date,
        to_date,
        mode,
        selected_models.get("openai"),
        selected_models.get("xai"),
    )
    report.items = deduped
    report.growth_signals = growth_signals
    report.reddit_error = reddit_error
    report.x_error = x_error
    report.hn_error = hn_error

    # Write output files
    render.write_outputs(report, raw_openai, raw_xai, raw_reddit_enriched, raw_hn)

    # Cache pipeline results
    if use_cache and not args.mock:
        pipeline_key = cache.get_cache_key(args.topic, from_date, to_date, sources)
        cache.save_cache(pipeline_key, report.to_dict())

    # Show completion
    progress.show_complete(len(deduped), len(growth_signals))

    # Output to stdout
    if args.emit == "compact":
        print(render.render_compact(report, missing_keys=missing_keys))
    elif args.emit == "json":
        print(json.dumps(report.to_dict(), indent=2))


def _reconstruct_report(data: dict) -> schema.SaaSReport:
    """Reconstruct a SaaSReport from cached dict data."""
    report = schema.SaaSReport(
        topic=data.get("topic", ""),
        range_from=data.get("range", {}).get("from", ""),
        range_to=data.get("range", {}).get("to", ""),
        generated_at=data.get("generated_at", ""),
        mode=data.get("mode", ""),
        openai_model_used=data.get("openai_model_used"),
        xai_model_used=data.get("xai_model_used"),
        from_cache=True,
        cache_age_hours=data.get("cache_age_hours"),
    )

    # Reconstruct growth signals
    for g in data.get("growth_signals", []):
        report.growth_signals.append(schema.GrowthSignal.from_dict(g))

    # Reconstruct items
    for item_data in data.get("items", []):
        eng_data = item_data.get("engagement")
        engagement = None
        if eng_data:
            engagement = schema.Engagement(
                score=eng_data.get("score"),
                num_comments=eng_data.get("num_comments"),
                upvote_ratio=eng_data.get("upvote_ratio"),
                likes=eng_data.get("likes"),
                reposts=eng_data.get("reposts"),
                replies=eng_data.get("replies"),
                quotes=eng_data.get("quotes"),
            )

        top_comments = []
        for c in item_data.get("top_comments", []):
            top_comments.append(schema.Comment(
                score=c.get("score", 0),
                date=c.get("date"),
                author=c.get("author", ""),
                excerpt=c.get("excerpt", ""),
                url=c.get("url", ""),
            ))

        subs_data = item_data.get("subs", {})
        subs = schema.SubScores(
            idea_quality=subs_data.get("idea_quality", 0),
            engagement=subs_data.get("engagement", 0),
            market_signal=subs_data.get("market_signal", 0),
            growth=subs_data.get("growth", 0),
            recency=subs_data.get("recency", 0),
        )

        item = schema.SaaSIdeaItem(
            id=item_data.get("id", ""),
            title=item_data.get("title", ""),
            url=item_data.get("url", ""),
            source=item_data.get("source", "reddit"),
            subreddit=item_data.get("subreddit", ""),
            author_handle=item_data.get("author_handle", ""),
            date=item_data.get("date"),
            date_confidence=item_data.get("date_confidence", "low"),
            signal_type=item_data.get("signal_type", "problem"),
            idea_summary=item_data.get("idea_summary", ""),
            target_audience=item_data.get("target_audience", ""),
            subreddit_growth=item_data.get("subreddit_growth", 1.0),
            market_signal=item_data.get("market_signal", 25),
            cluster_id=item_data.get("cluster_id", -1),
            engagement=engagement,
            top_comments=top_comments,
            comment_insights=item_data.get("comment_insights", []),
            relevance=item_data.get("relevance", 0.5),
            why_relevant=item_data.get("why_relevant", ""),
            mentioned_products=item_data.get("mentioned_products", []),
            cross_source=item_data.get("cross_source", False),
            trending=item_data.get("trending", False),
            trend_strength=item_data.get("trend_strength", 0.0),
            validation_steps=item_data.get("validation_steps", []),
            subs=subs,
            score=item_data.get("score", 0),
        )
        report.items.append(item)

    report.reddit_error = data.get("reddit_error")
    report.x_error = data.get("x_error")
    report.hn_error = data.get("hn_error")

    return report


if __name__ == "__main__":
    main()
