# Budget and prices
Goal: weekly grocery spend stays under a target the owner sets.
Rule (execution/budget.py): spend = restock quantity x unit price entered on receipt. Estimates use the last known price per item.
Order drafts show an estimated total, items without a price, and how far the total is from the free-delivery minimum.
Prices come from humans (receipt entry). Never guess a price.
