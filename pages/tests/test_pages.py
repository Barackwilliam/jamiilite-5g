from django.test import TestCase, override_settings
from django.urls import reverse


class PublicPagesTests(TestCase):
    def test_pages_render(self):
        for name, text in [
            ("pages:home", "Uza WiFi yako kiotomatiki"),
            ("pages:mahitaji", "Una router gani sasa hivi?"),
            ("pages:mwongozo", "Bandika mstari kwenye Terminal"),
        ]:
            with self.subTest(name):
                self.assertContains(self.client.get(reverse(name)), text)

    def test_mwongozo_uses_mikrotik_app_without_hotspot_setup(self):
        body = self.client.get(reverse("pages:mwongozo")).content.decode()
        self.assertEqual(body.count('class="scene"'), 8)
        self.assertIn("play.google.com/store/apps/details?id=com.mikrotik.android.tikapp", body)
        for name in ("login", "quicksetup", "home", "terminal"):
            self.assertIn(f"img/mikrotik/{name}.webp", body)
        self.assertIn("MAIN MENU", body)
        self.assertNotIn("Hotspot Setup", body)

    @override_settings(JAMIILITE_WHATSAPP_NUMBER="255712345678")
    def test_whatsapp_button_uses_configured_number(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "https://wa.me/255712345678?text=")

    @override_settings(JAMIILITE_WHATSAPP_NUMBER="")
    def test_without_whatsapp_number_cta_points_to_requirements(self):
        response = self.client.get(reverse("pages:home"))
        self.assertNotContains(response, "wa.me")
        self.assertContains(response, f'href="{reverse("pages:mahitaji")}"')

    @override_settings(JAMIILITE_MONTHLY_FEE=10000, JAMIILITE_TRIAL_DAYS=14)
    def test_pricing_uses_monthly_fee_and_trial(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "Tsh 10,000<span>/mwezi</span>")
        self.assertContains(response, "Siku 14 za majaribio bure")
        self.assertContains(response, "vifurushi <strong>20</strong> tu")
        self.assertContains(response, "bila kamisheni")


class LandingLanguageTests(TestCase):
    def test_landing_has_simulator_and_language_switch(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "data-sim")
        self.assertContains(response, "img/hero-router")
        self.assertContains(response, "img/skyline")
        self.assertContains(response, 'href="/?lang=en"')

    def test_public_pages_in_english(self):
        for name, text in [
            ("pages:home", "by itself."),
            ("pages:mahitaji", "Which router do you have right now?"),
            ("pages:mwongozo", "Connect your router in 8 steps"),
        ]:
            with self.subTest(name):
                response = self.client.get(reverse(name) + "?lang=en")
                self.assertContains(response, text)
                self.assertContains(response, '<html lang="en">')

    def test_landing_has_packet_journey_and_tabs(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "data-journey")
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, "limit-uptime")
        self.assertNotContains(response, "si data halisi")

    def test_landing_scripts_are_embedded_without_extra_requests(self):
        response = self.client.get(reverse("pages:home") + "?lang=en")
        self.assertContains(response, 'id="landing-i18n"')
        self.assertContains(response, "1 hour")
        self.assertNotContains(response, reverse("javascript-catalog"))


class SideMenuTests(TestCase):
    def test_side_menu_has_every_section(self):
        for url in ["/", reverse("pages:mahitaji"), reverse("pages:makala")]:
            with self.subTest(url):
                html = self.client.get(url).content.decode()
                self.assertIn('id="menyu"', html)
                self.assertIn('aria-controls="menyu"', html)
                for name in ("pages:mahitaji", "pages:mwongozo", "pages:makala", "dashboard:login",
                             "dashboard:signup", "pages:masharti", "pages:faragha"):
                    self.assertIn(f'href="{reverse(name)}"', html)
