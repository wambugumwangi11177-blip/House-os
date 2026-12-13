# House OS · household operations

Start from **Home**. Open **Inbox** for decisions, **Household book** to add records, or **Steward** for a briefing. Use **Team** to add a named account. Sign in with the household code, Team, the exact sign-in name and the assigned PIN. The original home leaves the code blank.

## A two-minute walkthrough

Open [Acacia House](https://house-web-production-c88c2197.up.railway.app/?demo=1). No PIN is required. Use fictional details only.

1. Review the low milk supply and the grocery draft. Choose **Approve · I'll shop**.
2. Switch to helper, open **Receive delivery**, record prices and mark received. Check the new stock level.
3. Switch to owner. Review the KES 450 transport claim in **Inbox**. See how approval changes **Steward → Finance**. Compare prices and check the activity timeline.
4. Use **Scenarios** to preview a guest meal. Send the proposal to the inbox, then approve to generate tasks and shopping shortfalls. A shopping draft still needs its own approval.

The demo uses 60 days of sample transactions. Switching roles preserves the sample. Refresh creates a fresh copy. Each session is isolated from the registry, jobs and backups. Sessions last up to one hour on one process, with the oldest evicted above 32. Restarting the server clears sessions. Uploads, provider messaging and live account administration are disabled there.

## Scope and limits

| Area | Available in this release | Limits |
|---|---|---|
| Dashboard | Household tools, alerts and role-specific inbox | Layout follows permissions |
| Stock | Usage rates, expiry batches, reorder points and counts | Differences require human review |
| Shopping | Order ceilings, price requirements, weekly spend and pending commitments | Estimates depend on price coverage |
| Suppliers | Delivered cost per usable unit, reliability, price changes | Same units required. No marketplace or live price feeds |
| Food | Meal plans, guest scaling, recipe cost and confirmed deductions, yield, nutrition per portion | Nutrition and allergen inputs are manual |
| Team | Nine named roles beyond owner and helper, assignments, shifts, leave, payroll estimates | No payroll remittance or attendance clock |
| Handovers | Acknowledgements, messages, assignments, issue reports | No chat delivery service |
| Property | Properties, rooms, asset register, repair versus replacement and servicing | Room lists within a home. Separate homes require separate sign-in |
| Vehicles | Distance, fuel economy, cost per km and service dates | No GPS or route optimization |
| Utilities | Consumption, watt-hour conversion and cost estimates | No meter integration |
| Money | Claims, cash differences, monthly targets, renewals, 7 to 365 day reports and run rates | No M-Pesa, automatic transfers or audited accounts. Avoid recording the same purchase twice |
| Family | Calendar, visits, requests and eleven scenario modes | Forecasts use recorded usage or one recipe |
| Records | Document references, due dates, private file downloads, household guide and preferences | Files in household database. No separate end-to-end vault encryption |
| Emergencies | Shared contact directory and urgent issue records | No emergency dispatch |
| Steward | Rule-based briefing, pricing, consumption, activity, cash, inventory and scheduling checks | AI proposals require the hosting home's configured Anthropic integration. Validated drafts still require approval |
| Capture | English and Kiswahili stock phrases, browser speech and barcode support, receipt text extraction and checked totals | Browser capabilities vary. Verify OCR manually. No automatic shelf counting |
| Automation | Observe, Recommend and Prepare morning routines, optional device reminders | Existing Twilio dispatch restricted to a configured hosting home. WhatsApp links require user action |
| Connectivity | Already open tasks, handovers, messages and incidents can wait in the tab when offline | Send manually after reconnecting. No durable offline database |
| Administration | Invited households with separate data, hosting totals and job markers | No subscription billing or cross-household portfolio reporting |

## Verification

Run `python -m pytest -q` on an isolated development checkout. The test configuration creates a SQLite test database. Production uses PostgreSQL. Install Tesseract for local receipt OCR. The Docker image includes it. See the running server's `/docs` for the current API, including `/api/work`, `/api/tools` and `/api/demo`.
