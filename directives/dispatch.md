# Boda dispatch
Goal: when the owner approves an order, get a rider moving without the owner making calls.
Choice at approval: "I'll shop" (stay with the list) or "send boda". Default is a setting.
Flow (execution/dispatch.py, Twilio):
1. Owner approves with "send boda". The app checks it is ready: Twilio keys, PUBLIC_URL, pickup shop, delivery address, at least one boda.
2. Bodas are called one at a time by priority. The call says how many items, the shop and the address. Press 1 accepts, 2 declines.
3. No answer, busy, declined or hang-up: the next boda is called. First to press 1 wins and gets the full list by SMS.
4. Nobody accepts: the owner gets a push notification and can retry or choose to shop themselves.
5. When the delivery reaches the gate, the helper taps "Mark received". Stock only updates then.
Safety: only the owner can dispatch. Twilio webhooks are signature-checked. The app never pays anyone.
