"""Product/competitor mention extraction for saas-radar skill."""

from typing import List


# Common SaaS products mentioned in discussions
# Organized by category for maintainability
KNOWN_PRODUCTS = {
    # Billing / Payments
    "stripe", "chargebee", "paddle", "recurly", "braintree", "lemon squeezy",
    "gumroad", "fastspring", "razorpay", "paypal",
    # Analytics
    "chartmogul", "baremetrics", "profitwell", "mixpanel", "amplitude",
    "posthog", "plausible", "fathom", "heap", "hotjar", "fullstory",
    "google analytics", "matomo",
    # Project Management
    "asana", "monday", "clickup", "notion", "linear", "jira", "trello",
    "basecamp", "todoist", "height",
    # Email / Marketing
    "mailchimp", "sendgrid", "convertkit", "intercom", "customer.io",
    "resend", "postmark", "drip", "activecampaign", "brevo",
    "mailerlite", "buttondown",
    # No-code / Low-code
    "zapier", "make", "bubble", "retool", "airtable", "softr",
    "glide", "appsmith", "n8n", "pipedream",
    # Scheduling
    "calendly", "cal.com", "doodle", "savvycal", "tidycal",
    # Hosting / Infra
    "vercel", "netlify", "heroku", "railway", "render", "fly.io",
    "digitalocean", "linode", "cloudflare", "supabase", "firebase",
    "planetscale", "neon",
    # CRM
    "hubspot", "salesforce", "pipedrive", "close", "attio", "folk",
    # Customer Support
    "zendesk", "freshdesk", "crisp", "helpscout", "tawk.to",
    # Design
    "figma", "canva", "framer",
    # Communication
    "slack", "discord", "twilio", "sendbird",
    # Auth
    "auth0", "clerk", "stytch",
    # AI / LLM
    "openai", "anthropic", "langchain", "llamaindex",
    # SEO / Content
    "ahrefs", "semrush", "surfer seo", "clearscope",
    # Forms / Surveys
    "typeform", "tally", "formbricks", "surveymonkey",
    # File Storage
    "dropbox", "google drive", "box",
    # Accounting
    "quickbooks", "xero", "freshbooks", "wave",
    # Social Media
    "buffer", "hootsuite", "later", "typefully",
    # Docs / Knowledge
    "confluence", "gitbook", "readme",
    # Video
    "loom", "mux",
    # Monitoring
    "sentry", "datadog", "betterstack",
}

# Multi-word products need special handling
_MULTI_WORD = {p for p in KNOWN_PRODUCTS if " " in p}
_SINGLE_WORD = {p for p in KNOWN_PRODUCTS if " " not in p}


def extract_products(texts: List[str]) -> List[str]:
    """Extract mentioned SaaS products from text fragments.

    Scans for known product names (case-insensitive) in the provided texts.

    Args:
        texts: List of text strings to scan (summaries, comments, etc.)

    Returns:
        Sorted list of unique product names found
    """
    found = set()

    for text in texts:
        if not text:
            continue
        text_lower = text.lower()

        # Check multi-word products first
        for product in _MULTI_WORD:
            if product in text_lower:
                found.add(product.title())

        # Check single-word products (word boundary aware)
        words = set(text_lower.split())
        for product in _SINGLE_WORD:
            if product in words:
                found.add(product.title() if product.islower() else product)

    return sorted(found)
