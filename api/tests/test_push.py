from unittest import mock

from django.test import override_settings

from api import push
from api.models import Device
from billing import wallet
from billing.models import Payment
from billing.services import confirm_payment
from core.tests.factories import make_owner

from .test_api import ApiTestCase


class DeviceApiTests(ApiTestCase):
    def test_register_and_remove_device(self):
        resp = self.client.post(self.url("devices"), {"token": "fcm-abc"}, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertFalse(resp.json()["push_enabled"])
        # Kujisajili tena hakurudufishi.
        self.client.post(self.url("devices"), {"token": "fcm-abc"}, format="json")
        self.assertEqual(Device.objects.filter(owner=self.owner).count(), 1)
        self.client.delete(self.url("devices"), {"token": "fcm-abc"}, format="json")
        self.assertFalse(Device.objects.exists())

    def test_empty_token_refused(self):
        resp = self.client.post(self.url("devices"), {"token": ""}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_token_moves_to_new_owner(self):
        other = make_owner(username="255799999999")
        Device.objects.create(owner=other, token="fcm-shared")
        self.client.post(self.url("devices"), {"token": "fcm-shared"}, format="json")
        self.assertEqual(Device.objects.get(token="fcm-shared").owner, self.owner)

    def test_old_devices_trimmed(self):
        for i in range(push.MAX_DEVICES + 3):
            self.client.post(self.url("devices"), {"token": f"fcm-{i}"}, format="json")
        self.assertEqual(self.owner.devices.count(), push.MAX_DEVICES)

    def test_logout_removes_device(self):
        Device.objects.create(owner=self.owner, token="fcm-me")
        self.client.post(self.url("logout"), {"device": "fcm-me"}, format="json")
        self.assertFalse(Device.objects.exists())


@override_settings(FIREBASE_SERVICE_ACCOUNT='{"project_id": "demo"}')
class PushEventTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        Device.objects.create(owner=self.owner, token="fcm-owner")
        patcher = mock.patch.object(push, "_run")
        self.run = patcher.start()
        self.addCleanup(patcher.stop)

    def _flush(self, callbacks):
        for cb in callbacks:
            cb()
        for t in list(push.threading.enumerate()):
            if t.daemon and t is not push.threading.current_thread():
                t.join(timeout=1)

    def test_sale_notifies_owner(self):
        payment = Payment.objects.create(router=self.router, package=self.package, phone="255700000001",
                                         amount=1500, provider="test")
        with self.captureOnCommitCallbacks() as callbacks:
            confirm_payment(payment.pk)
        self._flush(callbacks)
        tokens, title, body, data = self.run.call_args.args
        self.assertEqual(tokens, ["fcm-owner"])
        self.assertIn("1,500", title)
        self.assertEqual(data["kind"], "sale")

    def test_sale_title_follows_owner_language(self):
        self.owner.language = "sw"
        self.owner.save()
        payment = Payment.objects.create(router=self.router, package=self.package, phone="255700000001",
                                         amount=500, provider="test")
        with self.captureOnCommitCallbacks() as callbacks:
            confirm_payment(payment.pk)
        self._flush(callbacks)
        self.assertTrue(self.run.call_args.args[1].startswith("Mauzo mapya"))

    def test_withdrawal_paid_and_rejected_notify(self):
        self.paid_sale(5000)
        first = wallet.request_withdrawal(self.owner, 2000, "255712345678")
        second = wallet.request_withdrawal(self.owner, 1000, "255712345678")
        with self.captureOnCommitCallbacks() as callbacks:
            wallet.mark_withdrawal_paid(first.pk, by=None)
            wallet.reject_withdrawal(second.pk, by=None)
        self._flush(callbacks)
        kinds = [c.args[3]["kind"] for c in self.run.call_args_list]
        self.assertEqual(kinds, ["withdrawal", "withdrawal"])
        self.assertIn("0712345678", self.run.call_args_list[0].args[2])

    def test_no_devices_no_push(self):
        Device.objects.all().delete()
        payment = Payment.objects.create(router=self.router, package=self.package, phone="255700000001",
                                         amount=500, provider="test")
        with self.captureOnCommitCallbacks() as callbacks:
            confirm_payment(payment.pk)
        self.assertEqual(callbacks, [])


class PushDisabledTests(ApiTestCase):
    def test_disabled_without_service_account(self):
        Device.objects.create(owner=self.owner, token="fcm-owner")
        with self.captureOnCommitCallbacks() as callbacks:
            push.notify(self.owner, "a", "b")
        self.assertEqual(callbacks, [])


class DeliverTests(ApiTestCase):
    def test_dead_tokens_removed_and_payload_shape(self):
        Device.objects.create(owner=self.owner, token="fcm-alive")
        Device.objects.create(owner=self.owner, token="fcm-dead")
        sent_bodies = []

        def fake_request(method, url, body, timeout, headers):
            sent_bodies.append(body)
            if b"fcm-dead" in body:
                return mock.Mock(status=404, data=b'{"error":{"status":"NOT_FOUND","details":[{"errorCode":"UNREGISTERED"}]}}')
            return mock.Mock(status=200, data=b"{}")

        pool = mock.Mock(request=mock.Mock(side_effect=fake_request))
        with mock.patch.object(push, "_access_token", return_value=("tok", "demo")), \
                mock.patch("urllib3.PoolManager", return_value=pool):
            sent = push._deliver(["fcm-alive", "fcm-dead"], "T", "B", {"kind": "sale", "id": 3})
        self.assertEqual(sent, 1)
        self.assertEqual(list(Device.objects.values_list("token", flat=True)), ["fcm-alive"])
        self.assertIn(b'"channel_id": "jamiilite_events"', sent_bodies[0])
        self.assertIn(b'"id": "3"', sent_bodies[0])
        self.assertIn("projects/demo/messages:send", pool.request.call_args.args[1])
