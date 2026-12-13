# House OS

A household manager. It tracks what is in the house, learns how fast things are used, drafts shopping lists, and can phone a boda (motorbike rider) to fetch them. Owners approve spending and set rules. Helpers and nine named team roles can record household activity within their permissions.

[Operations, feature coverage and limitations](docs/RELEASE.md) · [Try a sample home](https://house-web-production-c88c2197.up.railway.app/?demo=1)

Docs: this file (how it works and how to run it) · `docs/USER_GUIDE.md` (how the owner and helper use each screen) · `docs/API.md` (original API guide) · `directives/` (the rules, in plain language).

## What it does
| Area | What you get |
|---|---|
| Stock | Items with quantity, unit, par level, usual reorder size, lead time. Daily burn rate and days of cover per item. |
| Expiry batches | Each restock can carry an expiry date. Earliest-expiring stock is used first. Expired stock is flagged and can be discarded (logged as waste). |
| Orders | Drafted from low stock, running-out items, the meal plan and assistant suggestions. Estimated total from last known prices. Owner approves. |
| Delivery | Owner either shops themselves or the app calls bodas via Twilio, one at a time. The first to press 1 gets the list by SMS. The helper confirms receipt. |
| Meals | Weekly dinner suggestions that use expiring food first. Guests mode scales recipes to a headcount. Shortfalls go to the order draft. |
| Recipes | Saved recipes, "what can I cook now", prep needs against stock. |
| Chores | Daily, weekly and monthly chores, optional photo proof, 7-day completion report. |
| Bills | Due dates, frequencies, monthly total. Owner only. |
| Appliances | Warranty and service dates, who to call. |
| Budget | Weekly budget against spend recorded from prices entered at receipt. |
| History | Every movement: who, when, how much, price, photo. |
| Ask | Owner asks questions in plain language; answers come from the app's own numbers. |
| Notifications | Web push for key events plus morning and evening jobs. |

## How it is built
Three layers. Intent lives in directives, decisions in orchestration, and everything that touches data in execution.

```
directives/      Plain-language rules (what should happen). Edit these first when behaviour changes.
orchestration/   Decides what runs. The ONLY place the LLM is called (ask.py, llm.py). Scheduled jobs (daily.py).
execution/       Deterministic Python: stock math, reorder, batches, bills, chores, meals, dispatch, notify, validator.
app/             FastAPI app, database models, auth, routes.
frontend/        Phone-first web app (installable PWA), served by the same service.
tests/           15 tests covering the main flows.
```

**The rule that matters:** the LLM never writes to the database. It reads a snapshot computed by deterministic code, may propose actions, and `execution/validator.py` checks every proposal (known items only, sane quantities, allowed types). Valid proposals become **drafts** that the owner approves. Money, stock and permissions are always plain code.

**Order lifecycle:** `draft` → owner approves (self or boda) → `approved` → helper marks received → `received` (stock updates here). Rejected drafts stop at `rejected`.

**Boda dispatch:** approve with "send boda" → boda 1 is called → press 1 accepts (list sent by SMS), 2 declines, no answer or hang-up moves to boda 2 → if all fail the owner is notified to retry or shop. Twilio callbacks hit `/api/twilio/...` and are signature-checked.

**Data (tables):** users, items, expiry_batches, movements, recipes, drafts, dispatches, bodas, audit, photos, settings, bills, bill_payments, chores, chore_logs, appliances, meal_plan, push_subs. Tables are created automatically on start. Before changing the schema in production, add Alembic migrations.

**Roles:** the owner can do everything. The helper can log movements, mark chores done, mark approved orders received, and read stock, meals and appliances. The helper cannot see bills, prices history, settings or approve anything.

## Run locally
```
pip install -r requirements.txt
cp .env.example .env     # then: export $(grep -v '^#' .env | xargs)
uvicorn app.main:app --reload
python -m pytest
```
Open http://localhost:8000. With `SEED_DEMO=1` you get demo items and logins Owner/`OWNER_PIN`, Helper/`HELPER_PIN`. Leave `SEED_DEMO` unset in production.

## Configuration (environment variables)
| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres on Railway (a Railway `postgres://` URL is handled). Defaults to local SQLite. |
| `SECRET_KEY` | Long random string. Signs sessions. Required in production. |
| `OWNER_PIN`, `HELPER_PIN` | First-run PINs. Use distinct 6–12 digit strings. |
| `TZ` | `Africa/Nairobi`, so chores and due dates roll over at local midnight. |
| `SEED_DEMO` | `1` loads demo data (development only). |
| `ANTHROPIC_API_KEY`, `MODEL` | Enables optional cloud answers. Local intent classification works without a key. |
| `DELIVERY_WHATSAPP`, `DELIVERY_URL` | Optional WhatsApp number and store link shown on approved orders. |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`, `PUBLIC_URL`, `CALL_TIMEOUT` | Boda calling. `PUBLIC_URL` must be your exact https domain. |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Push notifications. Generate with `python -m app.vapid`. |

## Deploy on Railway (one service + Postgres)
1. Push this folder to GitHub. Railway: New Project, Deploy from repo.
2. Add a Postgres database. In the web service Variables, add `DATABASE_URL` as a reference to the Postgres one.
3. Set `TZ`, `SECRET_KEY`, `OWNER_PIN`, `HELPER_PIN`, `PUBLIC_URL`, and (optionally) the Anthropic, Twilio and VAPID variables.
4. The Dockerfile starts the app. Railway checks /api/health.
5. Set HOUSE_JOBS=1 on one always-on replica. Tasks run at midnight (database export), 07:00 and 17:00 Nairobi. The scheduler retries every five minutes and catches up within the current day. No separate cron service is needed.
6. Set BACKUP_BUCKET, BACKUP_ENDPOINT, AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY from a private Railway bucket. Check logs for Verified database backup. Daily custom archives under daily/YYYY-MM-DD.dump are retained until manually removed. Track storage usage. Keep SECRET_KEY in a separate secure location for restored logins.
7. Restore to an empty isolated database using PostgreSQL 18 pg_restore --exit-on-error --no-owner --no-privileges -d "$RESTORE_URL" file.dump. Verify row counts and login before switching over. Disable HOUSE_JOBS on the test copy. Do not restore over the active database.

## Boda dispatch (Twilio)
1. Create a Twilio account, buy a voice-capable number, set `TWILIO_*` and `PUBLIC_URL`.
2. In the Twilio console, enable voice (and SMS) geographic permissions for Kenya. Trial accounts can only call verified numbers.
3. In the app (owner): add bodas, then set the shop, delivery address and house phone under Settings.
4. Approve an order with "Approve · send boda".
Settle before launch: who pays the shop (boda float, or prepay by M-Pesa), and whether Twilio SMS works for Kenyan numbers. If not, replace `execution/dialer.py` with Africa's Talking; nothing else changes.

## Push notifications
Each user taps the bell once on their phone. iPhone needs Share, then Add to Home Screen, first. Failures never block the action that triggered a notification.

## Known gaps
- Login lockout is in memory (5 wrong PINs locks that name for 5 minutes) and assumes one running instance.
- No live rider tracking and no payment handling. Delivery is confirmed by the helper.
- No Alembic migrations yet.
- Photos are stored in the database (compressed to about 1024 px). Move to object storage if volume grows.
- One owner and one helper per household, plus named team accounts. New homes use invitations from the original owner.
- Tested with automated tests and a local server only. It has not been run against real Twilio, real push services or a real phone.

## Household access
Provide the owner a private, random one-time setup code. Store only its SHA-256 hex digest in OWNER_SETUP_SHA256. The owner selects First time here, enters the code and sets a 6–12 digit PIN. In Access, they can change either PIN with their current owner PIN. Rotating the setup digest enables a fresh owner recovery, so restrict Railway access. Do not publish setup links. A changed PIN invalidates sessions for that role. The original seed PIN variables do not override an existing account.

## Multiple households
The original home uses the public schema and a blank login code. Signed legacy sessions remain valid there. Access lets that owner issue 48-hour single-use invitations. The recipient names the household and chooses a PIN. Save the 12-character household code and the private one-time recovery key. The original owner can generate their own recovery key under Access. Resetting an owner PIN with the key issues a replacement key.

PostgreSQL requires CREATE SCHEMA. The registry and hashed invitations live in public. Each new home gets a schema containing all business tables. SQLAlchemy binds each session using the household in the signed session token. SQLite development stores additional homes in sibling files. Database operators have access to all schemas. Backups cover the entire PostgreSQL database, including the registry. Scheduled jobs run per home on a single always-on web replica. Future schema migrations must run against every schema.

Twilio callbacks and merchant checkout status are restricted to the original home. Invited homes use manual shopping list sharing and local answers by default. Hosting administrators may enable cloud questions for invited homes with ALLOW_INVITED_AI=1. Each question still requires the owner to select cloud processing.
