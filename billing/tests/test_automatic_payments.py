from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from billing import subscriptions, wallet
from billing.models import LedgerEntry, Payment, SubscriptionCharge, SubscriptionPayment, Voucher
from billing.providers import pesapal
from billing.tests.test_pesapal import PESAPAL, FakePesapal
from core.tests.factories import make_owner, make_package, make_router


@override_settings(**PESAPAL)
class ReversalTests(TestCase):
    """Pesa ya mteja ikirudishwa (chargeback), mauzo yanaondolewa na vocha inaisha."""

    def setUp(self):
        cache.clear()
        owner = make_owner(business_name="Neema WiFi")
        self.owner = owner
        self.router = make_router(owner, slug="neema")
        self.package = make_package(owner, name="Siku 1", price=1000, duration_minutes=1440)
        self.fake = FakePesapal()
        patcher = mock.patch.object(pesapal, "_call", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ipn(self, payment):
        return self.client.get(reverse("billing:pesapal_ipn"), {
            "OrderTrackingId": payment.provider_reference, "OrderMerchantReference": str(payment.pk),
        })

    def paid_payment(self):
        self.client.post(reverse("portal:pay", args=["neema"]), {"package": self.package.pk, "phone": "0712345678"})
        payment = Payment.objects.latest("created_at")
        self.fake.status = {"status_code": 1, "amount": 1000.0, "merchant_reference": str(payment.pk)}
        self.ipn(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        return payment

    def test_reversed_payment_is_taken_back(self):
        payment = self.paid_payment()
        self.assertEqual(wallet.balance(self.owner), 1000)
        self.fake.status = {"status_code": 3, "payment_status_description": "Reversed", "merchant_reference": str(payment.pk)}
        self.assertEqual(self.ipn(payment).json()["status"], 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REVERSED)
        self.assertEqual(wallet.balance(self.owner), 0)
        self.assertTrue(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.SALE_REVERSAL, amount=-1000).exists())
        self.assertTrue(Voucher.objects.get(payment=payment).is_expired())
        # IPN ikirudiwa: hakuna makato ya pili.
        self.ipn(payment)
        self.assertEqual(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.SALE_REVERSAL).count(), 1)

    def test_paid_payment_still_completed_stays_paid(self):
        payment = self.paid_payment()
        self.ipn(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(wallet.balance(self.owner), 1000)

    def test_reversed_before_paid_is_just_failed(self):
        self.client.post(reverse("portal:pay", args=["neema"]), {"package": self.package.pk, "phone": "0712345678"})
        payment = Payment.objects.latest("created_at")
        self.fake.status = {"status_code": 3, "payment_status_description": "Reversed", "merchant_reference": str(payment.pk)}
        self.ipn(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertFalse(Voucher.objects.exists())


class MobileSubscriptionSandboxTests(TestCase):
    def setUp(self):
        self.owner = make_owner(trial_ends_at=timezone.now() - timedelta(days=1))

    def test_sandbox_payment_extends_subscription(self):
        sub_payment = subscriptions.start_mobile_payment(self.owner, 3, "255712345678")
        self.assertEqual(sub_payment.status, SubscriptionPayment.Status.PAID)
        self.assertEqual(sub_payment.amount, 30000)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.has_active_subscription())
        self.assertEqual(sub_payment.charge.source, SubscriptionCharge.Source.MOBILE)
        # Salio la mmiliki halikuguswa.
        self.assertEqual(wallet.balance(self.owner), 0)

    def test_confirm_twice_charges_once(self):
        sub_payment = subscriptions.start_mobile_payment(self.owner, 1, "255712345678")
        subscriptions.confirm_mobile_payment(sub_payment.pk)
        self.assertEqual(SubscriptionCharge.objects.count(), 1)

    def test_dashboard_pay_by_phone(self):
        self.client.force_login(self.owner.user)
        response = self.client.post(reverse("dashboard:subscription"), {"pay_with": "mobile", "months": "1", "phone": "0712 345 678"})
        sub_payment = SubscriptionPayment.objects.get()
        self.assertRedirects(response, reverse("dashboard:subscription_payment", args=[sub_payment.pk]))
        page = self.client.get(response["Location"])
        self.assertEqual(page.status_code, 200)
        self.assertEqual(sub_payment.phone, "255712345678")

    def test_bad_phone_is_refused(self):
        self.client.force_login(self.owner.user)
        self.client.post(reverse("dashboard:subscription"), {"pay_with": "mobile", "months": "1", "phone": "123"})
        self.assertFalse(SubscriptionPayment.objects.exists())

    def test_other_owner_cannot_see_payment(self):
        sub_payment = subscriptions.start_mobile_payment(self.owner, 1, "255712345678")
        other = make_owner(username="mwingine", phone="255713000000")
        self.client.force_login(other.user)
        response = self.client.get(reverse("dashboard:subscription_payment", args=[sub_payment.pk]))
        self.assertEqual(response.status_code, 404)


@override_settings(**PESAPAL)
class MobileSubscriptionPesapalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_owner(trial_ends_at=timezone.now() - timedelta(days=1))
        self.fake = FakePesapal()
        patcher = mock.patch.object(pesapal, "_call", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.owner.user)

    def start(self):
        response = self.client.post(reverse("dashboard:subscription"), {"pay_with": "mobile", "months": "1", "phone": "0712345678"})
        return SubscriptionPayment.objects.get(), response

    def ipn(self, sub_payment):
        return self.client.get(reverse("billing:pesapal_ipn"), {
            "OrderTrackingId": sub_payment.provider_reference, "OrderMerchantReference": str(sub_payment.pk),
        })

    def test_owner_is_sent_to_pesapal_and_ipn_activates(self):
        sub_payment, response = self.start()
        self.assertEqual(response["Location"], "https://cybqa.pesapal.com/iframe/trk-1")
        order = next(p for _m, path, p in self.fake.calls if path == "/Transactions/SubmitOrderRequest")
        self.assertEqual(order["amount"], 10000)
        self.assertTrue(order["callback_url"].startswith("https://jamiilite.example.com/dashboard/usajili/malipo/"))
        self.fake.status = {"status_code": 1, "amount": 10000.0, "confirmation_code": "AIR1", "merchant_reference": str(sub_payment.pk)}
        self.assertEqual(self.ipn(sub_payment).json()["status"], 200)
        sub_payment.refresh_from_db()
        self.assertEqual((sub_payment.status, sub_payment.confirmation_code), (SubscriptionPayment.Status.PAID, "AIR1"))
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.has_active_subscription())

    def test_wrong_amount_does_not_activate(self):
        sub_payment, _ = self.start()
        self.fake.status = {"status_code": 1, "amount": 100.0, "merchant_reference": str(sub_payment.pk)}
        self.ipn(sub_payment)
        sub_payment.refresh_from_db()
        self.assertEqual(sub_payment.status, SubscriptionPayment.Status.PENDING)

    def test_return_page_asks_pesapal(self):
        sub_payment, _ = self.start()
        self.fake.status = {"status_code": 1, "amount": 10000.0, "merchant_reference": str(sub_payment.pk)}
        page = self.client.get(reverse("dashboard:subscription_payment", args=[sub_payment.pk]))
        self.assertEqual(page.status_code, 200)
        sub_payment.refresh_from_db()
        self.assertEqual(sub_payment.status, SubscriptionPayment.Status.PAID)

    def test_too_many_requests_are_blocked(self):
        for _ in range(4):
            self.client.post(reverse("dashboard:subscription"), {"pay_with": "mobile", "months": "1", "phone": "0712345678"})
        self.assertEqual(SubscriptionPayment.objects.count(), 3)
