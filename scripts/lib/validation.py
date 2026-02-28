"""Validation step generator for saas-radar skill."""

from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    from . import schema


def generate_validation_steps(item: "schema.SaaSIdeaItem") -> List[str]:
    """Generate actionable validation steps for a SaaS idea.

    Uses the item's structured data (signal type, engagement, competitors,
    cross-source status, market signal) to produce tailored next steps.

    Args:
        item: Scored SaaSIdeaItem with all fields populated

    Returns:
        List of 3-5 actionable validation steps
    """
    steps = []

    # Signal-type specific suggestions
    if item.signal_type == "wish":
        if item.source == "reddit" and item.subreddit:
            steps.append(
                f"Reply to the original thread in r/{item.subreddit} offering to build this — ask for beta testers"
            )
        else:
            steps.append("Reach out to the original poster and ask what they'd pay for this")
    elif item.signal_type == "problem":
        if item.source == "reddit" and item.subreddit:
            steps.append(
                f"Post a survey in r/{item.subreddit} asking how people currently handle this problem"
            )
        else:
            steps.append("Interview 5 people who have this problem to understand their current workflow")
    elif item.signal_type == "building":
        steps.append(
            "Study the builder's approach — what features are missing? Can you serve an adjacent niche?"
        )
    elif item.signal_type == "feature_gap":
        steps.append("Sign up for the tool being criticized and verify the gap firsthand")
    elif item.signal_type == "workflow":
        steps.append("Document the manual workflow step-by-step and identify which step to automate first")

    # Engagement-based
    if item.engagement:
        num_comments = item.engagement.num_comments
        if num_comments is not None and num_comments > 50:
            steps.append(
                f"Mine the {num_comments} comments for specific feature requirements and willingness-to-pay signals"
            )

    # Competitor-based
    if item.mentioned_products:
        products = ", ".join(item.mentioned_products[:3])
        steps.append(f"Analyze pricing/features of {products} to find a positioning gap")

    # Cross-source
    if item.cross_source:
        steps.append("Validated across multiple platforms — build a landing page to test signup intent")

    # Market signal
    if item.market_signal >= 75:
        cluster_threads = item.market_signal // 25
        steps.append(
            f"Strong market signal ({cluster_threads} independent threads) — prioritize this for validation"
        )

    # Trending
    if item.trending:
        steps.append("This idea is trending NOW — move fast before competition builds")

    # Universal steps (fill to minimum of 3)
    universal = [
        "Search Google Trends for the core keyword to verify growing interest",
        "Build a simple landing page and measure signup intent over 2 weeks",
        "Find 3 potential customers on LinkedIn and offer a free pilot",
    ]
    for step in universal:
        if len(steps) >= 5:
            break
        if step not in steps:
            steps.append(step)

    return steps[:5]
