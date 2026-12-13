# Meal plan
Goal: a week of dinners that uses what is already in the house and what expires first.
Rule (execution/meals.py): greedy suggestion. Score each recipe: +2 per expiring ingredient in stock, +1 per ingredient in stock, -1 per missing, -5 if cooked in the last 3 days. Stock is simulated across the week.
Servings = household size if set, otherwise the recipe's servings.
Owner saves the plan, then "Add shortfall to order" merges missing ingredients into the open order draft. Owner still approves the order.
