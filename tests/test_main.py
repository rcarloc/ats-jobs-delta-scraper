import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.main import _sanitize_store_name, _state_key, run_actor


class _FakeManager:
    def __init__(self, limit: int):
        self._limit = limit

    def calculate_max_event_charge_count_within_limit(self, event_name: str) -> int:
        return self._limit

    def get_pricing_info(self):
        return type("PricingInfo", (), {"is_pay_per_event": True})()


class _FakeKV:
    def __init__(self):
        self.data = {}

    async def get_value(self, key):
        return self.data.get(key)

    async def set_value(self, key, val):
        self.data[key] = val


class TestMainHelpers(unittest.TestCase):
    def test_sanitize_and_key(self):
        self.assertEqual(_sanitize_store_name("my_store/1!"), "my-store-1")
        self.assertEqual(_sanitize_store_name(""), "ats-jobs-delta-state")
        self.assertEqual(len(_state_key("https://jobs.ashbyhq.com/linear")), 30)

    def test_run_actor_delta_and_budget(self):
        fake_kv = _FakeKV()
        fake_mgr = _FakeManager(limit=1)
        pushed = []
        charged = []

        sample_jobs = [
            {"jobKey": "ashby:linear:1", "jobId": "1", "ats": "ashby", "companySlug": "linear", "title": "Eng 1"},
            {"jobKey": "ashby:linear:2", "jobId": "2", "ats": "ashby", "companySlug": "linear", "title": "Eng 2"},
        ]

        async def _push(rows):
            pushed.extend(rows)

        async def _charge(event_name, count, idempotency_key):
            charged.append((event_name, count, idempotency_key))
            return type("Receipt", (), {"charged_count": count})()

        with patch("src.main.Actor.get_charging_manager", return_value=fake_mgr), \
             patch("src.main.Actor.open_key_value_store", new=AsyncMock(return_value=fake_kv)), \
             patch("src.main.Actor.push_data", new=_push), \
             patch("src.main.Actor.charge", new=_charge), \
             patch("src.main.resolve_and_fetch", new=AsyncMock(return_value=sample_jobs)):
            asyncio.run(run_actor({"companies": ["https://jobs.ashbyhq.com/linear"], "deltaMode": True}))

        # Budget limit was 1, so only 1 billable job pushed & charged
        self.assertEqual(len(pushed), 1)
        self.assertEqual(charged, [("job", 1, "company-0")])


if __name__ == "__main__":
    unittest.main()
