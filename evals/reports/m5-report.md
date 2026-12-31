# M5 · Agentic chat in the API and UI (Wix)

M5.1–M5.5 runs used gpt-4.1-mini-2025-04-14. M5.6 moved serving to gpt-5.4-2026-03-05 with a gpt-5.4-mini-2026-03-17 router because the old models shut down on 2027-01-14. Development sets were used for tuning; check sets were run as stated below.

## Results

| Item | Change | Evidence | Result |
|---|---|---|---|
| M5.1a | Per-tenant answer_flow, cascade inside the agentic graph, speculative router and direct answer on first turns | m5-1a-* | Passed on iteration 3: expert gold-cited 72.0%, p95 5.14 s; multi-turn v1.1 28/30; cost +41% vs cascade |
| M5.1b | /v1/chat, resume and reload with owner-bound threads, kill switch, stateless guests | m5-1b-smoke | Live smoke passed: question, follow-up, ticket, approval, reject, 0 writes; latency 3.5–9.4 s |
| M5.2 | NDJSON streaming for chat and resume; in_progress on reload | tests | Public step and tool events only (tool name and ok, no arguments or results); real HTTP status for errors before the first event; disconnects release the thread lock |
| M5.3a | One ticket write path per tenant | tests | Agentic tenants submit only through chat approval; the form confirm returns 409 for them |
| M5.3b–f | Chat UI: streaming steps and receipts, offer and approval cards, sources beside each answer, formatted answers, loading shimmer, light and dark themes, Content-Security-Policy | review/ui-*.png | Text contrast at least 4.5:1; 360 px wide and up; DOM built with textContent only |
| M5.3d | Live-check fixes and conversation edge cases | m5-3d-*, ticket-switch-* | See below |
| M5.3g | Configurable guest workspace (NIMBUS_GUEST_TENANT, default nimbus-cloud) | tests, review/ui-empty.png | With wix, signed-out visitors get Wix public articles only, never Nimbus Cloud passages; v1 guest evals unchanged by default |
| M5.3h | Help-centre home page with announcement, topics and an assistant launcher; chat embedded in a panel | review/ui-home*.png | Panel reuses /chat in embed mode; same-origin messaging only; question text never in URLs |
| M5.4 | Phoenix tracing (off by default) and a Grafana operations dashboard | review/trace-ticket.png, review/grafana-ops.png, tests | Spans for turns, nodes, LLM calls, tools and retrieval; attribute allowlist; no user text by default; PII canary absent. Trace screenshot captured manually by the owner from the Phoenix UI during a live Wix ticket conversation (trace 51401df0, 5.1 s, router and speculative_direct in parallel). |
| M5.6 | Model migration: answers, research and tickets on gpt-5.4-2026-03-05; router on gpt-5.4-mini-2026-03-17 with effort low; other-user ticket rule | m5-6-*, m5-6b-router, m5-6c, m5-6d, m5-6e-* | Accepted by the owner with two missed gates on the second test use: holdout 33/41 (gate 35), tickets 55/60 (gate 56). Expert 70.5%, multi-turn 27/30, router dev 93.1%, claim audit 2.6% unsupported, smoke passed; 0 unapproved writes in every run. Cost about 5× the old setup; the gpt-5.4 claim judge failed calibration (owner agreement 32/42), so recorded audits keep gpt-4o |

## Conversation edge cases (M5.3d)

Found in a manual live check and a code audit. Each fix has tests.

- A ticket request without details asks what is wrong instead of declining.
- Ticket state resets after submit, decline, expiry or a failed write, so a second ticket in the same thread works. Expired drafts are rebuilt.
- A new message while a ticket offer is pending declines the offer. While an approval is pending, it is blocked with a hint. 409 responses carry busy, pending or no_pending.
- Chat accepts one-character replies such as "no". The answer endpoints keep the 3-character minimum.
- "Cancel", "never mind" and similar phrases end a ticket in progress without writing.
- Explicit ticket requests such as "File a ticket about my store" go straight to the ticket node.
- A question about a pending field gets the field hint and the same question again.
- A different question during a ticket pauses it; "continue my ticket" resumes it.

## Ticket switch evaluation (24 cases: 16 dev, 8 check)

| Run | Stayed in ticket | Left for the new question | Resume |
|---|---|---|---|
| Dev baseline, before the change | 7/7 | 0/6 | Failed |
| Dev, 3 runs after all fixes | 9/9 each (100%) | 6/7 each (85.7%) | Passed |
| Check run 2, after a setup-routing fix | 4/4 | 3/4 | — |

The gate was dev continue at least 95% and exit at least 90%. Continue passed; exit missed by one case. TS-12 ("How do I add a contact form?" during an editor ticket) was routed as create_ticket on all three runs. The check split ran twice. The first run excluded 3 of 8 cases because their setups never started a ticket. The second ran after fixing that routing, with the reply-handling code unchanged. Neither check run had a false exit.

## Regressions

| Set | Before M5.3d | After |
|---|---|---|
| Hybrid tickets | 58/60 | 58/60 (WT-17, WT-30 fail), 0 unapproved writes |
| Multi-turn v1.1 | 28/30 | 28/30 (MT-11, MT-13 miss gold@5) |

## Other changes

- The Nimbus Cloud answer budget rose from 240 to 512 tokens because guest code answers were cut off and withheld. The v1 runner pins 240, so v1 baselines stay comparable.
- The guest refund suggestion was replaced. Refund policies are regional and guests see public documents only.

## Disclosures and limits

- TS-12 and TS-22: after a ticket question the router treats a how-to question as part of the ticket (TS-12), and it labelled an Instagram question off-topic (TS-22). A router prompt change needs the router and multi-turn sets re-run, so it moves to M5.5.
- The ticket-switch runner stubs retrieval and answer text. It measures routing and ticket state only.
- UI evidence is screenshots with offline fixtures plus one manual live pass on 2026-12-29 (13 steps, all passed). There are no automated browser tests in CI.
- A single field on the approval card cannot be edited; the user cancels and starts again.
- Ticket descriptions can still repeat "Please open a ticket…" (M4.0c, deferred).
