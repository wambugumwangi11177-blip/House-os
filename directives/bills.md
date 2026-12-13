# Bills and renewals
Goal: nothing gets cut off or penalised for lateness (power, water, gas, internet, DStv, school fees, rent).
Rule (execution/bills.py): each bill has an amount, frequency (weekly/monthly/yearly/once) and next due date.
Dashboard shows bills due within 7 days and overdue ones. "Paid" logs a payment and moves next due forward one period.
Visibility: owner only. The helper never sees bill amounts.
Money rule: the app records and reminds. It never moves money.
