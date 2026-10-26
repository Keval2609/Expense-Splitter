from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db import Base


class Expense(Base):
    __tablename__ = "expenses"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(BigInteger, ForeignKey("groups.id"))
    payer_id = Column(BigInteger, ForeignKey("users.id"))
    amount_minor = Column(BigInteger, nullable=False)
    kind = Column(String, nullable=False)  # 'expense' or 'reversal'
    split_type = Column(String, nullable=False)
    description = Column(String)
    reverses_id = Column(
        BigInteger, ForeignKey("expenses.id"), unique=True, nullable=True
    )
    idempotency_key = Column(String, nullable=False)
    idempotency_scope = Column(String, nullable=False, server_default="create_expense")
    request_hash = Column(String, nullable=False)
    created_by = Column(BigInteger, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    splits = relationship(
        "ExpenseSplit", backref="expense", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="chk_amount_minor_positive"),
        CheckConstraint(
            "(kind = 'reversal') = (reverses_id IS NOT NULL)",
            name="chk_reversal_has_reverses_id",
        ),
        UniqueConstraint(
            "group_id",
            "idempotency_scope",
            "idempotency_key",
            name="uq_expense_group_scope_idempotency",
        ),
        Index(
            "ix_expenses_group_id_created_at_desc", "group_id", text("created_at DESC")
        ),
        Index(
            "ix_expenses_balances_covering",
            "group_id",
            postgresql_include=["payer_id", "amount_minor", "kind"],
        ),
    )


class ExpenseSplit(Base):
    __tablename__ = "expense_splits"

    expense_id = Column(BigInteger, ForeignKey("expenses.id"), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), primary_key=True)
    share_minor = Column(BigInteger, nullable=False)

    __table_args__ = (
        CheckConstraint("share_minor >= 0", name="chk_share_minor_non_negative"),
        Index("ix_expense_splits_user_id", "user_id"),
        Index(
            "ix_expense_splits_covering",
            "expense_id",
            postgresql_include=["user_id", "share_minor"],
        ),
    )
