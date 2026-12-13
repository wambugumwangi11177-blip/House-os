# Low stock and reorder
Goal: never run out of anything the house uses.
Trigger: daily 07:00 job, or owner taps "Refresh from stock".
Rule (deterministic, execution/reorder.py):
- Flag an item if qty <= par level, OR days of cover <= lead time + 1.
- Days of cover = qty / daily burn rate. Burn rate = units logged as "use" over the last 14 days.
- Order qty = max(par + reorder qty, burn * 7 days) - current qty, rounded up.
Output: ONE open order draft. Never place an order without owner approval.
