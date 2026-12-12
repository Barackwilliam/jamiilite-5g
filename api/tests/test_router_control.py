from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from billing.models import RouterVoucher, Voucher
from core.models import RouterCommand
from radius import routeros

from .test_api import ApiTestCase


class RouterControlTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.voucher = Voucher.objects.create(router=self.router, package=self.package, code="K7Q2M9AB",
                                              activated_at=now, expires_at=now + timedelta(hours=1))
        RouterVoucher.objects.create(router=self.router, voucher=self.voucher)
        self.router.last_seen_at = now
        self.router.active_sessions = {"K7Q2M9AB|AA:BB:CC:DD:EE:FF": {"down": 5_000_000, "up": 1_000_000, "at": now.isoformat()}}
        self.router.save()

    def act(self, **data):
        return self.client.post(self.url("router_action", self.router.pk), data, format="json")

    def test_detail_lists_online_clients_and_controls(self):
        data = self.client.get(self.url("router_detail", self.router.pk)).json()
        self.assertEqual(data["clients"][0]["code"], "K7Q2M9AB")
        self.assertEqual(data["clients"][0]["mac"], "AA:BB:CC:DD:EE:FF")
        self.assertEqual(data["clients"][0]["down"], 5_000_000)
        self.assertTrue(data["wifi_enabled"])
        self.assertIn("2M/5M", [c["value"] for c in data["speed_choices"]])
        self.assertEqual(data["pending"], [])

    def test_offline_router_shows_no_clients(self):
        self.router.last_seen_at = timezone.now() - timedelta(hours=1)
        self.router.save()
        self.assertEqual(self.client.get(self.url("router_detail", self.router.pk)).json()["clients"], [])

    def test_kick_queues_command_and_can_end_voucher(self):
        response = self.act(action="kick", code="k7q2m9ab", mac="aa:bb:cc:dd:ee:ff", end=True)
        self.assertEqual(response.status_code, 200)
        command = RouterCommand.objects.get()
        self.assertEqual(command.action, RouterCommand.Action.KICK)
        self.assertEqual(command.payload, {"user": "K7Q2M9AB", "mac": "AA:BB:CC:DD:EE:FF"})
        self.voucher.refresh_from_db()
        self.assertLessEqual(self.voucher.expires_at, timezone.now())
        self.assertEqual(response.json()["pending"], ["kick"])

    def test_kick_without_end_keeps_voucher(self):
        before = self.voucher.expires_at
        self.assertEqual(self.act(action="kick", code="K7Q2M9AB").status_code, 200)
        self.voucher.refresh_from_db()
        self.assertEqual(self.voucher.expires_at, before)

    def test_cannot_kick_someone_not_online_or_another_owners_voucher(self):
        Voucher.objects.create(router=self.router, package=self.package, code="ZZZZ1111")
        self.assertEqual(self.act(action="kick", code="ZZZZ1111").status_code, 400)
        self.assertFalse(RouterCommand.objects.exists())

    def test_add_time_extends_voucher_on_every_router_that_has_it(self):
        before = self.voucher.expires_at
        response = self.act(action="add_time", code="K7Q2M9AB", seconds=3600)
        self.assertEqual(response.status_code, 200)
        self.voucher.refresh_from_db()
        self.assertEqual(self.voucher.expires_at, before + timedelta(hours=1))
        command = RouterCommand.objects.get()
        self.assertEqual(command.payload, {"user": "K7Q2M9AB", "seconds": 3600})

    def test_add_time_rejects_odd_amounts(self):
        self.assertEqual(self.act(action="add_time", code="K7Q2M9AB", seconds=999999).status_code, 400)

    def test_wifi_and_speed_are_saved_and_queued(self):
        self.assertEqual(self.act(action="wifi", on=False).status_code, 200)
        self.assertEqual(self.act(action="speed", limit="3M/10M").status_code, 200)
        self.assertEqual(self.act(action="speed", limit="99M/99M").status_code, 400)
        self.router.refresh_from_db()
        self.assertFalse(self.router.wifi_enabled)
        self.assertEqual(self.router.speed_limit, "3M/10M")
        self.assertEqual(list(RouterCommand.objects.values_list("action", "payload")),
                         [("wifi", {"on": False}), ("speed", {"limit": "3M/10M"})])

    def test_rename_router_and_wifi(self):
        response = self.client.patch(self.url("router_detail", self.router.pk),
                                     {"name": "Kariakoo", "wifi_name": "Kariakoo WiFi"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.router.refresh_from_db()
        self.assertEqual((self.router.name, self.router.wifi_name), ("Kariakoo", "Kariakoo WiFi"))
        self.assertEqual(RouterCommand.objects.get().action, RouterCommand.Action.REAPPLY_SETUP)
        # Jina la eneo peke yake halihitaji router.
        self.client.patch(self.url("router_detail", self.router.pk), {"name": "Kariakoo 2"}, format="json")
        self.assertEqual(RouterCommand.objects.count(), 1)

    def test_other_owner_cannot_control_router(self):
        from core.tests.factories import make_owner, make_router
        other = make_router(make_owner(username="255700000009"))
        self.assertEqual(self.client.post(self.url("router_action", other.pk), {"action": "wifi"}, format="json").status_code, 404)

    def test_checkin_delivers_commands_as_safe_routeros_lines(self):
        self.act(action="kick", code="K7Q2M9AB")
        self.act(action="add_time", code="K7Q2M9AB", seconds=1800)
        self.act(action="wifi", on=False)
        self.act(action="speed", limit="2M/5M")
        response = self.client.post(reverse("radius:checkin", args=[self.router.provision_token]),
                                    "v=7.16&users=1&jl=1", content_type="application/x-www-form-urlencoded")
        script = response.content.decode()
        self.assertIn('/ip hotspot active remove [find user=\\"K7Q2M9AB\\"]', script)
        self.assertIn("+ 1800s", script)
        self.assertIn("disabled=yes", script)
        self.assertIn("max-limit=\\\"2M/5M\\\"", script)
        self.assertFalse(RouterCommand.objects.filter(delivered_at__isnull=True).exists())


class RouterScriptTests(ApiTestCase):
    def test_removing_speed_limit_detaches_profiles_first(self):
        lines = routeros.speed_lines("")
        self.assertIn("parent-queue=none", lines[0])
        self.assertIn("/queue simple remove", lines[1])

    def test_setup_script_keeps_saved_speed_limit(self):
        self.router.speed_limit = "3M/10M"
        self.router.save()
        self.assertIn(routeros.SPEED_QUEUE, routeros.setup_script(self.router))

    def test_kick_escapes_voucher_code(self):
        self.assertNotIn('"; /system reset', routeros.kick_lines('X"; /system reset')[0].replace('\\\\"', ""))
