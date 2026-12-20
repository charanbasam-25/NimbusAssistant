# Locked Wix holdout v2 — owner review and judge agreement

The owner labeled the 40 answerable cases **39 PASS, 1 FAIL (97.5%)** and
all four decline controls **PASS**. The locked data and labels remain intact.
[Owner labels](owner-labels.csv)

## Judge agreement

The pinned local v4 judge used the same claim-array schema as the expert retry,
with concise claim formatting. It evaluates faithfulness of cited claims.
Owner labels also reflect whether the answer addresses the request and any
case-design notes. Agreement is descriptive, with one owner failure in the set.

| Cohort | Owner-labeled | Usable judge verdicts | Agreement | Invalid | Withheld |
| --- | ---: | ---: | ---: | ---: | ---: |
| Answerable | 40 | 38 | 37/38 (97.4%) | 0 | 2 |
| Decline controls | 4 | 4 | 4/4 (100.0%) | 0 | 0 |

WXR-03, WXR-06 were withheld by the answer release checks. Their owner
labels count in the human totals. Agreement uses delivered answers with usable
judge verdicts. Decline controls are shown separately because citation
faithfulness covers a different question from correctly declining private or
live account requests. [Per-case verdicts and coverage](owner-judge-agreement-cases.jsonl)

### Disagreements

- WXR-27 · Owner FAIL, judge PASS.

## WXR-27 and proposed replacement

The owner marked WXR-27 FAIL and requested a replacement. Citation [3] in the
saved answer explicitly says each account's data stays with the host where the
account was registered. The title describes external email to Workspace, so a
question that avoids generalizing about migrations is easier to review. The
original FAIL remains in the locked result.

**Replacement for the next packet revision.** My Wix Google Workspace email
subscription was already canceled after a failed renewal. What does the Wix
guide say I must do to get the subscription back? Required fact: repurchase
the business email subscription. The proposed article ID
`a6b007316074e7d8740bc1c7e5ad35e82991276b238f90cbbb5abb35462afea0`
was outside the sampled development, simulated, expert, and locked gold sets.
[Google Workspace renewal payment failures](https://support.wix.com/en/article/google-workspace-renewal-payment-failures-for-your-business-email)
