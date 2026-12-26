"""Toleo la app ya Android linalopakuliwa kutoka website.

Codemagic ikimaliza kujenga, inapakia APK na `app/latest.json` kwenye Supabase Storage.
Hapa tunasoma faili hilo (na kulihifadhi kwenye cache kwa muda mfupi) ili app na ukurasa
wa `/app/` zijue toleo jipya bila kubadilisha chochote kwenye Render.
Env `JAMIILITE_APP_VERSION` ikiwekwa, inashinda (kwa dharura au majaribio).
"""

import json
import logging

from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import default_storage

log = logging.getLogger(__name__)

MANIFEST_PATH = "app/latest.json"
CACHE_KEY = "app-release:v1"
CACHE_SECONDS = 300
NOTE_LANGUAGES = ("en", "sw")
MAX_NOTES = 6
MAX_NOTE_LENGTH = 140


def _notes(raw):
    """Nini kipya, kwa kila lugha: {"en": [...], "sw": [...]}; mistari michache na mifupi tu."""
    if not isinstance(raw, dict):
        return {}
    notes = {}
    for lang in NOTE_LANGUAGES:
        items = raw.get(lang)
        if isinstance(items, list):
            clean = [str(i).strip()[:MAX_NOTE_LENGTH] for i in items if str(i).strip()]
            if clean:
                notes[lang] = clean[:MAX_NOTES]
    return notes


def release_notes(release, lang):
    """Maelezo ya toleo kwa lugha ya mmiliki (Kiingereza ikikosekana, kisha Kiswahili)."""
    notes = release.get("notes") or {}
    return notes.get(lang) or notes.get("en") or notes.get("sw") or []


def _from_storage():
    try:
        with default_storage.open(MANIFEST_PATH) as handle:
            data = json.loads(handle.read().decode("utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:  # Storage ikikosekana, app iendelee bila taarifa ya toleo
        log.warning("Imeshindwa kusoma %s", MANIFEST_PATH, exc_info=True)
        return {}
    apk_path = str(data.get("apk_path") or "")
    return {
        "version": str(data.get("version") or ""),
        "build": int(data.get("build") or 0),
        "min_version": str(data.get("min_version") or ""),
        "apk_url": default_storage.url(apk_path) if apk_path else "",
        "size_bytes": int(data.get("size_bytes") or 0),
        "released_at": str(data.get("released_at") or ""),
        "notes": _notes(data.get("notes")),
        "apks": _apks(data.get("apks")),
    }


ABIS = ("arm64-v8a", "armeabi-v7a")


def _apks(raw):
    """APK ndogo kwa kila aina ya simu (ABI), kwa sasisho ndani ya app: {"arm64-v8a": {"url", "size_bytes"}}."""
    if not isinstance(raw, dict):
        return {}
    apks = {}
    for abi in ABIS:
        item = raw.get(abi)
        if isinstance(item, dict) and item.get("path"):
            apks[abi] = {"url": default_storage.url(str(item["path"])), "size_bytes": int(item.get("size_bytes") or 0)}
    return apks


def latest_release():
    """Taarifa za toleo jipya: version, build, min_version, apk_url, size_bytes, released_at."""
    if settings.JAMIILITE_APP_VERSION:
        return {
            "version": settings.JAMIILITE_APP_VERSION,
            "build": 0,
            "min_version": settings.JAMIILITE_APP_MIN_VERSION,
            "apk_url": settings.JAMIILITE_APP_APK_URL,
            "size_bytes": 0,
            "released_at": "",
            "notes": {},
            "apks": {},
        }
    release = cache.get(CACHE_KEY)
    if release is None:
        release = _from_storage()
        cache.set(CACHE_KEY, release, CACHE_SECONDS)
    return release


def refresh_release():
    """Soma latest.json upya (si kutoka cache) na usasishe cache. Kwa tangazo la toleo jipya."""
    if settings.JAMIILITE_APP_VERSION:
        return latest_release()
    release = _from_storage()
    cache.set(CACHE_KEY, release, CACHE_SECONDS)
    return release
