import random
import uuid

from gevent.lock import Semaphore
from locust import HttpUser, between, task
from locust.exception import StopUser

OK_STATUSES = (200, 201)

_shared = {}
_shared_lock = Semaphore()


def register(client):
    email = f"locust_{uuid.uuid4().hex[:12]}@test.com"
    with client.post(
        "/api/users/register",
        json={
            "email": email,
            "password": "Password123!",
            "display_name": "Locust User",
        },
        name="/api/users/register",
        catch_response=True,
    ) as res:
        if res.status_code not in OK_STATUSES:
            res.failure(
                f"register failed: {res.status_code} {getattr(res, 'error', '')!r}"
            )
            return None
        try:
            data = res.json()
            return {
                "headers": {"Authorization": f"Bearer {data['access_token']}"},
                "user_id": data["id"],
            }
        except (ValueError, KeyError) as exc:
            res.failure(f"register response malformed: {exc!r}")
            return None


def create_group(client, headers, name):
    with client.post(
        "/api/groups",
        json={"name": name},
        headers=headers,
        name="/api/groups",
        catch_response=True,
    ) as res:
        if res.status_code not in OK_STATUSES:
            res.failure(f"create group failed: {res.status_code}")
            return None
        try:
            return res.json()["id"]
        except (ValueError, KeyError) as exc:
            res.failure(f"group response malformed: {exc!r}")
            return None


def join_shared_group(client, user_id):
    with _shared_lock:
        if "group_id" not in _shared:
            auth = register(client)
            if auth is not None:
                group_id = create_group(client, auth["headers"], "Locust Shared Group")
                if group_id is not None:
                    _shared.update(auth)
                    _shared["group_id"] = group_id
                    _shared["member_ids"] = [auth["user_id"]]

        if "group_id" in _shared and user_id not in _shared.get("member_ids", []):
            # Add user to the shared group using creator's headers
            res = client.post(
                f"/api/groups/{_shared['group_id']}/members",
                json={"user_id": user_id},
                headers=_shared["headers"],
                name="/api/groups/[shared]/members",
            )
            if res.status_code in OK_STATUSES:
                _shared["member_ids"].append(user_id)

        return _shared


def safe_id(response):
    try:
        expense_id = response.json().get("id")
    except (ValueError, AttributeError):
        return None
    return expense_id if type(expense_id) is int and expense_id > 0 else None


def expense_payload(payer_id, participant_ids=None):
    if not participant_ids:
        participant_ids = [payer_id]
    amount = 100 * len(participant_ids)
    return {
        "payer_id": payer_id,
        "amount_minor": amount,
        "split_type": "equal",
        "description": "Load test expense",
        "spec": participant_ids,
    }


def balance_total(balances):
    if not isinstance(balances, list):
        raise TypeError("Balances must be a list")
    total = 0
    for balance in balances:
        if not isinstance(balance, dict):
            raise TypeError("Each balance must be an object")
        if type(balance.get("user_id")) is not int:
            raise ValueError("Each balance must contain an integer user_id")
        if type(balance.get("net_balance")) is not int:
            raise ValueError("Each balance must contain an integer net_balance")
        total += balance["net_balance"]
    return total


class ExpenseUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        auth = register(self.client)
        if auth is None:
            raise StopUser()
        self.headers = auth["headers"]
        self.user_id = auth["user_id"]

        # Create personal group
        self.group_id = create_group(
            self.client, self.headers, f"User {self.user_id} Group"
        )
        if self.group_id is None:
            raise StopUser()

        # Register and add a secondary peer into personal group for multi-user tests (settlements, pairwise)
        peer_auth = register(self.client)
        if peer_auth:
            self.peer_id = peer_auth["user_id"]
            self.client.post(
                f"/api/groups/{self.group_id}/members",
                json={"user_id": self.peer_id},
                headers=self.headers,
                name="/api/groups/[id]/members",
            )
        else:
            self.peer_id = None

        # Join the shared multi-user pool
        self.shared = join_shared_group(self.client, self.user_id)

    @task(4)
    def get_balances(self):
        """Read personal group balances and verify zero-sum invariant."""
        with self.client.get(
            f"/api/groups/{self.group_id}/balances",
            headers=self.headers,
            name="/api/groups/[id]/balances",
            catch_response=True,
        ) as res:
            if res.status_code == 200:
                try:
                    balances = res.json()
                    net_sum = balance_total(balances)
                    if net_sum != 0:
                        res.failure(f"Zero-sum invariant broken: net sum = {net_sum}")
                    else:
                        res.success()
                except (ValueError, TypeError, AttributeError) as exc:
                    res.failure(f"Malformed balances response: {exc}")
            else:
                res.failure(f"Failed with status {res.status_code}")

    @task(2)
    def get_pairwise_balances(self):
        """Query pairwise balances endpoint."""
        self.client.get(
            f"/api/groups/{self.group_id}/balances/pairwise",
            headers=self.headers,
            name="/api/groups/[id]/balances/pairwise",
        )

    @task(2)
    def get_simplify(self):
        """Invoke debt simplification algorithm (CPU-heavy path)."""
        self.client.get(
            f"/api/groups/{self.group_id}/simplify",
            headers=self.headers,
            name="/api/groups/[id]/simplify",
        )

    @task(3)
    def post_expense(self):
        """Post a split expense in the user's group."""
        participants = [self.user_id]
        if self.peer_id:
            participants.append(self.peer_id)

        self.client.post(
            f"/api/groups/{self.group_id}/expenses",
            json=expense_payload(self.user_id, participants),
            headers={**self.headers, "Idempotency-Key": str(uuid.uuid4())},
            name="/api/groups/[id]/expenses",
        )

    @task(1)
    def post_duplicate_expense(self):
        """Exercise idempotency: sending identical key returns 200 and matches original ID."""
        url = f"/api/groups/{self.group_id}/expenses"
        headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4())}
        payload = expense_payload(self.user_id, [self.user_id])

        first = self.client.post(
            url,
            json=payload,
            headers=headers,
            name="/api/groups/[id]/expenses (idempotency initial)",
        )
        with self.client.post(
            url,
            json=payload,
            headers=headers,
            name="/api/groups/[id]/expenses (idempotency replay)",
            catch_response=True,
        ) as second:
            if second.status_code >= 500:
                second.failure(f"Replay returned {second.status_code}")
                return
            if second.status_code != 200:
                second.failure(
                    f"Expected 200 on idempotent replay, got {second.status_code}"
                )
                return

            if first.status_code not in OK_STATUSES:
                second.failure(f"Initial expense request failed: {first.status_code}")
                return
            first_id = safe_id(first)
            second_id = safe_id(second)
            if first_id is None or second_id is None:
                second.failure("Initial or replay response has no valid expense ID")
                return
            if first_id != second_id:
                second.failure("Replayed Idempotency-Key created a second expense!")
                return
            second.success()

    @task(2)
    def post_shared_expense(self):
        """Post expense to the multi-user shared group with random co-members."""
        if "group_id" not in self.shared:
            return
        members = self.shared.get("member_ids", [self.user_id])
        # Pick up to 3 participants from the group
        sample_size = min(len(members), 3)
        participants = random.sample(members, sample_size)
        if self.user_id not in participants:
            participants[0] = self.user_id

        self.client.post(
            f"/api/groups/{self.shared['group_id']}/expenses",
            json=expense_payload(self.user_id, participants),
            headers={**self.headers, "Idempotency-Key": str(uuid.uuid4())},
            name="/api/groups/[shared]/expenses",
        )

    @task(2)
    def get_shared_balances(self):
        """Read shared group balances and verify zero-sum invariant across concurrent writers."""
        if "group_id" not in self.shared:
            return
        with self.client.get(
            f"/api/groups/{self.shared['group_id']}/balances",
            headers=self.headers,
            name="/api/groups/[shared]/balances",
            catch_response=True,
        ) as res:
            if res.status_code == 200:
                try:
                    balances = res.json()
                    net_sum = balance_total(balances)
                    if net_sum != 0:
                        res.failure(
                            f"Shared group zero-sum invariant broken: sum = {net_sum}"
                        )
                    else:
                        res.success()
                except (ValueError, TypeError, AttributeError) as exc:
                    res.failure(f"Malformed shared balances response: {exc}")
            else:
                res.failure(f"Shared balances failed with {res.status_code}")

    @task(1)
    def settlements_flow(self):
        """Test settlement creation and retrieval."""
        if not self.peer_id:
            return
        settle_payload = {
            "to_user": self.peer_id,
            "amount_minor": 50,
        }
        self.client.post(
            f"/api/groups/{self.group_id}/settlements",
            json=settle_payload,
            headers={**self.headers, "Idempotency-Key": str(uuid.uuid4())},
            name="/api/groups/[id]/settlements (create)",
        )
        self.client.get(
            f"/api/groups/{self.group_id}/settlements",
            headers=self.headers,
            name="/api/groups/[id]/settlements (list)",
        )
