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
    }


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
