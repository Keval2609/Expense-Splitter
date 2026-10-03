import heapq
from typing import Dict, List
from app.schemas.simplify import Transfer

def simplify_debts_greedy(balances: Dict[int, int]) -> List[Transfer]:
    # Positive means the group owes the user (creditor)
    # Negative means the user owes the group (debtor)
    creditors = []  # max heap: (-amount, user_id)
    debtors = []    # max heap: (-amount, user_id)  (Note: we push positive debt amount to heap)

    for user_id, balance in balances.items():
        if balance > 0:
            heapq.heappush(creditors, (-balance, user_id))
        elif balance < 0:
            heapq.heappush(debtors, (balance, user_id))

    transfers = []

    while creditors and debtors:
        credit_neg, creditor = heapq.heappop(creditors)
        debt_neg, debtor = heapq.heappop(debtors)

        credit = -credit_neg
        debt = -debt_neg

        amount = min(credit, debt)
        transfers.append(Transfer(from_user=debtor, to_user=creditor, amount_minor=amount))

        credit -= amount
        debt -= amount

        if credit > 0:
            heapq.heappush(creditors, (-credit, creditor))
        if debt > 0:
            heapq.heappush(debtors, (-debt, debtor))

    return transfers
