from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from api import push, views
from api.models import AppAnnouncement, Device
from core.tests.factories import make_owner

from .test_api import ApiTestCase


def release(build=8, hours_ago=1, version="1.2.0"):
    return {"version": version, "build": build, "min_version": "", "apk_url": "", "size_bytes": 1,
            "notes": {"en": ["Your logo on the payment page"], "sw": ["Logo yako kwenye ukurasa wa kulipia"]},
            "released_at": (timezone.now() - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")}


@override_settings(FIREBASE_SERVICE_ACCOUNT='{"project_id": "demo"}')
class AnnounceTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner.language = "en"
        self.owner.save()
        Device.objects.create(owner=self.owner, token="fcm-en")
        sw = make_owner(username="255799999999")
        sw.language = "sw"
        sw.save()
        Device.objects.create(owner=sw, token="fcm-sw")
        patcher = mock.patch.object(push, "_run")
        self.run = patcher.start()
        self.addCleanup(patcher.stop)

    def announce(self, rel):
        with mock.patch.object(views, "refresh_release", return_value=rel):
            return self.client.post(self.url("app_announce")).json()

    def _join(self):
        for t in list(push.threading.enumerate()):
            if t.daemon and t is not push.threading.current_thread():
                t.join(timeout=1)

    def test_new_release_announced_once_in_each_language(self):
        data = self.announce(release())
        self._join()
        self.assertTrue(data["announced"])
        self.assertEqual(data["devices"], 2)
        titles = sorted(c.args[1] for c in self.run.call_args_list)
        self.assertIn("🚀 JamiiLite 5G 1.2.0 imefika!", titles)
        self.assertIn("🚀 JamiiLite 5G 1.2.0 is here!", titles)
        bodies = {c.args[1]: c.args[2] for c in self.run.call_args_list}
        self.assertEqual(bodies["🚀 JamiiLite 5G 1.2.0 is here!"], "Your logo on the payment page · Tap to update now.")
        self.assertEqual(bodies["🚀 JamiiLite 5G 1.2.0 imefika!"], "Logo yako kwenye ukurasa wa kulipia · Gusa kusasisha sasa.")
        self.assertEqual({c.args[3]["kind"] for c in self.run.call_args_list}, {"update"})

        again = self.announce(release())
        self.assertEqual(again["reason"], "already")
        self.assertEqual(AppAnnouncement.objects.count(), 1)

    def test_old_or_missing_release_not_announced(self):
        self.assertEqual(self.announce(release(hours_ago=30))["reason"], "too_old")
        self.assertEqual(self.announce({})["reason"], "no_release")
        self.assertFalse(AppAnnouncement.objects.exists())
        self.run.assert_not_called()

    def test_rate_limited(self):
        for _ in range(10):
            self.announce(release(hours_ago=30))
        with mock.patch.object(views, "refresh_release", return_value=release()):
            resp = self.client.post(self.url("app_announce"))
        self.assertEqual(resp.status_code, 429)
