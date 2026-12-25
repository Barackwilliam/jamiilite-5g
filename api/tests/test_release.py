import json
import tempfile

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from api.release import MANIFEST_PATH, latest_release


@override_settings(
    JAMIILITE_APP_VERSION="",
    MEDIA_URL="/media/",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class AppReleaseTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        override = override_settings(MEDIA_ROOT=self.media.name)
        override.enable()
        self.addCleanup(override.disable)
        cache.clear()
        self.addCleanup(cache.clear)

    def publish(self, **extra):
        manifest = {"version": "1.0.3", "build": 7, "apk_path": "app/jamiilite-5g-1.0.3.apk",
                    "size_bytes": 23068672, "min_version": "1.0.0", **extra}
        default_storage.save(MANIFEST_PATH, ContentFile(json.dumps(manifest).encode()))

    def test_no_release_yet_is_empty(self):
        self.assertEqual(latest_release(), {})
        page = self.client.get(reverse("pages:app"))
        self.assertContains(page, "App inakuja hivi karibuni")

    def test_release_comes_from_storage_manifest(self):
        self.publish()
        data = APIClient().get(reverse("api:app_version")).json()
        self.assertEqual(data["latest_version"], "1.0.3")
        self.assertEqual(data["latest_build"], 7)
        self.assertEqual(data["min_version"], "1.0.0")
        self.assertEqual(data["apk_url"], "http://testserver/media/app/jamiilite-5g-1.0.3.apk")
        self.assertTrue(data["download_page"].endswith("/app/"))

    def test_notes_follow_language_and_are_trimmed(self):
        self.publish(notes={"en": ["New menu", " ", "x" * 300] + ["more"] * 10, "sw": ["Menu mpya"], "fr": ["Nouveau"]})
        en = APIClient().get(reverse("api:app_version")).json()["notes"]
        self.assertEqual(en[0], "New menu")
        self.assertEqual(len(en[1]), 140)
        self.assertEqual(len(en), 6)
        sw = APIClient().get(reverse("api:app_version"), HTTP_ACCEPT_LANGUAGE="sw").json()["notes"]
        self.assertEqual(sw, ["Menu mpya"])
        self.assertNotIn("fr", latest_release()["notes"])

    def test_missing_notes_are_empty(self):
        self.publish()
        self.assertEqual(APIClient().get(reverse("api:app_version")).json()["notes"], [])

    def test_download_page_links_the_apk(self):
        self.publish()
        page = self.client.get(reverse("pages:app"))
        self.assertContains(page, "/media/app/jamiilite-5g-1.0.3.apk")
        self.assertContains(page, "22.0 MB")

    def test_download_page_walks_through_every_install_step(self):
        self.publish()
        page = self.client.get(reverse("pages:app"), HTTP_ACCEPT_LANGUAGE="sw")
        self.assertContains(page, 'class="ap-step"', count=7)
        for button in ("Download anyway", "Allow from this source", "Install anyway"):
            self.assertContains(page, button)
        self.assertContains(page, "img/app/home")

    def test_homepage_links_to_app(self):
        page = self.client.get(reverse("pages:home"))
        self.assertContains(page, 'class="lp-app-link" href="%s"' % reverse("pages:app"))

    @override_settings(JAMIILITE_APP_VERSION="2.0.0", JAMIILITE_APP_APK_URL="https://example.test/app.apk")
    def test_env_overrides_manifest(self):
        self.publish()
        self.assertEqual(latest_release()["version"], "2.0.0")

    def test_broken_manifest_does_not_crash(self):
        default_storage.save(MANIFEST_PATH, ContentFile(b"{not json"))
        with self.assertLogs("api.release", level="WARNING"):
            self.assertEqual(latest_release(), {})


@override_settings(
    JAMIILITE_APP_VERSION="",
    MEDIA_URL="/media/",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class SplitApkTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        override = override_settings(MEDIA_ROOT=self.media.name)
        override.enable()
        self.addCleanup(override.disable)
        cache.clear()
        self.addCleanup(cache.clear)

    def test_version_lists_small_apk_per_phone_type(self):
        manifest = {"version": "1.5.0", "build": 20, "apk_path": "app/all.apk", "size_bytes": 30,
                    "apks": {"arm64-v8a": {"path": "app/arm64.apk", "size_bytes": 14},
                             "armeabi-v7a": {"path": "app/arm.apk", "size_bytes": 12},
                             "x86": {"path": "app/x86.apk"}}}
        default_storage.save(MANIFEST_PATH, ContentFile(json.dumps(manifest).encode()))
        data = APIClient().get(reverse("api:app_version")).json()
        self.assertTrue(data["apk_url"].endswith("/media/app/all.apk"))
        self.assertEqual(sorted(data["apks"]), ["arm64-v8a", "armeabi-v7a"])
        self.assertTrue(data["apks"]["arm64-v8a"]["url"].endswith("/media/app/arm64.apk"))
        self.assertEqual(data["apks"]["armeabi-v7a"]["size_bytes"], 12)

    def test_old_manifest_has_no_split_apks(self):
        manifest = {"version": "1.4.1", "build": 14, "apk_path": "app/all.apk", "size_bytes": 30}
        default_storage.save(MANIFEST_PATH, ContentFile(json.dumps(manifest).encode()))
        self.assertEqual(APIClient().get(reverse("api:app_version")).json()["apks"], {})
