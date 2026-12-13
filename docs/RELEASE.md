# House OS · household operations

Start from **Home**. Open **Inbox** for decisions, **Household book** to add records, or **Steward** for a briefing. Use **Team** to add a named account. Sign in with the household code, Team, the exact sign-in name and the assigned PIN. The original home leaves the code blank.

## A two-minute walkthrough

Open [Acacia House](https://house-web-production-c88c2197.up.railway.app/?demo=1). No PIN is required. Use fictional details only.

1. Review the low milk supply and the grocery draft. Choose **Approve · I'll shop**.
2. Switch to helper, open **Receive delivery**, record prices and mark received. Check the new stock level.
3. Switch to owner. Review the KES 450 transport claim in **Inbox**. See how approval changes **Steward → Finance**. Compare prices and check the activity timeline.
4. Use **Scenarios** to preview a guest meal. Send the proposal to the inbox, then approve to generate tasks and shopping shortfalls. A shopping draft still needs its own approval.

The demo uses 90 days of sample activity. Switching roles preserves the sample. Refresh creates a fresh copy. Each session is isolated from the registry, jobs and backups. Sessions last up to one hour on one process, with the oldest evicted above 32. Restarting the server clears sessions. Uploads, provider messaging and live account administration are disabled there.

## Scope and limits

| Area | Available in this release | Limits |
|---|---|---|
| Dashboard | Household tools, alerts and role-specific inbox | Layout follows permissions |
| Stock | Usage rates, expiry batches, reorder points and counts | Differences require human review |
| Shopping | Order ceilings, price requirements, weekly spend and pending commitments | Estimates depend on price coverage |
| Suppliers | Delivered cost per usable unit, reliability, price changes | Same units required. No marketplace or live price feeds |
| Food | Meal plans, guest scaling, recipe cost and confirmed deductions, yield, nutrition per portion | Nutrition and allergen inputs are manual |
| Team | Nine named roles beyond owner and helper, assignments, shifts, leave, payroll estimates | Attendance records start and end time. No payroll remittance |
| Handovers | Acknowledgements, messages, assignments, issue reports | Generic device reminders for subscribed recipients. No external chat delivery service |
| Property | Properties, rooms, asset register, repair versus replacement and servicing | Room lists within a home. Separate homes require separate sign-in |
| Vehicles | Distance, fuel economy, cost per km and service dates | Optional GPS start and shortest straight-line round trip. No road or traffic feed |
| Utilities | Consumption, watt-hour conversion and cost estimates | No meter integration |
| Money | Claims, cash differences, monthly targets, renewals, 7 to 365 day reports and run rates | Manual M-Pesa matches and optional merchant checkout status. No automatic transfers or audited accounts. Avoid recording the same purchase twice |
| Family | Calendar, visits, requests and eleven scenario modes | Forecasts use recorded usage or one recipe |
| Records | Document references, due dates, private file downloads, household guide and preferences | Optional client-side passphrase encryption for new document attachments. Metadata remains readable |
| Emergencies | Shared contact directory and urgent issue records | No emergency dispatch |
| Steward | Rule-based briefing, pricing, consumption, activity, cash, inventory and scheduling checks | Local question classification and probabilistic forecasts. Optional on-device AI and explicitly selected cloud requests. Validated drafts still require approval |
| Capture | English and Kiswahili stock phrases, browser speech and barcode support, receipt text extraction and checked totals | Browser capabilities vary. Verify OCR manually. Shelf scan counts visible linked barcodes or matching printed stock names. Review quantities manually |
| Automation | Observe, Recommend and Prepare morning routines, recurring assignments, optional device reminders | Existing Twilio dispatch restricted to a configured hosting home. WhatsApp links require user action |
| Connectivity | Already open tasks, handovers, messages and incidents can wait in the tab when offline | Encrypted offline drafts survive refresh for up to seven days within the same session. Send before signing out. No offline copy of private API responses |
| Administration | Invited households with separate data, hosting totals and job markers | No subscription billing or cross-household portfolio reporting |

## New tools in All tools

- **Automation** shows service configuration, the time clock and repeated assignments. A due routine starts immediately or during the 07:00 Nairobi check. An existing open task with the same person and title suppresses another copy. Pausing a routine leaves existing assignments intact. Completed hours exclude open shifts.
- **Stock outlook** samples seven daily consumption values with replacement from the last 28 completed Nairobi days, 400 times per item. The risk figure counts simulated weeks where demand exceeds current stock. At least three logged use days and a week of history are required. Missing usage dates inside the observed window count as zero. Estimates vary and exclude upcoming deliveries, changes in occupancy and spoilage.
- **M-Pesa** matches an existing outgoing payment to an active bill. Check payee and date independently. An exact amount and owner confirmation are required. A reference digest prevents reuse inside that household. A match posts one bill payment and advances its next due date. It never sends a payment. Optional Daraja status lookup is for the hosting merchant's own STK checkout IDs only. It cannot authenticate an outgoing receipt or mark bills paid.
- **Shelf scan** works in private homes with a photo. Link numeric codes in Quick entry first. If no linked code is found, Tesseract searches for printed stock names. Verify actual amounts, especially for multi-packs and volume measurements. The demo uses sample suggestions. A reviewed count goes to the book without changing stock.
- **Trip planner** orders up to ten locations for a round trip. Coordinates are supplied to the app for calculation only. Use a navigation service for road directions.
- **Documents** can encrypt files before upload using AES-GCM and a key derived from a separate passphrase. Store the passphrase separately. The server cannot reset it. Titles, notes, other record fields, older files and attachments uploaded without a passphrase are outside this feature.
- **Offline drafts** use a session-derived key in browser storage. Protect the device as anyone with the active session can use it. This is separate from document encryption. Reload after reconnecting, then select Send. Drafts cannot be recovered after the session ends.

## Optional integrations

Configure server variables privately, never in public source code. Automation reports presence of settings, not successful provider calls.

| Service | Configuration |
|---|---|
| Ask | Local intent classification is the default. A ready browser language model enables a separate on-device button. OpenRouter uses OPENROUTER_API_KEY with DeepSeek V4 Flash and Qwen3.8 Flash. ALLOW_INVITED_AI=1 also permits invited owners to select cloud processing for individual questions. The demo never submits cloud requests. |
| M-Pesa | MPESA_KEY, MPESA_SECRET, MPESA_SHORTCODE and MPESA_PASSKEY enable the read-only merchant query. Sandbox by default. MPESA_ENV=production selects production. No collection or payout code runs. |
| Reminders | HOUSE_JOBS=1 runs scheduled tasks. Push requires VAPID keys and individual device subscription. Twilio remains optional for the hosting account. |

## Verification

Run `python -m pytest -q` on an isolated development checkout. The test configuration creates a SQLite test database. Production uses PostgreSQL. Install Tesseract for local receipt OCR. The Docker image includes it. See the running server's `/docs` for the current API, including `/api/work`, `/api/tools` and `/api/demo`.

### Today, meters and the family kitchen

The demo role selector switches among 11 views. Dashboard order, hidden cards and theme are browser preferences. More opens the full permitted directory. Forecasts distinguish recorded usage, simulations and projected costs.

Owners can log cumulative meter totals, prepaid balances, credited units and payments. Log every load between balances. The first reading starts a baseline. A replacement meter needs a reset. Compare like readings covering at least a day. Message extraction runs in the browser. Receipt photos in private homes go to the server for OCR. Check the amount, timestamp, type and units before confirming. Link an existing scheduled bill here or reconcile it separately, never both.

Family recipes preserve the original when saving a variation. Write ingredients in household measures or link a food stock item in its recorded unit. Free text measures stay at the original serving count. Cooking requires a separate confirmation. Practical and Creative rank local recipes by availability. AI drafts require a ready device model or a configured cloud provider. Review the draft before saving. An idea cannot deduct stock.

### Steward

The owner dashboard recomputes priorities locally. Weekly patterns use up to eight complete seven-day windows ending yesterday in Nairobi. Missing movement days count as zero. A change is flagged after four weeks when it exceeds both 35% of the previous median and three scaled median absolute deviations. A flag asks for investigation. It does not establish waste. Frequently cooked dishes require at least two confirmed meal logs in 90 days. Favourites influence the weekly suggestions. Skip in plans excludes a dish by recipe ID. Saved meal plans stay unchanged.

Owners can request an OpenRouter answer or recipe. Food preferences require a separate opt-in on each recipe request. DeepSeek excludes providers with data collection enabled. Qwen requests zero data retention by default, including providers with abuse-only safety retention under OpenRouter policy. The per-million-token ceilings are USD 0.20 input and 0.65 output. If Qwen3.8 Flash has no matching route (404), Qwen3.8 27B is tried with a USD 1.50 output ceiling and 680 output tokens. A second 404 selects DeepSeek V4.1 Flash at the original ceilings. All routes retain the privacy filter. One attempt per model, up to 1,100 output tokens each. The process limits requests to 60 per household and 500 overall per day. Restarts reset the counters. Use provider-side credit limits for hard financial controls. Questions fall back to local rules when unavailable. Unusable recipe drafts leave local suggestions available.

HOUSE_AI_SAMPLES=1 with HOUSE_JOBS=1 tests one known inventory answer and generates two reusable examples from fictional ingredients on startup. This uses paid inference. Opening the public demo cannot trigger paid calls or send user content. Examples remain in process memory.

### Forecast accuracy

Owners can compare 7, 30 and 90 day consumption forecasts in Forecasts. The scorecard evaluates its own rate estimates. Existing simulations, shopping suggestions and financial projections remain separate.

Each eligible item starts with four weeks of history. Historical replays use up to 24 non-overlapping periods. After three comparisons, a different rate must reduce total absolute error by more than 5% over the latest eight available comparisons to replace the four-week baseline. The reported percentage divides absolute misses by recorded consumption. When recorded consumption totals zero, only error in the original unit is meaningful.

The daily scheduler stores predictions for periods starting tomorrow in each private home. It retains about two years of issues. Saved estimates are compared with current records, so corrected readings can change the measured error. Stock logs omit waste and count unlogged days as zero. Meter comparisons require matching boundaries within 5% of the horizon or 12 hours, whichever is smaller. A reset breaks the meter history. Demo replays use fictional records only.
