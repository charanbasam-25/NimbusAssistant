"""Offline assistant-authored topic coverage mapping for pinned WixQA gold articles."""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "data/hf/Wix/WixQA/d662dc42479c14e202eccd832f8c4b66a035c4cc"
RULES = [
    ("security_concern", ("phishing", "hacked", "compromised", "suspicious")),
    ("business_email", ("google workspace", "business email", "mailbox", "gmail")),
    (
        "payments_payouts",
        (
            "wix payments",
            "payout",
            "chargeback",
            "payment provider",
            "paypal",
            "stripe",
            "accepting payments",
            "accept payments",
            "overview of your payments",
            "third party provider",
        ),
    ),
    ("domains", ("domain", "dns", "cname", "name server", "subdomain", "ssl")),
    (
        "plans_billing",
        (
            "premium plan",
            "studio plan",
            "plan",
            "billing",
            "invoice",
            "refund",
            "voucher",
            "subscription",
            "payment method",
            "payment details",
            "renewal payment",
        ),
    ),
    (
        "store_orders",
        (
            "wix stores",
            "store",
            "product",
            "inventory",
            "shipping",
            "checkout",
            "order",
            "cart",
            "retail pos",
        ),
    ),
    ("bookings", ("bookings", "booking", "appointment", "staff")),
    (
        "account_access",
        (
            "site members",
            "members area",
            "member",
            "roles",
            "permissions",
            "wix account",
            "log in",
            "login",
            "password",
            "two-step",
            "collaborator",
            "transfer",
            "trash",
            "multiple sites",
            "under one account",
        ),
    ),
    (
        "site_apps",
        (
            "cms",
            "blog",
            "events",
            "forum",
            "restaurants",
            "hotels",
            "video",
            "pricing plans",
            "forms",
            "online programs",
            "photo albums",
            "pro gallery",
            "chat",
            "groups",
            "velo",
            "renting",
            "properties",
        ),
    ),
    (
        "marketing_seo",
        (
            "email marketing",
            "seo",
            "search console",
            "ads",
            "analytics",
            "redirect",
            "marketing",
            "automations",
            "search engine",
            "index",
            "sitemap",
            "pixel",
            "conversions api",
        ),
    ),
    (
        "editor_publishing",
        (
            "editor",
            "editor x",
            "studio",
            "adi",
            "publish",
            "site history",
            "mobile",
            "page",
            "section",
            "element",
            "template",
            "lightbox",
            "menu",
            "header",
            "image",
            "text",
            "media",
            "footer",
            "policies",
            "protecting your site",
        ),
    ),
]
TOPICS = [name for name, _ in RULES] + ["feature_request", "other"]


def map_article(title, url, article_type):
    text = f"{title} {url}".casefold()
    for topic, keywords in RULES:
        if any(word in text for word in keywords):
            return topic
    if article_type == "feature_request":
        return "feature_request"
    return "other"


def load_rows():
    corpus = {}
    corpus_path = PINNED / "wix_kb_corpus/wix_kb_corpus.jsonl"
    with corpus_path.open(encoding="utf-8") as f:
        for line in f:
            article = json.loads(line)
            corpus[article["id"]] = article
    cohorts = {}
    for label, filename in (
        ("expert", "wixqa_expertwritten/test.jsonl"),
        ("simulated", "wixqa_simulated/test.jsonl"),
    ):
        rows = []
        with (PINNED / filename).open(encoding="utf-8") as f:
            for line in f:
                question = json.loads(line)
                ids = question.get("article_ids", [])
                article = corpus[ids[0]] if ids and ids[0] in corpus else None
                title = article["contents"].splitlines()[0].strip() if article else ""
                url = article.get("url", "") if article else ""
                kind = article.get("article_type", "") if article else ""
                rows.append((map_article(title, url, kind), title or "(missing gold article)"))
        cohorts[label] = rows
    return cohorts


def report_text(cohorts):
    combined = cohorts["expert"] + cohorts["simulated"]
    lines = [
        "# M3.0 Wix ticket catalog coverage",
        "",
        "Assistant-authored mapping, pending owner review.",
        "",
    ]
    sets = [cohorts["expert"], cohorts["simulated"], combined]
    lines += [
        "| Topic | Expert n / share | Simulated n / share | Combined n / share |",
        "|---|---:|---:|---:|",
    ]
    for topic in TOPICS:
        values = []
        for rows in sets:
            counts = Counter(name for name, _ in rows)
            share = counts[topic] / len(rows) if rows else 0
            values.append(f"{counts[topic]} / {share:.1%}")
        combined_share = (
            Counter(name for name, _ in combined)[topic] / len(combined) if combined else 0
        )
        mark = " — merge candidate" if topic != "other" and 0 < combined_share < 0.03 else ""
        lines.append(f"| {topic}{mark} | {values[0]} | {values[1]} | {values[2]} |")
    coverage = [
        1 - Counter(name for name, _ in rows)["other"] / len(rows) if rows else 0 for rows in sets
    ]
    lines.append(
        f"| **coverage** | **{coverage[0]:.1%}** | **{coverage[1]:.1%}** | **{coverage[2]:.1%}** |"
    )
    lines += [
        "",
        "Keywords for listed misses were added after inspection; coverage is a descriptive catalog check, not a held-out metric.",
    ]
    counts = Counter(title for topic, title in combined if topic == "other")
    lines += ["", "## 15 most common titles mapped to other", "", "| Title | Count |", "|---|---:|"]
    lines.extend(
        f"| {title.replace('|', '/')} | {count} |" for title, count in counts.most_common(15)
    )
    return "\n".join(lines) + "\n"


def main():
    output = report_text(load_rows())
    print(output, end="")
    target = ROOT / "evals/reports/m3-0-ticket-catalog-coverage.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
