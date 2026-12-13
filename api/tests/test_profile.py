import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from .test_api import ApiTestCase

MEDIA = tempfile.mkdtemp()


def png(size=(600, 400)):
    out = io.BytesIO()
    Image.new("RGB", size, (245, 166, 35)).save(out, "PNG")
    return SimpleUploadedFile("logo.png", out.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ProfileTests(ApiTestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def patch(self, data, fmt="json"):
        return self.client.patch(self.url("me"), data, format=fmt)

    def test_rename_business_and_language(self):
        response = self.patch({"business_name": "  Kariakoo WiFi ", "language": "sw"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["business_name"], "Kariakoo WiFi")
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.language, "sw")

    def test_empty_name_is_rejected(self):
        response = self.patch({"business_name": ""})
        self.assertEqual(response.status_code, 400)
        self.assertIn("business_name", response.json()["errors"])

    def test_changing_payout_phone_needs_password(self):
        self.assertEqual(self.patch({"phone": "0755 111 222"}).status_code, 400)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.phone, "255712345678")
        response = self.patch({"phone": "0755 111 222", "password": "test-pass-123"})
        self.assertEqual(response.status_code, 200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.phone, "255755111222")

    def test_same_phone_needs_no_password(self):
        self.assertEqual(self.patch({"phone": "0712345678", "business_name": "Duka"}).status_code, 200)

    def test_logo_upload_is_shrunk_and_can_be_removed(self):
        response = self.patch({"logo": png()}, fmt="multipart")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["logo_url"].endswith(".webp"))
        self.owner.refresh_from_db()
        with Image.open(self.owner.logo) as image:
            self.assertLessEqual(max(image.size), 256)
        response = self.patch({"remove_logo": "true"}, fmt="multipart")
        self.assertIsNone(response.json()["logo_url"])

    def test_non_image_logo_is_rejected(self):
        bad = SimpleUploadedFile("logo.png", b"not an image", content_type="image/png")
        self.assertEqual(self.patch({"logo": bad}, fmt="multipart").status_code, 400)
