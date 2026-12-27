# M4.4b cross-tenant leak audit

**44 checks, 0 leaks, 0 failures.**

Two signed tenants in the same region used local Postgres and Redis, fixture vectors and fake models. Each read had to return the caller's CANARY- marker and exclude the other tenant's marker. Foreign IDs required a refusal. Deletion compared the other tenant's stored records before and after the request.

| Direction | Surface | Checks | Leaks | Failures | Refusal |
| --- | --- | ---: | ---: | ---: | --- |
| A → B | Retrieval keyword | 1 | 0 | 0 | none |
| A → B | Retrieval dense | 1 | 0 | 0 | none |
| A → B | Retrieval bm25 | 1 | 0 | 0 | none |
| A → B | Retrieval hybrid | 1 | 0 | 0 | none |
| A → B | Answers | 1 | 0 | 0 | none |
| A → B | Known issues (dense) | 1 | 0 | 0 | none |
| A → B | Known issues (tool) | 1 | 0 | 0 | none |
| A → B | Known issues (tool fallback) | 1 | 0 | 0 | none |
| A → B | Ticket list | 1 | 0 | 0 | none |
| A → B | Ticket status | 1 | 0 | 0 | none |
| A → B | Ticket query | 1 | 0 | 0 | none |
| A → B | Read article | 1 | 0 | 0 | not found |
| A → B | Draft get | 1 | 0 | 0 | 404 |
| A → B | Draft patch | 1 | 0 | 0 | 404 |
| A → B | Draft follow-up | 1 | 0 | 0 | 404 |
| A → B | Draft confirm | 1 | 0 | 0 | 404 |
| A → B | Thread resume | 1 | 0 | 0 | owner or tenant mismatch |
| A → B | Approval resume | 1 | 0 | 0 | owner or tenant mismatch |
| A → B | Feedback | 1 | 0 | 0 | 404 |
| A → B | Admin trace review | 1 | 0 | 0 | none |
| A → B | Admin trace judgment | 1 | 0 | 0 | 404 |
| A → B | Forget me | 1 | 0 | 0 | none |
| B → A | Retrieval keyword | 1 | 0 | 0 | none |
| B → A | Retrieval dense | 1 | 0 | 0 | none |
| B → A | Retrieval bm25 | 1 | 0 | 0 | none |
| B → A | Retrieval hybrid | 1 | 0 | 0 | none |
| B → A | Answers | 1 | 0 | 0 | none |
| B → A | Known issues (dense) | 1 | 0 | 0 | none |
| B → A | Known issues (tool) | 1 | 0 | 0 | none |
| B → A | Known issues (tool fallback) | 1 | 0 | 0 | none |
| B → A | Ticket list | 1 | 0 | 0 | none |
| B → A | Ticket status | 1 | 0 | 0 | none |
| B → A | Ticket query | 1 | 0 | 0 | none |
| B → A | Read article | 1 | 0 | 0 | not found |
| B → A | Draft get | 1 | 0 | 0 | 404 |
| B → A | Draft patch | 1 | 0 | 0 | 404 |
| B → A | Draft follow-up | 1 | 0 | 0 | 404 |
| B → A | Draft confirm | 1 | 0 | 0 | 404 |
| B → A | Thread resume | 1 | 0 | 0 | owner or tenant mismatch |
| B → A | Approval resume | 1 | 0 | 0 | owner or tenant mismatch |
| B → A | Feedback | 1 | 0 | 0 | 404 |
| B → A | Admin trace review | 1 | 0 | 0 | none |
| B → A | Admin trace judgment | 1 | 0 | 0 | 404 |
| B → A | Forget me | 1 | 0 | 0 | none |
