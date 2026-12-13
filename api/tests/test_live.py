from core.models import NetworkEvent
from core.tests.factories import make_owner, make_router

from .test_api import ApiTestCase


class LiveTests(ApiTestCase):
    def event(self, kind=NetworkEvent.Kind.AUTH_ACCEPT, router=None, **extra):
        return NetworkEvent.objects.create(router=router or self.router, kind=kind, mac="AA:BB:CC:DD:EE:FF", **extra)

    def test_first_load_has_stats_routers_and_recent_events(self):
        self.paid_sale(1000)
        self.event()
        self.event(NetworkEvent.Kind.AUTH_REJECT, detail="Vocha si sahihi")
        data = self.client.get(self.url("live")).json()
        self.assertTrue(data["backfill"])
        self.assertEqual([e["kind"] for e in data["events"]], ["auth_accept", "auth_reject"])
        self.assertEqual(data["events"][0]["device"], "…EE:FF")
        self.assertEqual(data["stats"]["today_amount"], 1000)
        self.assertEqual(data["stats"]["accepts"], 1)
        self.assertEqual(data["stats"]["rejects"], 1)
        self.assertEqual(data["routers"][0]["name"], self.router.name)
        self.assertEqual(data["cursor"], data["events"][-1]["id"])

    def test_since_returns_only_new_events(self):
        first = self.event()
        newer = self.event(NetworkEvent.Kind.ACCT_STOP)
        data = self.client.get(self.url("live"), {"since": first.id}).json()
        self.assertFalse(data["backfill"])
        self.assertEqual([e["id"] for e in data["events"]], [newer.id])

    def test_other_owners_events_are_hidden(self):
        other = make_router(make_owner(username="255700000999"), nas_identifier="jl-other")
        self.event(router=other)
        data = self.client.get(self.url("live")).json()
        self.assertEqual(data["events"], [])
        self.assertEqual([r["id"] for r in data["routers"]], [self.router.id])

    def test_needs_token(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.url("live")).status_code, 401)
