from wix_ticket_coverage import map_article


def test_five_fixture_titles_map_as_expected():
    fixtures = [
        (
            "Wix Payments: About payouts",
            "https://support.wix.com/en/article/wix-payments-payouts",
            "article",
            "payments_payouts",
        ),
        (
            "Connect a domain to Wix",
            "https://support.wix.com/en/article/domain-dns",
            "article",
            "domains",
        ),
        (
            "Wix Stores: Manage products",
            "https://support.wix.com/en/article/wix-stores-products",
            "article",
            "store_orders",
        ),
        (
            "Wix Editor: Publish your site",
            "https://support.wix.com/en/article/editor-publish",
            "article",
            "editor_publishing",
        ),
        (
            "Managing Multiple Sites Under One Account",
            "https://support.wix.com/en/article/account-sites",
            "article",
            "account_access",
        ),
        (
            "A novel capability",
            "https://support.wix.com/en/article/ideas",
            "feature_request",
            "feature_request",
        ),
    ]
    for title, url, article_type, expected in fixtures:
        assert map_article(title, url, article_type) == expected
