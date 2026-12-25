"""
Kuzuia majaribio mengi: kubahatisha password, au kubonyeza "Lipa" mara nyingi
na kumtumia mtu maombi ya malipo yasiyoisha.

Hesabu zinakaa kwenye database ili gunicorn workers wote waone hesabu moja.
"""

import ipaddress
import random
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import RateLimit

PRUNE_CHANCE = 0.01


# Anwani za Cloudflare (https://www.cloudflare.com/ips/). Ombi linalofika kutoka hapa limepita
# Cloudflare, na Cloudflare inaandika IP halisi ya mteja kwenye CF-Connecting-IP.
CLOUDFLARE_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
    "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
    "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32",
    "2a06:98c0::/29", "2c0f:f248::/32",
))


def is_cloudflare(ip):
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in net for net in CLOUDFLARE_NETWORKS)


def client_ip(request):
    """
    IP ya mtumiaji. Nyuma ya proxy (Render), anwani ya kweli ni ile ambayo proxy
    yetu iliiona: ya mwisho kwenye X-Forwarded-For. Za mwanzo mtu anaweza kuziandika mwenyewe.

    Domain iko nyuma ya Cloudflare: anwani hiyo ikiwa ya Cloudflare, IP ya mteja ni
    CF-Connecting-IP. Ombi la moja kwa moja (onrender.com) haliwezi kuighushi, kwa sababu
    anwani ambayo Render iliiona si ya Cloudflare.
    """
    hops = settings.JAMIILITE_PROXY_HOPS
    forwarded = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
    if hops and len(forwarded) >= hops:
        seen = forwarded[-hops][:45]
    else:
        seen = request.META.get("REMOTE_ADDR", "")[:45]
    if settings.JAMIILITE_TRUST_CLOUDFLARE and is_cloudflare(seen):
        real = request.META.get("HTTP_CF_CONNECTING_IP", "").strip()
        try:
            return str(ipaddress.ip_address(real))[:45]
        except ValueError:
            pass
    return seen


def is_blocked(key, limit, now=None):
    now = now or timezone.now()
    return RateLimit.objects.filter(key=key, reset_at__gt=now, count__gte=limit).exists()


def hit(key, window, now=None):
    """Ongeza jaribio moja kwenye `key`, ndani ya kipindi `window` (timedelta). Inarudisha hesabu."""
    now = now or timezone.now()
    for _attempt in range(2):
        try:
            with transaction.atomic():
                row, _created = RateLimit.objects.select_for_update().get_or_create(
                    key=key, defaults={"count": 0, "reset_at": now + window}
                )
                if row.reset_at <= now:
                    row.count, row.reset_at = 0, now + window
                row.count += 1
                row.save(update_fields=["count", "reset_at"])
            break
        except IntegrityError:
            # Ombi lingine limeunda safu hiyo hiyo sasa hivi; jaribu tena, sasa ipo.
            continue
    if random.random() < PRUNE_CHANCE:
        RateLimit.objects.filter(reset_at__lt=now - timedelta(days=1)).delete()
    return row.count


def clear(key):
    RateLimit.objects.filter(key=key).delete()


def minutes_left(key, now=None):
    now = now or timezone.now()
    reset_at = RateLimit.objects.filter(key=key).values_list("reset_at", flat=True).first()
    if not reset_at:
        return 0
    return max(1, -(-int((reset_at - now).total_seconds()) // 60))


def protect_login(view, limit=20, window=timedelta(minutes=15)):
    """Kwa ukurasa wa kuingia wa Django admin: majaribio yaliyoshindwa yanahesabiwa kwa IP."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != "POST":
            return view(request, *args, **kwargs)
        key = f"admin:ip:{client_ip(request)}"
        if is_blocked(key, limit):
            message = _("Umejaribu mara nyingi. Subiri dakika %(n)s, kisha ujaribu tena.") % {"n": minutes_left(key)}
            return HttpResponse(message, status=429, content_type="text/plain; charset=utf-8")
        response = view(request, *args, **kwargs)
        if response.status_code != 302:  # Imeshindwa: fomu imerudishwa na kosa.
            hit(key, window)
        return response

    return wrapper
