from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db import Base


class Settlement(Base):
    __tablename__ = "settlements"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(BigInteger, ForeignKey("groups.id"))
    from_user = Column(BigInteger, ForeignKey("users.id"))
    to_user = Column(BigInteger, ForeignKey("users.id"))
    amount_minor = Column(BigInteger, nullable=False)
    idempotency_key = Column(String, nullable=False)
    request_hash = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="chk_settlement_amount_positive"),
        CheckConstraint("from_user != to_user", name="chk_from_user_not_to_user"),
        UniqueConstraint(
            "group_id",
            "from_user",
            "idempotency_key",
            name="uq_settlement_group_sender_idempotency",
        ),
        Index(
            "ix_settlements_group_id_covering",
            "group_id",
            postgresql_include=["from_user", "to_user", "amount_minor"],
        ),
    )
