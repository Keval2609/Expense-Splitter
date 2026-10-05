from sqlalchemy import case, func, union_all
from sqlalchemy.orm import Session

from app.models.expense import Expense, ExpenseSplit
from app.models.group import GroupMember
from app.models.settlement import Settlement


def compute_group_balances(db: Session, group_id: int) -> dict[int, int]:
    paid_q = db.query(
        Expense.payer_id.label("user_id"),
        case(
            (Expense.kind == "expense", Expense.amount_minor),
            else_=-Expense.amount_minor,
        ).label("amount"),
    ).filter(Expense.group_id == group_id)

    owed_q = (
        db.query(
            ExpenseSplit.user_id,
            case(
                (Expense.kind == "expense", -ExpenseSplit.share_minor),
                else_=ExpenseSplit.share_minor,
            ).label("amount"),
        )
        .join(Expense)
        .filter(Expense.group_id == group_id)
    )

    settled_out_q = db.query(
        Settlement.from_user.label("user_id"), Settlement.amount_minor.label("amount")
    ).filter(Settlement.group_id == group_id)

    settled_in_q = db.query(
        Settlement.to_user.label("user_id"), (-Settlement.amount_minor).label("amount")
    ).filter(Settlement.group_id == group_id)

    ledger = union_all(paid_q, owed_q, settled_out_q, settled_in_q).alias("ledger")

    balances = (
        db.query(ledger.c.user_id, func.sum(ledger.c.amount).label("net_balance"))
        .group_by(ledger.c.user_id)
        .all()
    )

    all_members = (
        db.query(GroupMember.user_id).filter(GroupMember.group_id == group_id).all()
    )
    balance_map = {row.user_id: int(row.net_balance or 0) for row in balances}

    # Ensure all members are present in the map
    for m in all_members:
        if m.user_id not in balance_map:
            balance_map[m.user_id] = 0

    return balance_map
