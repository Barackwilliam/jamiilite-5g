import secrets

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Owner


class AuthPagesTests(TestCase):
    # password za nasibu kila jaribio, ili kusiwe na password iliyoandikwa kwenye code
    strong = secrets.token_urlsafe(12) + "-7a"
    other = secrets.token_urlsafe(12) + "-8b"

    def test_signup_is_short_and_shows_no_sample_data(self):
        response = self.client.get(reverse("dashboard:signup"))
        self.assertContains(response, "jamiilite-muhuri.webp")
        self.assertContains(response, "data-strength=")
        self.assertContains(response, "ui/auth.js")
        self.assertContains(response, 'name="password1"')
        # sehemu tatu tu: hakuna kurudia password wala kuchagua lugha, wala mauzo ya mfano
        self.assertNotContains(response, 'name="password2"')
        self.assertNotContains(response, 'type="radio"')
        self.assertNotContains(response, "128,500")
        self.assertNotContains(response, "data-auth-feed")

    def test_signup_without_repeat_password_uses_page_language(self):
        response = self.client.post(
            reverse("dashboard:signup") + "?lang=en",
            {"business_name": "Sinza WiFi", "phone": "0712 000 333", "password1": self.strong, "language": "en"},
        )
        self.assertEqual(response.status_code, 302)
        owner = Owner.objects.get(user__username="255712000333")
        self.assertEqual(owner.language, "en")

    def test_repeat_password_still_has_to_match_when_sent(self):
        self.client.post(
            reverse("dashboard:signup"),
            {"business_name": "Sinza WiFi", "phone": "0712 000 444", "password1": self.strong, "password2": self.other},
        )
        self.assertFalse(get_user_model().objects.filter(username="255712000444").exists())

    def test_login_in_english(self):
        response = self.client.get(reverse("dashboard:login"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "Welcome back")
        self.assertContains(response, 'data-show-label="Show password"')
