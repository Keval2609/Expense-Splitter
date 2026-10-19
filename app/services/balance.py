from sqlalchemy import case, func, union_all
from sqlalchemy.orm import Session, joinedload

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


def compute_pairwise_balances(
    db: Session, group_id: int, user_id: int | None = None
) -> list[dict]:
    """
    Computes direct bilateral debts between members:
    net_amount_minor > 0 means other_user owes user
    net_amount_minor < 0 means user owes other_user
    """
    from collections import defaultdict

    all_members = (
        db.query(GroupMember.user_id).filter(GroupMember.group_id == group_id).all()
    )
    member_ids = [m.user_id for m in all_members]

    pair_debts = defaultdict(int)

    # 1. Tally expense splits
    expenses = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.group_id == group_id)
        .all()
    )
    for exp in expenses:
        sign = 1 if exp.kind == "expense" else -1
        payer = exp.payer_id
        for split in exp.splits:
            participant = split.user_id
            if participant != payer:
                share = split.share_minor * sign
                pair_debts[(payer, participant)] += share
                pair_debts[(participant, payer)] -= share

    # 2. Tally settlements
    settlements = (
        db.query(Settlement)
        .filter(Settlement.group_id == group_id)
        .all()
    )
    for st in settlements:
        from_u = st.from_user
        to_u = st.to_user
        amt = st.amount_minor
        pair_debts[(from_u, to_u)] += amt
        pair_debts[(to_u, from_u)] -= amt

    result = []
    target_users = [user_id] if user_id is not None else member_ids
    for u1 in target_users:
        for u2 in member_ids:
            if u1 != u2:
                result.append(
                    {
                        "user_id": u1,
                        "other_user_id": u2,
                        "net_amount_minor": pair_debts[(u1, u2)],
                    }
                )
    return result

