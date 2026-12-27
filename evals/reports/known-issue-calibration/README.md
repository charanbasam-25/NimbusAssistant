# WixQA known-issue calibration

Local BGE-M3 cosine search ranked guest-visible Wix issues by their best chunk.
The gate shows up to two articles at or above the threshold.
Synthetic positives and pooled expert and simulated negatives were each sorted by
SHA-256 of the question. The first half went to dev and the rest to test.

Precision counts correct articles among all shown. Recall counts positives with
a gold article shown. The false-positive rate counts negatives with any article shown.
A threshold showing zero articles scores zero precision.

At **0.72**, the lowest threshold reaching 90% dev precision, test precision was **91.4%** (32/35) and recall was **100.0%** (32/32). False positives occurred on 3 of 200 negatives.

## Development sweep

| Threshold | Precision | Recall | False-positive rate |
| ---: | ---: | ---: | ---: |
| 0.30 | 6.71% | 100.00% | 100.00% |
| 0.31 | 6.71% | 100.00% | 100.00% |
| 0.32 | 6.71% | 100.00% | 100.00% |
| 0.33 | 6.71% | 100.00% | 100.00% |
| 0.34 | 6.71% | 100.00% | 100.00% |
| 0.35 | 6.71% | 100.00% | 100.00% |
| 0.36 | 6.72% | 100.00% | 100.00% |
| 0.37 | 6.72% | 100.00% | 100.00% |
| 0.38 | 6.74% | 100.00% | 100.00% |
| 0.39 | 6.74% | 100.00% | 100.00% |
| 0.40 | 6.77% | 100.00% | 99.50% |
| 0.41 | 6.83% | 100.00% | 98.50% |
| 0.42 | 6.83% | 100.00% | 98.50% |
| 0.43 | 6.87% | 100.00% | 97.50% |
| 0.44 | 6.89% | 100.00% | 97.50% |
| 0.45 | 6.90% | 100.00% | 97.50% |
| 0.46 | 7.01% | 100.00% | 97.00% |
| 0.47 | 7.18% | 100.00% | 95.00% |
| 0.48 | 7.31% | 100.00% | 94.50% |
| 0.49 | 7.56% | 100.00% | 93.50% |
| 0.50 | 7.91% | 100.00% | 88.50% |
| 0.51 | 8.40% | 100.00% | 86.00% |
| 0.52 | 9.23% | 100.00% | 79.00% |
| 0.53 | 9.87% | 100.00% | 73.00% |
| 0.54 | 10.92% | 100.00% | 66.50% |
| 0.55 | 11.92% | 100.00% | 60.50% |
| 0.56 | 13.84% | 100.00% | 50.50% |
| 0.57 | 15.58% | 100.00% | 45.00% |
| 0.58 | 18.45% | 100.00% | 39.50% |
| 0.59 | 21.09% | 100.00% | 35.50% |
| 0.60 | 24.60% | 100.00% | 29.00% |
| 0.61 | 30.10% | 100.00% | 23.50% |
| 0.62 | 38.27% | 100.00% | 17.00% |
| 0.63 | 45.59% | 100.00% | 12.50% |
| 0.64 | 52.54% | 100.00% | 10.00% |
| 0.65 | 58.49% | 100.00% | 8.50% |
| 0.66 | 73.81% | 100.00% | 4.00% |
| 0.67 | 83.78% | 100.00% | 2.50% |
| 0.68 | 83.78% | 100.00% | 2.50% |
| 0.69 | 83.78% | 100.00% | 2.50% |
| 0.70 | 83.78% | 100.00% | 2.50% |
| 0.71 | 88.57% | 100.00% | 1.50% |
| 0.72 | 93.55% | 93.55% | 1.00% |
| 0.73 | 93.10% | 87.10% | 1.00% |
| 0.74 | 96.43% | 87.10% | 0.50% |
| 0.75 | 96.00% | 77.42% | 0.50% |
| 0.76 | 95.83% | 74.19% | 0.50% |
| 0.77 | 95.83% | 74.19% | 0.50% |
| 0.78 | 100.00% | 70.97% | 0.00% |
| 0.79 | 100.00% | 64.52% | 0.00% |
| 0.80 | 100.00% | 48.39% | 0.00% |
| 0.81 | 100.00% | 35.48% | 0.00% |
| 0.82 | 100.00% | 25.81% | 0.00% |
| 0.83 | 100.00% | 19.35% | 0.00% |
| 0.84 | 100.00% | 16.13% | 0.00% |
| 0.85 | 100.00% | 3.23% | 0.00% |
| 0.86 | 0.00% | 0.00% | 0.00% |
| 0.87 | 0.00% | 0.00% | 0.00% |
| 0.88 | 0.00% | 0.00% | 0.00% |
| 0.89 | 0.00% | 0.00% | 0.00% |
| 0.90 | 0.00% | 0.00% | 0.00% |

## Highest-scoring negatives across both splits

- 0.7722 · I couldn’t link PayPal to my site because the option to connect to PayPal was not available. I confirmed that I have a PayPal Business account and adjusted my business location in the Wix dashboard. — Unable to Connect PayPal to Wix Hotels
- 0.7572 · I need to delete a business email address that is no longer in use and change my Wix account email back to the original one — Wix Stores Notification Emails are Sent to Previous Business Email Address (Includes Workaround)
- 0.7404 · My emails sent through Wix Email Marketing are being marked as spam or not received by clients, leading to delivery issues. — Issues With Wix Automations, Email Marketing, and Email Deliverability for Multiple Services
- 0.7378 · Im troubleshooting why my automated email isnt being sent after a form submission. Ive confirmed that Ive checked the automation statistics. — Wix Booking Email Confirmation Not Being Sent
- 0.7297 · how do I unsync and resync my Google Calendar with Wix Bookings — Unable to Sync Apple Calendar to Wix Bookings
- 0.7154 · What should I do if I'm having issues making a payment for a Wix service? — Issues With Multiple Wix Services
- 0.7121 · I would like to know how to customize the content in automated emails for Wix Bookings (confirmation, cancellation and reminders for users) — Wix Booking Email Confirmation Not Being Sent
- 0.7103 · how can I change my Wix account email address — Wix Stores Notification Emails are Sent to Previous Business Email Address (Includes Workaround)
- 0.7063 · I would like to know how to customize the text in automated emails for Wix Bookings (confirmation, cancellation and reminders for users) — Wix Booking Email Confirmation Not Being Sent
- 0.7052 · need to purchase another email address from Wix — Wix Stores Notification Emails are Sent to Previous Business Email Address (Includes Workaround)
