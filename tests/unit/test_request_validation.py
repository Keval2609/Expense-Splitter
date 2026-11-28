import pytest
from pydantic import ValidationError

from app.schemas.expense import ExpenseCreate
from app.schemas.group import GroupMemberAdd


@pytest.mark.parametrize("selector", [{}, {"user_id": 1, "email": "a@example.com"}])
def test_member_requires_exactly_one_selector(selector):
    with pytest.raises(ValidationError):
        GroupMemberAdd(**selector)


@pytest.mark.parametrize("selector", [{"user_id": 1}, {"email": "a@example.com"}])
def test_member_accepts_one_selector(selector):
    assert GroupMemberAdd(**selector).model_dump(include=selector.keys()) == selector


@pytest.mark.parametrize("split_type", ["equal", "exact", "percentage", "shares"])
def test_expense_rejects_incompatible_spec_shape(split_type):
    with pytest.raises(ValidationError):
        ExpenseCreate(
            payer_id=1,
            amount_minor=100,
            description="Dinner",
            split_type=split_type,
            spec={1: 100} if split_type == "equal" else [1],
        )


@pytest.mark.parametrize(
    "split_type,spec",
    [
        ("equal", [1]),
        ("exact", {1: 100}),
        ("percentage", {1: 10000}),
        ("shares", {1: 1}),
    ],
)
def test_expense_accepts_compatible_spec_shape(split_type, spec):
    expense = ExpenseCreate(
        payer_id=1,
        amount_minor=100,
        description="Dinner",
        split_type=split_type,
        spec=spec,
    )
    assert expense.spec == spec


@pytest.mark.parametrize("selector", [{}, {"user_id": 1, "email": "a@example.com"}])
def test_member_endpoint_rejects_invalid_selector(client, user_token_headers, selector):
    headers, _ = user_token_headers
    response = client.post("/api/groups/1/members", json=selector, headers=headers)
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["post", "put"])
def test_expense_endpoints_reject_incompatible_spec(client, user_token_headers, method):
    headers, user = user_token_headers
    url = "/api/groups/1/expenses" + ("/1" if method == "put" else "")
    response = getattr(client, method)(
        url,
        headers={**headers, "Idempotency-Key": "invalid-shape"},
        json={
            "payer_id": user.id,
            "amount_minor": 100,
            "description": "Dinner",
            "split_type": "equal",
            "spec": {str(user.id): 100},
        },
    )
    assert response.status_code == 422
