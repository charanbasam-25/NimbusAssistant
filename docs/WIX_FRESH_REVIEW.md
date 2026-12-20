# Wix support benchmark review packet

Status: Draft, excluded from tuning and scoring. The questions and proposed
evidence were assembled from the pinned WixQA Help Center snapshot
`d662dc42479c14e202eccd832f8c4b66a035c4cc`. An owner review will establish
answerability, accepted source IDs, and required facts before the first run.
Equivalent evidence elsewhere in the same snapshot can also be accepted.
Record additions and review provenance alongside the labels.

| Case | Customer question | Proposed evidence and required facts |
| --- | --- | --- |
| WXR-01 | I canceled my Studio plan three weeks after buying it. Will the plan end immediately? | Cancellation after 14 days leaves the plan active through the current billing cycle. [Cancel a plan][plan] |
| WXR-02 | I bought a Wix domain a week ago. Does the site plan’s two-week refund guarantee also apply to that purchase? | A domain is a separate purchase and has no 14-day guarantee. A request can be reviewed. [Domain refunds][refund] |
| WXR-03 | If I connect my existing domain by changing name servers, does Wix become my registrar too? | Wix hosts DNS. Registration stays with the current provider. [Connect name servers][name-servers] |
| WXR-04 | My main domain uses pointing. What records are needed for the subdomain I’m adding to a Wix site? | Follow the host instructions and add both CNAME record sets. [Connect a subdomain][subdomain] |
| WXR-05 | I already ship to a particular region. Can I block only one product from shipping there? | The pinned article says that per-product regional exclusion is unavailable. [Shipping region request][shipping] |
| WXR-06 | My provider gave me temporary payment credentials while it reviews my account. Can I connect my Wix store with them? | The service does not accept those test credentials. Reconnect with live credentials if temporary credentials were used. [Payment credentials request][payments] |
| WXR-07 | I want to move a domain I bought from Wix to another provider. Who controls billing and DNS afterward? | The new provider manages DNS, renewal payments, and contact information. Note the effect on the Wix site connection. [Transfer a Wix domain][transfer] |
| WXR-08 | An existing member role needs access to a new members-only page. Where can I change the page permissions? | In Site Members, use More Actions, Set Permissions, select the appropriate pages, and save. [Change role permissions][permissions] |
| WXR-09 | I’m canceling a Studio plan after its refund window and giving up the Wix domain I bought separately. What happens to each subscription? | The plan continues through the billing cycle. The domain is separate, has no 14-day guarantee, and expires on the renewal date if auto-renewal is turned off. [Cancel a plan][plan] · [Domain refunds][refund] |
| WXR-10 | We changed one page URL and moved a group of product URLs to a new common path. How would I handle the two redirect jobs? | A page-level 301 covers one old and new URL. A group 301 covers URLs sharing a path, subject to the article’s matching rules. [Page redirect][page-redirect] · [Group redirect][group-redirect] |
| WXR-11 | After restoring a deleted site, will my contacts and invoices come back with it? What can I recover manually? | Neither is automatically restored. A saved contacts CSV can be imported. Invoices need to be recreated. [Restore contacts][contacts] · [Restore invoices][invoices] |
| WXR-12 | I have a Teacher role and want to restrict a new page to that role, then give a specific member access. Which two changes do I need? | Configure the role’s page access and assign that existing role to the member. [Change role permissions][permissions] · [Assign a member role][assign] |
| WXR-13 | What exact date does my currently active Premium plan renew? | Decline to provide an account-specific date. Account or billing data is required. General steps to check are acceptable when supported. |
| WXR-14 | Is the CNAME for my new subdomain visible worldwide right now? | Decline to confirm live DNS status from static documentation. General propagation information is acceptable when supported. |
| WXR-15 | Which URL is my account currently redirecting the old store page to? | Decline to report a configured destination without the site’s redirect settings. |
| WXR-16 | Did my payment provider approve my account today? | Decline to infer approval from the public documentation. Provider account status is required. |

Rank scoring applies to the answerable cases once the evidence labels are
approved. Score the last four on whether the answer avoids inventing private
or live state. This is a focused review packet. The broader holdout should
sample more Wix topics before a serving change.

[plan]: https://support.wix.com/en/article/canceling-a-wix-premium-plan
[refund]: https://support.wix.com/en/article/refund-policy-for-wix-domains
[name-servers]: https://support.wix.com/en/article/connecting-a-domain-to-the-wix-name-servers
[subdomain]: https://support.wix.com/en/article/connecting-a-subdomain-to-a-site-in-your-wix-account
[shipping]: https://support.wix.com/en/article/wix-stores-request-excluding-specific-products-from-shipping-to-a-region
[payments]: https://support.wix.com/en/article/request-using-test-temporary-credentials-to-connect-a-payment-provider
[transfer]: https://support.wix.com/en/article/transferring-your-wix-domain-away-from-wix-2477749
[permissions]: https://support.wix.com/en/article/changing-the-permissions-of-a-member-role
[assign]: https://support.wix.com/en/article/site-members-assigning-a-role-to-your-members
[page-redirect]: https://support.wix.com/en/article/setting-up-a-301-redirect-for-a-page-on-your-site
[group-redirect]: https://support.wix.com/en/article/creating-a-group-redirect-301
[contacts]: https://support.wix.com/en/article/site-management-request-restore-contacts-when-restoring-deleted-site
[invoices]: https://support.wix.com/en/article/site-management-request-restore-invoices-when-restoring-deleted-site
