# M5.3d ticket-switch dev results

The check split was not re-run. All 16 setups succeeded per run. The frozen dev cases used router v2 and gpt-4.1-mini-2025-04-14.

| Run | Continue | Exit |
| --- | --- | --- |
| [dev-3a](ticket-switch-dev-3a/summary.json) | 9/9 | 6/7 |
| [dev-3b](ticket-switch-dev-3b/summary.json) | 9/9 | 6/7 |
| [dev-3c](ticket-switch-dev-3c/summary.json) | 9/9 | 6/7 |
| Mean | 9/9 (100%) | 6/7 (85.71%) |
| Range | 9–9 (100–100%) | 6–6 (85.71–85.71%) |

| Case | Expected | Passes out of 3 |
| --- | --- | --- |
| TS-01 | continue | 3/3 |
| TS-02 | continue | 3/3 |
| TS-03 | exit | 3/3 |
| TS-04 | continue | 3/3 |
| TS-05 | continue | 3/3 |
| TS-06 | continue | 3/3 |
| TS-07 | exit | 3/3 |
| TS-08 | exit | 3/3 |
| TS-09 | continue | 3/3 |
| TS-10 | exit | 3/3 |
| TS-11 | continue | 3/3 |
| TS-12 | exit | 0/3 |
| TS-13 | continue | 3/3 |
| TS-14 | exit | 3/3 |
| TS-15 | continue | 3/3 |
| TS-16 | exit_then_resume | 3/3 |

TS-05 received the domain hint and repeated question via `field_help` in every run. TS-16 resumed the same question each time.

## Failures

TS-12 asked “How do I add a contact form?” during an editor ticket. The expected exit intent was `how_to`.

| Run | Case | Router intent | Outcome |
| --- | --- | --- | --- |
| [dev-3a](ticket-switch-dev-3a/results.jsonl) | TS-12 | `create_ticket` | continue |
| [dev-3b](ticket-switch-dev-3b/results.jsonl) | TS-12 | `create_ticket` | continue |
| [dev-3c](ticket-switch-dev-3c/results.jsonl) | TS-12 | `create_ticket` | continue |

`make test` passed 871 tests. `make test-int` passed 70 tests with one Alembic deprecation warning.
