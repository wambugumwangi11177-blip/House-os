# Expiry batches
Goal: use food before it expires, and know exactly how much of an item is at risk.
Model: Item.qty is the total. A batch records how much of it has a known expiry. Stock with no batch is undated.
Rules (execution/batches.py):
- Restock with an expiry date creates a batch. Restock without one adds undated stock. Past dates are rejected.
- Use and waste consume the earliest-expiring batch first (FEFO), then undated stock.
- Item.expiry_date always equals the earliest remaining batch.
- Expiring means within 3 days, expired batches are flagged, and "Discard" logs the batch as waste.
- Receiving a delivery can carry an expiry date per line.
