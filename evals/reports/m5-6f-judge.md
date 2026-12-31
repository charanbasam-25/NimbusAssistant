# Claim judge migration

**FAIL** — GPT-5.4 missed the migration gates. The default claim judge is `gpt-4o-2024-11-20`.

The audit selected 244 saved answers for GPT-5.4-2026-03-05 using the original claim audit prompt and rubric. Each answer counts once per input. A flag means at least one unsupported claim. The seven earlier expert answers were selected because GPT-4o-2024-11-20 flagged them.

| Effort | Agreement ≥95% | GPT-4o flags retained ≥9/12 | Owner matches ≥40/42 | Estimated USD |
| --- | ---: | ---: | ---: | ---: |
| none | 205/244 (84.02%) | 9/12 | 32/42 | $3.3555 |
| low | 184/233 (78.97%) | 10/12 | 30/42 | $3.8897 |

OpenAI returned HTTP 429 with an exhausted credit balance during the low-effort audit. The 233 completed comparisons include all 42 owner labels. Even if all 11 missing verdicts agreed, overall agreement would reach only 195/244 (79.92%). The missing cases include one prior flag, so the final count could reach 11/12. Both attempts independently failed the owner gate.

Missing low-effort verdicts in m5-6e-expert-claims include expert:108, expert:109, expert:112, expert:113, expert:121, expert:125, expert:135, expert:170, expert:195, expert:198 and expert:199.

Total estimated cost $7.2453. Rates per million tokens were $2.50 for input, $0.25 for cached input and $15 for output. Costs include recorded token usage from incomplete calls. Retries used the same effort and a 4,096-token limit.

## Effort none

| Input | Both supported | Only GPT-4o flagged | Only GPT-5.4 flagged | Both flagged | USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| [m5-6e-expert-claims](m5-6f-judge-m5-6e-expert-claims/README.md) | 163 | 3 | 27 | 2 | $2.7590 |
| [m4-1a-expert-claims-v2](m5-6f-judge-m4-1a-expert-claims-v2/README.md) | 0 | 0 | 0 | 7 | $0.1289 |
| [m4-1a-holdout-agreement](m5-6f-judge-m4-1a-holdout-agreement/README.md) | 33 | 0 | 9 | 0 | $0.4677 |

### Disagreements for owner review

| Input | Case | Flagged by | GPT-4o reason | GPT-5.4 reason |
| --- | --- | --- | --- | --- |
| m5-6e-expert-claims | expert:10 | GPT-5.4 | PayPal requires regional availability and a location check. | The source gives no cause for the missing option. |
| m5-6e-expert-claims | expert:102 | GPT-5.4 | Store payments require a plan that accepts payments. | The general rule leaves manual payments implicit. |
| m5-6e-expert-claims | expert:104 | GPT-5.4 | SEO changes give no guarantee of immediate removal. | The cited warning covers top placement only. |
| m5-6e-expert-claims | expert:11 | GPT-5.4 | The password reset steps describe an admin workflow. | The sign-in step specifies a Workspace account only. |
| m5-6e-expert-claims | expert:113 | GPT-5.4 | Billing country determines whether invoices include VAT. | The source excludes VAT from listed prices. |
| m5-6e-expert-claims | expert:115 | GPT-5.4 | ADI lists pages or sections and allows renaming. | The source also describes adding menu items. |
| m5-6e-expert-claims | expert:12 | GPT-5.4 | The menu normally displays pages unless hidden. | The workarounds leave the cause of the issue open. |
| m5-6e-expert-claims | expert:121 | GPT-4o | Switching providers covers future payments, leaving past funds unresolved. | The judge accepted the inference that completed funds stay put. |
| m5-6e-expert-claims | expert:132 | GPT-5.4 | Changes to a copy leave the original unaffected. | The passage omits copying content back to the original. |
| m5-6e-expert-claims | expert:146 | GPT-5.4 | A prior personal connection warrants clearing cookies. | The source leaves other reasons to clear cookies open. |
| m5-6e-expert-claims | expert:149 | GPT-5.4 | A backup allows experimentation without affecting the original. | The cited passage leaves the original's independence implicit. |
| m5-6e-expert-claims | expert:175 | GPT-5.4 | The product limits allow six options, 100 choices each and 1,000 variants. | Over 100 selections could exceed the per-option cap. |
| m5-6e-expert-claims | expert:180 | GPT-5.4 | Hidden items stay out of preview and the live site. | The live-site statement discusses visibility generally. |
| m5-6e-expert-claims | expert:196 | GPT-4o | The sources omit the developer permissions needed for Beam. | The answer correctly identifies the limits of the cited setup guidance. |
| m5-6e-expert-claims | expert:199 | GPT-5.4 | Editor X and Studio Editor explicitly offer a blank canvas. | The cited text leaves the Wix Editor comparison open. |
| m5-6e-expert-claims | expert:20 | GPT-5.4 | The refund instructions name the required control. | The source says click, while the answer says tap. |
| m5-6e-expert-claims | expert:30 | GPT-5.4 | The EIN rule covers specified business types. | The rule leaves switching business types unresolved. |
| m5-6e-expert-claims | expert:33 | GPT-5.4 | The judge supported the social image instructions. | The cited text cannot verify the search outcome for email. |
| m5-6e-expert-claims | expert:36 | GPT-5.4 | Shipping rates apply when selling products alongside services. | The cited condition lacks the wider Wix Bookings scope. |
| m5-6e-expert-claims | expert:46 | GPT-5.4 | The inability to select pages implies site-wide protection. | The page selection restriction leaves coverage unspecified. |
| m5-6e-expert-claims | expert:50 | GPT-4o | A page on the duplicate cannot be set directly on the original. | The judge accepted the home page steps and the duplication guidance. |
| m5-6e-expert-claims | expert:55 | GPT-5.4 | Traffic reports support analysis over time. | The source also covers analysis by time of day. |
| m5-6e-expert-claims | expert:6 | GPT-5.4 | The source distinguishes moving columns from moving items. | The instructions give no evidence of the user's actions. |
| m5-6e-expert-claims | expert:62 | GPT-5.4 | The dashboard supports invoice review. | Orders and Billing History also show invoices. |
| m5-6e-expert-claims | expert:63 | GPT-5.4 | Product Page customization includes button text. | The cited settings cover visibility and navigation. |
| m5-6e-expert-claims | expert:67 | GPT-5.4 | The source gives the payment form workaround. | The excerpt leaves the specific checkout symptom unclear. |
| m5-6e-expert-claims | expert:72 | GPT-5.4 | Wix directs account and payout questions to PayPal. | The referral covers payouts and refunds explicitly. |
| m5-6e-expert-claims | expert:74 | GPT-5.4 | The Layout settings allow arrows after selecting the slideshow. | Selecting the slideshow alone leaves the arrow setting open. |
| m5-6e-expert-claims | expert:85 | GPT-5.4 | New Premium and Studio plans qualify within 14 days. | The source leaves Premium Light eligibility unspecified. |
| m5-6e-expert-claims | expert:99 | GPT-5.4 | The source gives an edit-and-save workaround. | The passage omits the Booking email context. |
| m4-1a-holdout-agreement | WXR-14 | GPT-5.4 | The email confirms the connection is live. | Worldwide visibility can lag the email. |
| m4-1a-holdout-agreement | WXR-19 | GPT-5.4 | Copying and saved designs create separate instances. | The listed copy methods leave other reuse options open. |
| m4-1a-holdout-agreement | WXR-22 | GPT-5.4 | The desktop instructions imply a desktop-only form. | The mobile app exception leaves mobile browsers unaddressed. |
| m4-1a-holdout-agreement | WXR-23 | GPT-5.4 | Reassigning services satisfies the staffing requirement. | Staffing alone gives no guarantee of availability. |
| m4-1a-holdout-agreement | WXR-25 | GPT-5.4 | A second address implies mail works on both domains. | The alias description omits sending and receiving rights. |
| m4-1a-holdout-agreement | WXR-28 | GPT-5.4 | Fixed permissions imply visitors lack write access. | The cited examples cover specific collections and actions. |
| m4-1a-holdout-agreement | WXR-29 | GPT-5.4 | The reference warning supports updating linked fields. | The warning concerns deleting a collection. |
| m4-1a-holdout-agreement | WXR-37 | GPT-5.4 | Both flows use the same page for names and emails. | Shared fields leave the full form comparison open. |
| m4-1a-holdout-agreement | WXR-44 | GPT-5.4 | The quoted restrictions apply to class sessions. | The passages give no explicit exclusion for courses. |

### Owner disagreements

- WXR-14 · Owner PASS, GPT-5.4 FAIL.
- WXR-19 · Owner PASS, GPT-5.4 FAIL.
- WXR-22 · Owner PASS, GPT-5.4 FAIL.
- WXR-23 · Owner PASS, GPT-5.4 FAIL.
- WXR-25 · Owner PASS, GPT-5.4 FAIL.
- WXR-27 · Owner FAIL, GPT-5.4 PASS.
- WXR-28 · Owner PASS, GPT-5.4 FAIL.
- WXR-29 · Owner PASS, GPT-5.4 FAIL.
- WXR-37 · Owner PASS, GPT-5.4 FAIL.
- WXR-44 · Owner PASS, GPT-5.4 FAIL.

## Owner decision (2026-12-31)

gpt-5.4-2026-03-05 is not adopted as the claim judge. It was stricter than both gpt-4o and the owner: it flagged 27 extra expert answers and 9 owner-approved holdout answers, many for wording differences such as "tap" versus "click". The recorded claim audits keep gpt-4o-2024-11-20, which shuts down on 2027-01-14. The remaining milestones do not need a new claim audit. A successor judge needs its own calibration on a development set before any future audit.

## Effort low

| Input | Both supported | Only GPT-4o flagged | Only GPT-5.4 flagged | Both flagged | USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| [m5-6e-expert-claims](m5-6f-judge-m5-6e-expert-claims-low/README.md) | 143 | 1 | 37 | 3 | $3.1721 |
| [m4-1a-expert-claims-v2](m5-6f-judge-m4-1a-expert-claims-v2-low/README.md) | 0 | 0 | 0 | 7 | $0.1639 |
| [m4-1a-holdout-agreement](m5-6f-judge-m4-1a-holdout-agreement-low/README.md) | 31 | 0 | 11 | 0 | $0.5537 |

### Disagreements for owner review

| Input | Case | Flagged by | GPT-4o reason | GPT-5.4 reason |
| --- | --- | --- | --- | --- |
| m5-6e-expert-claims | expert:10 | GPT-5.4 | PayPal requires regional availability and a location check. | The source gives no cause for the missing option. |
| m5-6e-expert-claims | expert:101 | GPT-5.4 | Suspension can indicate expiration or a payment problem. | The source leaves the reseller-specific message unexplained. |
| m5-6e-expert-claims | expert:103 | GPT-5.4 | Mail providers screen messages for spam. | The source gives no explicit checklist for ruling out causes. |
| m5-6e-expert-claims | expert:104 | GPT-5.4 | SEO changes give no guarantee of immediate removal. | The cited warning covers top placement only. |
| m5-6e-expert-claims | expert:11 | GPT-5.4 | The password reset steps describe an admin workflow. | The sign-in step specifies a Workspace account only. |
| m5-6e-expert-claims | expert:115 | GPT-5.4 | ADI lists pages or sections and allows renaming. | The source also describes adding menu items. |
| m5-6e-expert-claims | expert:119 | GPT-5.4 | The verification instructions include phone calls. | The enablement list lacks a separate phone call option. |
| m5-6e-expert-claims | expert:12 | GPT-5.4 | The menu normally displays pages unless hidden. | The workarounds leave the cause of the issue open. |
| m5-6e-expert-claims | expert:122 | GPT-5.4 | Pausing preserves credits and payments remain nonrefundable. | The source states the pause and refund rules separately. |
| m5-6e-expert-claims | expert:144 | GPT-5.4 | Wix Editor sites are becoming more responsive. | The source leaves default responsiveness unspecified. |
| m5-6e-expert-claims | expert:145 | GPT-5.4 | Wix Pro Gallery cannot be copied. | The limitation alone leaves the observed behavior unexplained. |
| m5-6e-expert-claims | expert:146 | GPT-5.4 | A prior personal connection warrants clearing cookies. | The source leaves other reasons to clear cookies open. |
| m5-6e-expert-claims | expert:149 | GPT-5.4 | A backup allows experimentation without affecting the original. | The cited passage leaves the original's independence implicit. |
| m5-6e-expert-claims | expert:151 | GPT-5.4 | Password protection can lead to a 403 error. | The passage omits the Google Search Console context. |
| m5-6e-expert-claims | expert:166 | GPT-5.4 | Publishing makes the finished site available online. | The source gives no explicit build-and-finish step. |
| m5-6e-expert-claims | expert:171 | GPT-5.4 | Persistent incognito issues warrant contacting support. | The cited rule covers live-site issues. |
| m5-6e-expert-claims | expert:175 | GPT-5.4 | The product limits allow six options, 100 choices each and 1,000 variants. | Over 100 selections could exceed the per-option cap. |
| m5-6e-expert-claims | expert:178 | GPT-5.4 | Mobile optimization can change alignment and structure. | The text example leaves other elements and shifts unspecified. |
| m5-6e-expert-claims | expert:180 | GPT-5.4 | Hidden items stay out of preview and the live site. | The live-site statement discusses visibility generally. |
| m5-6e-expert-claims | expert:24 | GPT-5.4 | Verification may require additional cooperation. | The source leaves this account's status uncertain. |
| m5-6e-expert-claims | expert:26 | GPT-5.4 | A missing plan may be linked to another account or site. | The source leaves the reason for a missing subscription open. |
| m5-6e-expert-claims | expert:30 | GPT-5.4 | The EIN rule covers specified business types. | The rule leaves switching business types unresolved. |
| m5-6e-expert-claims | expert:33 | GPT-5.4 | The judge supported the social image instructions. | The cited text cannot verify the search outcome for email. |
| m5-6e-expert-claims | expert:36 | GPT-5.4 | Shipping rates apply when selling products alongside services. | The cited condition lacks the wider Wix Bookings scope. |
| m5-6e-expert-claims | expert:46 | GPT-5.4 | The inability to select pages implies site-wide protection. | The page selection restriction leaves coverage unspecified. |
| m5-6e-expert-claims | expert:5 | GPT-5.4 | Pricing Plans can bundle discounted services. | A plan coupon discounts the plan purchase itself. |
| m5-6e-expert-claims | expert:50 | GPT-4o | The source gives no direct way to use a page from the duplicate. | The judge accepted the steps for setting an existing page as home. |
| m5-6e-expert-claims | expert:55 | GPT-5.4 | Traffic reports support analysis over time. | The source also covers analysis by time of day. |
| m5-6e-expert-claims | expert:6 | GPT-5.4 | The source distinguishes moving columns from moving items. | The instructions give no evidence of the user's actions. |
| m5-6e-expert-claims | expert:61 | GPT-5.4 | Unpublishing removes public access. | The cited steps omit the ADI product label. |
| m5-6e-expert-claims | expert:67 | GPT-5.4 | The source gives the payment form workaround. | The excerpt leaves the specific checkout symptom unclear. |
| m5-6e-expert-claims | expert:72 | GPT-5.4 | Wix directs account and payout questions to PayPal. | The referral covers payouts and refunds explicitly. |
| m5-6e-expert-claims | expert:74 | GPT-5.4 | The Layout settings allow arrows after selecting the slideshow. | Selecting the slideshow alone leaves the arrow setting open. |
| m5-6e-expert-claims | expert:75 | GPT-5.4 | The payment instructions cover Wix Payments refunds. | The recurring plan example has a narrower scope. |
| m5-6e-expert-claims | expert:82 | GPT-5.4 | The source gives the Canadian card rate. | The source gives no instruction to verify other fees separately. |
| m5-6e-expert-claims | expert:85 | GPT-5.4 | New Premium and Studio plans qualify within 14 days. | The source leaves Premium Light eligibility unspecified. |
| m5-6e-expert-claims | expert:97 | GPT-5.4 | Mobile customers go to the Cart page. | The redirect applies to the success pop-up case. |
| m5-6e-expert-claims | expert:99 | GPT-5.4 | The source gives an edit-and-save workaround. | The passage omits the Booking email context. |
| m4-1a-holdout-agreement | WXR-12 | GPT-5.4 | Specific members and role selection restrict the page. | The steps leave other possible requirements open. |
| m4-1a-holdout-agreement | WXR-14 | GPT-5.4 | The email confirms the connection is live. | Worldwide visibility can lag the email. |
| m4-1a-holdout-agreement | WXR-19 | GPT-5.4 | Copying and saved designs create separate instances. | The listed copy methods leave other reuse options open. |
| m4-1a-holdout-agreement | WXR-22 | GPT-5.4 | The desktop instructions imply a desktop-only form. | The mobile app exception leaves mobile browsers unaddressed. |
| m4-1a-holdout-agreement | WXR-23 | GPT-5.4 | Reassigning services satisfies the staffing requirement. | Staffing alone gives no guarantee of availability. |
| m4-1a-holdout-agreement | WXR-24 | GPT-5.4 | Wix Business Email provides the reset steps. | The source omits the mailbox purchase condition. |
| m4-1a-holdout-agreement | WXR-25 | GPT-5.4 | A second address implies mail works on both domains. | The alias description omits sending and receiving rights. |
| m4-1a-holdout-agreement | WXR-28 | GPT-5.4 | Fixed permissions imply visitors lack write access. | The cited examples cover specific collections and actions. |
| m4-1a-holdout-agreement | WXR-29 | GPT-5.4 | The source lists checks for connected content. | The combined conclusion about field deletion exceeds the source. |
| m4-1a-holdout-agreement | WXR-37 | GPT-5.4 | Both flows use the same page for names and emails. | Shared fields leave the full form comparison open. |
| m4-1a-holdout-agreement | WXR-44 | GPT-5.4 | The quoted restrictions apply to class sessions. | The passages give no explicit exclusion for courses. |

### Owner disagreements

- WXR-12 · Owner PASS, GPT-5.4 FAIL.
- WXR-14 · Owner PASS, GPT-5.4 FAIL.
- WXR-19 · Owner PASS, GPT-5.4 FAIL.
- WXR-22 · Owner PASS, GPT-5.4 FAIL.
- WXR-23 · Owner PASS, GPT-5.4 FAIL.
- WXR-24 · Owner PASS, GPT-5.4 FAIL.
- WXR-25 · Owner PASS, GPT-5.4 FAIL.
- WXR-27 · Owner FAIL, GPT-5.4 PASS.
- WXR-28 · Owner PASS, GPT-5.4 FAIL.
- WXR-29 · Owner PASS, GPT-5.4 FAIL.
- WXR-37 · Owner PASS, GPT-5.4 FAIL.
- WXR-44 · Owner PASS, GPT-5.4 FAIL.
