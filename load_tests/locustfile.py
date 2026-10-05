import uuid

from locust import HttpUser, between, task


class ExpenseUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        # Register a unique user
        email = f"locust_{uuid.uuid4()}@test.com"
        res = self.client.post(
            "/api/users/register", json={"email": email, "password": "pass"}
        )
        if res.status_code == 200:
            self.token = res.json()["access_token"]
            self.headers = {"Authorization": f"Bearer {self.token}"}
            self.user_id = res.json()["id"]

            # Create a group for them
            g_res = self.client.post(
                "/api/groups/",
                json={"name": "Locust Group", "currency": "USD"},
                headers=self.headers,
            )
            self.group_id = g_res.json()["id"]
        else:
            self.headers = {}
            self.group_id = None

    @task(3)  # Weight 3 - Read heavy
    def get_balances(self):
        if self.group_id:
            self.client.get(
                f"/api/groups/{self.group_id}/balances", headers=self.headers
            )

    @task(1)  # Weight 1 - Write
    def post_expense(self):
        if self.group_id:
            payload = {
                "description": "Load test expense",
                "amount_minor": 100,
                "splits": [{"user_id": self.user_id, "amount_minor": 100}],
            }
            req_headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4())}
            self.client.post(
                f"/api/groups/{self.group_id}/expenses",
                json=payload,
                headers=req_headers,
            )
