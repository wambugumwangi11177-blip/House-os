# Ordering and delivery
Flow: order draft -> owner approves (shop myself or send boda, see dispatch.md) -> delivery arrives at the gate -> house help taps "Mark received" -> stock updates.
Delivery adapter lives in execution/delivery.py. Today it is manual (copyable list). Swap in a real provider only when one offers an ordering API.
Never mark stock as received before a human confirms.
