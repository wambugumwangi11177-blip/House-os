# Appliance register
Goal: know what we own, when the warranty ends, when service is due, and who to call.
Rule (execution/appliances.py): service due = (last service or purchase date) + interval. Alert 30 days ahead and when overdue. Warranty alert 30 days ahead.
Contact name and phone are visible to both roles so the helper can call the fundi.
