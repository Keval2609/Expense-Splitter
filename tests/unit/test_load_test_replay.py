import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

with patch.dict(os.environ, {"LOCUST_SKIP_MONKEY_PATCH": "1"}):
    from load_tests.locustfile import ExpenseUser


class RecordedResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.payload = payload
        self.failures = []
        self.succeeded = False

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload

    def failure(self, message):
        self.failures.append(message)

    def success(self):
        self.succeeded = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.mark.parametrize(
    "initial_status,initial_payload,replay_status,replay_payload,valid",
    [
        (201, {"id": 10}, 200, {"id": 10}, True),
        (200, {"id": 10}, 200, {"id": 10}, True),
        (201, {"id": 10}, 200, {"id": 11}, False),
        (500, {}, 200, {"id": 10}, False),
        (201, {}, 200, {"id": 10}, False),
        (201, {"id": 10}, 200, {}, False),
        (201, ValueError("Invalid JSON"), 200, {"id": 10}, False),
        (201, {"id": 10}, 200, ValueError("Invalid JSON"), False),
        (201, {"id": 10}, 200, [], False),
        (201, {"id": 10}, 200, {"id": None}, False),
        (201, {"id": 10}, 200, {"id": "10"}, False),
        (201, {"id": True}, 200, {"id": True}, False),
        (201, {"id": 0}, 200, {"id": 0}, False),
        (201, {"id": 10}, 201, {"id": 10}, False),
        (201, {"id": 10}, 409, {}, False),
        (201, {"id": 10}, 500, {}, False),
    ],
)
def test_replay_task_requires_successful_matching_expense_ids(
    initial_status, initial_payload, replay_status, replay_payload, valid
):
    first = RecordedResponse(initial_status, initial_payload)
    second = RecordedResponse(replay_status, replay_payload)
    responses = iter([first, second])
    requests = []

    def post(url, **kwargs):
        requests.append((url, kwargs))
        return next(responses)

    user = SimpleNamespace(
        client=SimpleNamespace(post=post),
        group_id=1,
        user_id=2,
        headers={"Authorization": "Bearer load-test-token"},
    )
    ExpenseUser.post_duplicate_expense(user)

    assert bool(first.failures or second.failures) is not valid
    assert second.succeeded is valid
    if len(requests) == 2:
        assert requests[0][1]["headers"] == requests[1][1]["headers"]
        assert requests[0][1]["json"] == requests[1][1]["json"]


@pytest.mark.parametrize("task_name", ["get_balances", "get_shared_balances"])
@pytest.mark.parametrize(
    "payload,valid",
    [
        ([{"user_id": 1, "net_balance": 10}, {"user_id": 2, "net_balance": -10}], True),
        ([], True),
        ([{"user_id": 1}], False),
        ([{"net_balance": 0}], False),
        ([{"user_id": 1, "net_balance": True}], False),
        ([{"user_id": 1, "net_balance": 0.0}], False),
        ([{"user_id": 1, "net_balance": "0"}], False),
        ([{"user_id": 1, "net_balance": None}], False),
        ([{"user_id": 1, "net_balance": 1}], False),
        ({}, False),
        ([None], False),
        (ValueError("Invalid JSON"), False),
    ],
)
def test_balance_tasks_require_valid_zero_sum_records(task_name, payload, valid):
    response = RecordedResponse(200, payload)
    user = SimpleNamespace(
        client=SimpleNamespace(get=lambda *args, **kwargs: response),
        group_id=1,
        shared={"group_id": 2},
        headers={},
    )
    getattr(ExpenseUser, task_name)(user)
    assert response.succeeded is valid
    assert bool(response.failures) is not valid
