# API reference

Generated from the code. All paths are on the same host as the app. Auth: `Authorization: Bearer <token>` from `POST /api/login`. Webhook routes are signed by Twilio, and the photo route uses a short-lived signed link.

| Method | Path | Who |
| POST | `/api/households/invite` | original owner |
| POST | `/api/households/register` | invitation holder |
| POST | `/api/households/recover` | recovery key holder |
| POST | `/api/households/recovery-key` | owner with current PIN |
| POST | `/api/activate` | one-time owner code |
| POST | `/api/access` | owner with current PIN |
| GET | `/api/health` | public readiness check |
|---|---|---|
| GET | `/api/appliances` | any signed-in user |
| POST | `/api/appliances` | owner |
| GET | `/api/appliances/alerts` | any signed-in user |
| DELETE | `/api/appliances/{id}` | owner |
| POST | `/api/appliances/{id}/serviced` | owner |
| POST | `/api/ask` | owner |
| POST | `/api/batches/{id}/discard` | any signed-in user |
| GET | `/api/bills` | owner |
| POST | `/api/bills` | owner |
| DELETE | `/api/bills/{id}` | owner |
| POST | `/api/bills/{id}/pay` | owner |
| GET | `/api/bodas` | owner |
| POST | `/api/bodas` | owner |
| DELETE | `/api/bodas/{id}` | owner |
| GET | `/api/budget` | owner |
| GET | `/api/chores` | owner |
| POST | `/api/chores` | owner |
| GET | `/api/chores/report` | owner |
| GET | `/api/chores/today` | any signed-in user |
| DELETE | `/api/chores/{id}` | owner |
| POST | `/api/chores/{id}/done` | any signed-in user |
| GET | `/api/dashboard` | any signed-in user |
| GET | `/api/drafts` | any signed-in user |
| POST | `/api/drafts/refresh` | owner |
| PATCH | `/api/drafts/{id}` | owner |
| POST | `/api/drafts/{id}/approve` | owner |
| POST | `/api/drafts/{id}/dispatch` | owner |
| POST | `/api/drafts/{id}/receive` | any signed-in user |
| POST | `/api/drafts/{id}/reject` | owner |
| POST | `/api/drafts/{id}/self` | owner |
| POST | `/api/guests` | owner |
| GET | `/api/history` | owner |
| GET | `/api/items` | any signed-in user |
| POST | `/api/items` | owner |
| PATCH | `/api/items/{id}` | owner |
| GET | `/api/items/{id}/batches` | any signed-in user |
| POST | `/api/login` | public / signed webhook |
| GET | `/api/meals` | any signed-in user |
| PUT | `/api/meals` | owner |
| POST | `/api/meals/suggest` | owner |
| POST | `/api/meals/to-order` | owner |
| DELETE | `/api/meals/{id}` | owner |
| POST | `/api/movements` | any signed-in user |
| POST | `/api/photos` | any signed-in user |
| GET | `/api/photos/{id}` | public / signed webhook |
| POST | `/api/prep` | any signed-in user |
| GET | `/api/push/key` | any signed-in user |
| POST | `/api/push/subscribe` | any signed-in user |
| POST | `/api/push/unsubscribe` | any signed-in user |
| GET | `/api/recipes` | any signed-in user |
| POST | `/api/recipes` | owner |
| GET | `/api/recipes/can-cook` | any signed-in user |
| PUT | `/api/settings` | owner |
| POST | `/api/twilio/gather/{id}` | public / signed webhook |
| POST | `/api/twilio/status/{id}` | public / signed webhook |
| POST | `/api/twilio/voice/{id}` | public / signed webhook |
