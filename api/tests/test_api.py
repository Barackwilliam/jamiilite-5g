import secrets

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from billing import wallet
from billing.models import LedgerEntry, Payment, Voucher
from core.tests.factories import make_owner, make_package, make_router
from core.models import Owner


class ApiTestCase(TestCase):
    def setUp(self):
        self.owner = make_owner(username="255712345678")
        self.router = make_router(self.owner, nas_identifier="jl-duka")
        self.package = make_package(self.owner)
        self.client = APIClient()
        self.token = Token.objects.create(user=self.owner.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def url(self, name, *args):
        return reverse(f"api:{name}", args=args)

    def paid_sale(self, amount=500):
        payment = Payment.objects.create(router=self.router, package=self.package, phone="255700000001",
                                         amount=amount, status=Payment.Status.PAID, provider="test", paid_at=timezone.now())
        wallet.credit_sale(payment)
        return payment


class AuthTests(ApiTestCase):
    def test_login_with_phone_returns_token_and_owner(self):
        client = APIClient()
        response = client.post(self.url("login"), {"phone": "0712 345 678", "password": "test-pass-123"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["token"], self.token.key)
        self.assertEqual(response.json()["owner"]["business_name"], "Mama Neema WiFi")

    def test_wrong_password_is_rejected_and_rate_limited(self):
        client = APIClient()
        for _ in range(5):
            self.assertEqual(client.post(self.url("login"), {"phone": "0712345678", "password": "x"}, format="json").status_code, 400)
        self.assertEqual(client.post(self.url("login"), {"phone": "0712345678", "password": "test-pass-123"}, format="json").status_code, 429)

    def test_requests_without_token_are_refused(self):
        self.assertEqual(APIClient().get(self.url("overview")).status_code, 401)

    def test_logout_deletes_token(self):
        self.assertEqual(self.client.post(self.url("logout")).status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.owner.user).exists())
        self.assertEqual(self.client.get(self.url("me")).status_code, 401)

    @override_settings(JAMIILITE_APP_TOKEN_DAYS=30)
    def test_expired_token_is_refused_and_login_issues_new_one(self):
        Token.objects.filter(pk=self.token.pk).update(created=timezone.now() - timezone.timedelta(days=31))
        self.assertEqual(self.client.get(self.url("me")).status_code, 401)
        self.assertFalse(Token.objects.filter(pk=self.token.pk).exists())
        response = APIClient().post(self.url("login"), {"phone": "0712345678", "password": "test-pass-123"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["token"], self.token.key)

    @override_settings(JAMIILITE_APP_TOKEN_DAYS=30)
    def test_login_replaces_stale_token(self):
        Token.objects.filter(pk=self.token.pk).update(created=timezone.now() - timezone.timedelta(days=40))
        response = APIClient().post(self.url("login"), {"phone": "0712345678", "password": "test-pass-123"}, format="json")
        self.assertNotEqual(response.json()["token"], self.token.key)
        self.assertEqual(Token.objects.filter(user=self.owner.user).count(), 1)

    def test_suspended_owner_is_refused(self):
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(self.client.get(self.url("me")).status_code, 403)

    def test_superuser_without_owner_cannot_use_app(self):
        from django.contrib.auth import get_user_model

        admin = get_user_model().objects.create_superuser("bosi", password="test-pass-123")
        client = APIClient()
        response = client.post(self.url("login"), {"phone": "bosi", "password": "test-pass-123"}, format="json")
        self.assertEqual(response.status_code, 403)
        client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=admin).key}")
        self.assertEqual(client.get(self.url("me")).status_code, 403)


class OwnerDataTests(ApiTestCase):
    def test_overview_shows_balance_and_sales(self):
        self.paid_sale(1000)
        data = self.client.get(self.url("overview")).json()
        self.assertEqual(data["balance"], 1000)
        self.assertEqual(data["summary"]["today_amount"], 1000)
        self.assertEqual(len(data["week"]), 7)
        self.assertEqual(data["recent_sales"][0]["package"], "Saa 1")

    def test_owner_only_sees_own_data(self):
        other = make_owner(username="255799999999", business_name="Wengine", phone="255799999999")
        other_router = make_router(other, name="Siri")
        self.assertNotIn("Siri", str(self.client.get(self.url("routers")).json()))
        self.assertEqual(self.client.get(self.url("router_detail", other_router.pk)).status_code, 404)

    def test_router_create_detail_and_actions(self):
        response = self.client.post(self.url("routers"), {"name": "Baa", "wifi_name": "Baa WiFi"}, format="json")
        self.assertEqual(response.status_code, 201)
        router = response.json()
        self.assertIn("/tool fetch", router["setup_command"])
        old = router["setup_command"]
        rotated = self.client.post(self.url("router_action", router["id"]), {"action": "rotate"}, format="json").json()
        self.assertNotEqual(rotated["setup_command"], old)
        self.assertEqual(self.client.post(self.url("router_action", router["id"]), {"action": "boom"}, format="json").status_code, 400)

    def test_packages_create_and_edit(self):
        response = self.client.post(self.url("packages"), {"name": "Mwezi 1", "price": 20000, "duration_minutes": 43200}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        pk = response.json()["id"]
        self.assertEqual(response.json()["duration_minutes"], 43200)
        edited = self.client.patch(self.url("package_detail", pk), {"price": 18000}, format="json").json()
        self.assertEqual(edited["price"], 18000)
        self.assertEqual(edited["duration_minutes"], 43200)
        bad = self.client.post(self.url("packages"), {"name": "", "price": 0, "duration_minutes": 60}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("name", bad.json()["errors"])

    def test_vouchers_create_list_and_pdf(self):
        response = self.client.post(self.url("vouchers"), {"router": self.router.pk, "package": self.package.pk, "count": 3}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["codes"]), 3)
        batch = response.json()["batch"]
        self.assertEqual(self.client.get(self.url("vouchers")).json()["results"][0]["count"], 3)
        pdf = self.client.get(self.url("voucher_pdf", batch))
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertEqual(Voucher.objects.filter(batch=batch).count(), 3)

    @override_settings(JAMIILITE_MIN_WITHDRAWAL=1000)
    def test_withdraw(self):
        self.paid_sale(5000)
        too_much = self.client.post(self.url("withdraw"), {"amount": 9000, "phone": "0712345678", "password": "test-pass-123"}, format="json")
        self.assertEqual(too_much.status_code, 400)
        ok = self.client.post(self.url("withdraw"), {"amount": 3000, "phone": "0712345678", "password": "test-pass-123"}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()["balance"], 2000)
        wallet_data = self.client.get(self.url("wallet")).json()
        self.assertEqual(wallet_data["withdrawals"][0]["amount"], 3000)
        self.assertTrue(LedgerEntry.objects.filter(owner=self.owner, kind=LedgerEntry.Kind.WITHDRAWAL).exists())

    @override_settings(JAMIILITE_MIN_WITHDRAWAL=1000)
    def test_withdraw_needs_correct_password_and_is_rate_limited(self):
        self.paid_sale(5000)
        body = {"amount": 3000, "phone": "0712345678"}
        missing = self.client.post(self.url("withdraw"), body, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("password", missing.json()["errors"])
        for _ in range(4):
            self.client.post(self.url("withdraw"), {**body, "password": "si-yenyewe"}, format="json")
        blocked = self.client.post(self.url("withdraw"), {**body, "password": "test-pass-123"}, format="json")
        self.assertEqual(blocked.status_code, 429)
        self.assertFalse(LedgerEntry.objects.filter(owner=self.owner, kind=LedgerEntry.Kind.WITHDRAWAL).exists())

    def test_errors_use_owner_language(self):
        bad = self.client.post(self.url("packages"), {"name": "", "price": 500, "duration_minutes": 60}, format="json")
        self.assertIn("name", bad.json()["errors"])

    @override_settings(JAMIILITE_APP_VERSION="1.2.0", JAMIILITE_APP_APK_URL="https://example.test/app.apk")
    def test_app_version_is_public(self):
        data = APIClient().get(self.url("app_version")).json()
        self.assertEqual(data["latest_version"], "1.2.0")
        self.assertEqual(data["apk_url"], "https://example.test/app.apk")


class SignupTests(TestCase):
    """Kufungua akaunti ndani ya app (`auth/signup/`)."""

    # password ya nasibu kila jaribio, ili kusiwe na password iliyoandikwa kwenye code
    strong = secrets.token_urlsafe(12) + "-7a"

    def post(self, **data):
        body = {"business_name": "Kariakoo WiFi", "phone": "0713 000 111", "password": self.strong, "language": "sw"}
        body.update(data)
        return APIClient().post(reverse("api:signup"), body, format="json")

    def test_signup_creates_owner_and_returns_working_token(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        owner = Owner.objects.get(user__username="255713000111")
        self.assertEqual(owner.business_name, "Kariakoo WiFi")
        self.assertEqual(owner.language, "sw")
        self.assertIn("trial_days", response.json())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {response.json()['token']}")
        self.assertEqual(client.get(reverse("api:me")).status_code, 200)

    def test_existing_phone_and_weak_password_are_refused(self):
        self.assertEqual(self.post().status_code, 201)
        errors = self.post(business_name="Nyingine").json()["errors"]
        self.assertIn("phone", errors)
        errors = self.post(phone="0713 999 888", password="123").json()["errors"]
        self.assertIn("password", errors)
        self.assertNotIn("password2", errors)

    def test_signup_is_rate_limited_per_ip(self):
        for i in range(10):
            self.post(phone=f"07130002{i:02d}")
        self.assertEqual(self.post(phone="0713 000 299").status_code, 429)
