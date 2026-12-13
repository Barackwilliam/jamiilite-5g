"""
Arifa (push) kwenda simu za wamiliki kupitia Firebase Cloud Messaging (HTTP v1).

Inawaka tu kama `FIREBASE_SERVICE_ACCOUNT` (JSON ya service account) ipo. Kutuma
kunafanyika baada ya transaction kukamilika na kwenye thread, ili malipo ya mteja
yasisubiri Google. Kosa lolote la arifa haliwezi kuvunja malipo.
"""
import json
import logging
import threading
from functools import lru_cache

from django.conf import settings
from django.db import transaction
from django.utils import translation
from django.utils.translation import gettext as _

log = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
CHANNEL = "jamiilite_events"
MAX_DEVICES = 10


def enabled():
    return bool(settings.FIREBASE_SERVICE_ACCOUNT)


@lru_cache(maxsize=1)
def _credentials():
    from google.oauth2 import service_account

    info = json.loads(settings.FIREBASE_SERVICE_ACCOUNT)
    creds = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
    return creds, info["project_id"]


_lock = threading.Lock()


def _access_token():
    import urllib3
    from google.auth.transport.urllib3 import Request

    creds, project_id = _credentials()
    with _lock:
        if not creds.valid:
            creds.refresh(Request(urllib3.PoolManager()))
        return creds.token, project_id


def _deliver(tokens, title, body, data):
    """Tuma kwa kila token; token zilizokufa zinafutwa. Inarudisha idadi zilizofika."""
    import urllib3

    from .models import Device

    access, project_id = _access_token()
    http = urllib3.PoolManager()
    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    sent, dead = 0, []
    for token in tokens:
        message = {
            "message": {
                "token": token,
                "notification": {"title": title, "body": body},
                "data": {k: str(v) for k, v in data.items()},
                "android": {
                    "priority": "high",
                    "notification": {"channel_id": CHANNEL, "sound": "default", "icon": "ic_notification", "color": "#F5B301"},
                },
            }
        }
        resp = http.request(
            "POST", url, body=json.dumps(message).encode(), timeout=10,
            headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json"},
        )
        if resp.status == 200:
            sent += 1
        elif resp.status in (400, 404) and (b"UNREGISTERED" in resp.data or b"registration token" in resp.data):
            dead.append(token)
        else:
            log.warning("FCM %s: %s", resp.status, resp.data[:300])
    if dead:
        Device.objects.filter(token__in=dead).delete()
    return sent


def _run(tokens, title, body, data):
    try:
        _deliver(tokens, title, body, data)
    except Exception:  # arifa isivunje kitu chochote
        log.exception("Arifa ya FCM imeshindwa")


def notify(owner, title, body, **data):
    """Panga arifa kwa simu zote za mmiliki, baada ya transaction kukamilika."""
    if not enabled():
        return
    tokens = list(owner.devices.values_list("token", flat=True)[:MAX_DEVICES])
    if not tokens:
        return

    def start():
        threading.Thread(target=_run, args=(tokens, title, body, data), daemon=True).start()

    transaction.on_commit(start)


def _in_owner_language(owner, fn):
    with translation.override(owner.language or settings.LANGUAGE_CODE):
        return fn()


def sale(payment):
    owner = payment.router.owner
    title, body = _in_owner_language(owner, lambda: (
        _("Mauzo mapya: Tsh %(amount)s") % {"amount": payment.amount_display},
        f"{payment.package.name} · {payment.router.name}",
    ))
    notify(owner, title, body, kind="sale", id=payment.pk)


def withdrawal(withdrawal):
    owner = withdrawal.owner
    amount = f"{withdrawal.amount:,}"
    phone = "0" + withdrawal.phone[3:] if withdrawal.phone.startswith("255") else withdrawal.phone
    if withdrawal.status == withdrawal.Status.PAID:
        title, body = _in_owner_language(owner, lambda: (
            _("Pesa imetumwa"),
            _("Tsh %(amount)s imetumwa kwenda %(phone)s.") % {"amount": amount, "phone": phone},
        ))
    else:
        title, body = _in_owner_language(owner, lambda: (
            _("Ombi la kutoa pesa limekataliwa"),
            _("Tsh %(amount)s imerudishwa kwenye salio lako.") % {"amount": amount},
        ))
    notify(owner, title, body, kind="withdrawal", id=withdrawal.pk)


def app_update(version, release=None):
    """Toleo jipya la app: arifa kwa simu zote, kila mmiliki kwa lugha yake. Inarudisha idadi ya simu.

    Maandishi yanavutia (kichwa cha "imefika", na kipya kikubwa zaidi kutoka `notes` za toleo).
    """
    from .models import Device
    from .release import release_notes

    if not enabled():
        return 0
    groups = {}
    for token, lang in Device.objects.values_list("token", "owner__language"):
        groups.setdefault(lang or settings.LANGUAGE_CODE, []).append(token)
    for lang, tokens in groups.items():
        with translation.override(lang):
            title = "🚀 " + _("JamiiLite 5G %(version)s imefika!") % {"version": version}
            notes = release_notes(release or {}, lang)
            body = (notes[0] + " · " + _("Gusa kusasisha sasa.")) if notes else _("Maboresho mapya yanakusubiri. Gusa kusasisha sasa.")
        threading.Thread(target=_run, args=(tokens, title, body, {"kind": "update", "version": version}), daemon=True).start()
    return sum(len(t) for t in groups.values())
