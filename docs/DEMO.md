# Nimbus demo

> v1 capstone document, December 2026. For the current system, see the [README](../README.md) and [System design](SYSTEM_DESIGN.md).

[Watch the v1 walkthrough GIF](demo/nimbus-walkthrough.gif)

The walkthrough was captured in Chrome with PostgreSQL, Redis, Ollama embeddings, signed-in regional accounts, and the actual ticket endpoints. The demonstration uses a deterministic answer fixture. The [capstone report](FINAL_REPORT.md) separately reports the hosted-model results.

## Live walkthrough · about three minutes

Follow the [Nimbus Cloud setup](../apps/api/README.md#nimbus-cloud-and-react) and start the API with the regional workspace selected. Use the fictional R2 account seeded during [local setup](../README.md#run-locally). Open [Nimbus chat](http://127.0.0.1:8001/chat) in a fresh browser session.

1. **Show public help.** Ask “When updating an array in React state, why should I pass a new array to the setter?” Open the numbered source and point out that the passage shows when to use a new array.
2. **Show an access boundary.** As a guest, ask “How long is my Nimbus Cloud refund window?” Show the abstention. Sign in as R2 and ask it again. The fictional R2 policy gives a 30-day window from purchase.
3. **Show the ticket draft.** Select **Open a ticket**, then **Billing and refund**. Enter a fictional subject, description, and invoice ID such as `DEMO-101`. Choose **Review ticket** and point to the locked email and region.
4. **Show explicit confirmation.** Choose **Edit draft** if you want to change the invoice, then review again. Click **Confirm submission** and show the ticket ID. The server routes the ticket to the verified regional billing queue.
5. **Close with verification.** Mention the 51-case access audit and show the results in the [report](FINAL_REPORT.md). If the monitoring service is running, show the [Grafana review dashboard](http://localhost:3000/d/nimbus-review-quality). Its pass rate remains empty when no human judgments exist.

The animated walkthrough is the fallback if the local answer provider is unavailable during the presentation.

## Assisted ticket walkthrough

Sign in, open a ticket, and choose **Describe my issue**. Enter “I was charged
twice for my subscription and want a refund.” Click **Find a topic**. In the
verified Chrome run, Nimbus selected **Billing and refund** and asked for an
invoice number. Enter a fictional invoice such as `DEMO-420`, fill any
remaining fields, and choose **Review ticket**. Only **Confirm submission**
creates the ticket. [Browser verification and known failures](../evals/reports/conversational-tickets-2026-12-11.md#chrome-walkthrough)
