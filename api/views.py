"""
API ya app ya simu (Flutter) kwa wamiliki wa WiFi: /api/v1/.

Inatumia models, fomu na mantiki zile zile za dashboard, kwa hiyo sheria ni moja:
kinachoruhusiwa kwenye dashboard ndicho kinachoruhusiwa kwenye app.
Kuingia ni kwa token ("Authorization: Token <token>").
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Min, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime
from django.utils.text import slugify
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from billing import subscriptions, wallet
from billing.models import Payment, Voucher
from billing.phone import normalize_tz_phone
from core import config
from core.models import Owner, Package, RouterCommand, generate_provision_token
from dashboard.forms import DURATION_UNITS, LoginForm, PackageForm, RouterForm, VoucherBatchForm, WithdrawForm
from dashboard.stats import local_day_start, sales_summary
from dashboard.views import STARTER_PACKAGES, guide_pdf_url, owner_payments, subscription_status
from dashboard.voucher_pdf import render as voucher_pdf_render
from radius import routeros
from ui import ratelimit
from ui.charts import daily_totals

from . import push
from .auth import token_expired
from .models import AppAnnouncement, Device
from .release import latest_release, refresh_release

# Namba moja: majaribio 5 kwa dakika 15. IP moja: 30 kwa dakika 15 (sawa na dashboard).
LOGIN_LIMITS = ((5, timedelta(minutes=15)), (30, timedelta(minutes=15)))


def _when(value):
    return timezone.localtime(value).isoformat() if value else None


def _form_errors(form):
    """{"field": "ujumbe"}: kosa la kwanza la kila sehemu, tayari kwa lugha ya mmiliki."""
    errors = {name: str(errs[0]) for name, errs in form.errors.items() if name != "__all__"}
    if form.non_field_errors():
        errors["detail"] = str(form.non_field_errors()[0])
    return Response({"errors": errors}, status=status.HTTP_400_BAD_REQUEST)


class IsActiveOwner(BasePermission):
    message = "Akaunti hii si ya mmiliki wa WiFi, au imesimamishwa."

    def has_permission(self, request, view):
        owner = getattr(request.user, "owner", None) if request.user else None
        return owner is not None and owner.is_active


class OwnerView(APIView):
    """Msingi wa kila ombi la mmiliki: request.owner, na majibu kwa lugha yake."""

    permission_classes = [IsActiveOwner]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        request.owner = request.user.owner
        translation.activate(request.owner.language or settings.LANGUAGE_CODE)


# --- Kuingia na kutoka ----------------------------------------------------------------

def _login_keys(request, raw_phone):
    try:
        phone = normalize_tz_phone(raw_phone)
    except ValidationError:
        phone = (raw_phone or "").strip().lower()[:60] or "?"
    (phone_limit, phone_window), (ip_limit, ip_window) = LOGIN_LIMITS
    return [
        (f"login:phone:{phone}", phone_limit, phone_window),
        (f"login:ip:{ratelimit.client_ip(request)}", ip_limit, ip_window),
    ]


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        data = {"phone": str(request.data.get("phone", "")), "password": str(request.data.get("password", ""))}
        keys = _login_keys(request, data["phone"])
        if any(ratelimit.is_blocked(key, limit) for key, limit, _window in keys):
            wait = max(ratelimit.minutes_left(key) for key, _limit, _window in keys)
            return Response(
                {"errors": {"detail": _("Umejaribu mara nyingi. Subiri dakika %(n)s, kisha ujaribu tena.") % {"n": wait}}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        form = LoginForm(request._request, data)
        if not form.is_valid():
            for key, _limit, window in keys:
                ratelimit.hit(key, window)
            return _form_errors(form)
        ratelimit.clear(keys[0][0])
        owner = Owner.objects.filter(user=form.user).first()
        if owner is None:
            return Response({"errors": {"detail": _("App hii ni ya wamiliki wa WiFi. Super Admin atumie website.")}},
                            status=status.HTTP_403_FORBIDDEN)
        if not owner.is_active:
            return Response({"errors": {"detail": _("Akaunti yako imesimamishwa. Wasiliana nasi.")}},
                            status=status.HTTP_403_FORBIDDEN)
        token, _created = Token.objects.get_or_create(user=form.user)
        if token_expired(token):
            token.delete()
            token = Token.objects.create(user=form.user)
        translation.activate(owner.language or settings.LANGUAGE_CODE)
        return Response({"token": token.key, "owner": _owner_data(request, owner)})


class LogoutView(OwnerView):
    def post(self, request):
        device = str(request.data.get("device", ""))
        if device:
            Device.objects.filter(owner=request.user.owner, token=device).delete()
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeviceView(OwnerView):
    """Simu inajisajili kupokea arifa (POST) au inajiondoa (DELETE)."""

    def post(self, request):
        token = str(request.data.get("token", "")).strip()
        if not token or len(token) > 255:
            return Response({"errors": {"token": _("Token si sahihi.")}}, status=status.HTTP_400_BAD_REQUEST)
        owner = request.user.owner
        Device.objects.update_or_create(token=token, defaults={"owner": owner})
        # Simu za zamani zaidi ya kikomo zinaondolewa.
        stale = owner.devices.values_list("pk", flat=True)[push.MAX_DEVICES:]
        Device.objects.filter(pk__in=list(stale)).delete()
        return Response({"push_enabled": push.enabled()}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        token = str(request.data.get("token", "")).strip()
        Device.objects.filter(owner=request.user.owner, token=token).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Akaunti ya mmiliki -----------------------------------------------------------------

def _owner_data(request, owner):
    cfg = config.current()
    sub = subscription_status(owner)
    return {
        "business_name": owner.business_name,
        "phone": owner.phone,
        "language": owner.language,
        "logo_url": request.build_absolute_uri(owner.logo.url) if owner.logo else None,
        "subscription": {"state": sub["state"], "ends_at": _when(sub["ends"]), "days_left": sub["days_left"],
                         "monthly_fee": cfg.monthly_fee},
        "announcement": cfg.announcement,
        "announcement_style": cfg.announcement_style,
        "whatsapp_number": cfg.whatsapp_number,
        "guide_pdf_url": request.build_absolute_uri(guide_pdf_url()),
    }


class MeView(OwnerView):
    def get(self, request):
        subscriptions.ensure_active(request.owner)
        request.owner.refresh_from_db()
        return Response(_owner_data(request, request.owner))


def _sale_data(payment):
    return {
        "id": str(payment.pk),
        "package": payment.package.name,
        "router": payment.router.name,
        "amount": payment.amount,
        "phone": payment.phone,
        "paid_at": _when(payment.paid_at),
    }


class OverviewView(OwnerView):
    def get(self, request):
        owner = request.owner
        payments = owner_payments(owner)
        paid = payments.filter(status=Payment.Status.PAID)
        routers = list(owner.routers.all())
        online = [r for r in routers if r.is_online]
        has_packages = owner.packages.exists()
        has_sales = paid.exists()
        done = [bool(routers), bool(online), has_packages, has_sales]
        return Response({
            "balance": wallet.balance(owner),
            "summary": sales_summary(payments),
            "week": [{"date": day.isoformat(), "amount": total} for day, total in daily_totals(paid, "paid_at", "amount", days=7)],
            "routers_total": len(routers),
            "routers_online": len(online),
            "clients_online": sum(r.active_clients for r in online),
            "recent_sales": [_sale_data(p) for p in paid.select_related("package", "router").order_by("-paid_at")[:6]],
            "setup_steps_done": sum(done),
            "next_setup_step": done.index(False) + 1 if not all(done) else 0,
        })


class SalesView(OwnerView):
    def get(self, request):
        paid = owner_payments(request.owner).filter(status=Payment.Status.PAID)
        page = Paginator(paid.select_related("package", "router").order_by("-paid_at"), 30).get_page(request.query_params.get("page"))
        return Response({
            "results": [_sale_data(p) for p in page.object_list],
            "page": page.number,
            "pages": page.paginator.num_pages,
            "summary": sales_summary(owner_payments(request.owner)),
        })


# --- Routers ------------------------------------------------------------------------------

def _router_data(request, router, today_amount=0, detail=False):
    data = {
        "id": router.pk,
        "name": router.name,
        "location": router.location,
        "wifi_name": router.wifi_name,
        "is_online": router.is_online,
        "last_seen_at": _when(router.last_seen_at),
        "clients_online": router.active_clients if router.is_online else 0,
        "today_amount": today_amount,
        "routeros_version": router.routeros_version,
        "routeros_too_old": routeros.version_supported(router.routeros_version) is False,
    }
    if detail:
        data["setup_command"] = routeros.provision_command(router) if router.nas_identifier else ""
        data["portal_url"] = request.build_absolute_uri(reverse("portal:home", args=[router.slug]))
    return data


def _today_by_router(owner):
    paid = owner_payments(owner).filter(status=Payment.Status.PAID, paid_at__gte=local_day_start())
    return dict(paid.values_list("router").annotate(total=Sum("amount")))


class RoutersView(OwnerView):
    def get(self, request):
        today = _today_by_router(request.owner)
        return Response({"results": [_router_data(request, r, today.get(r.pk, 0)) for r in request.owner.routers.order_by("name")]})

    def post(self, request):
        form = RouterForm(request.data)
        if not form.is_valid():
            return _form_errors(form)
        router = form.save(commit=False)
        router.owner = request.owner
        router.save()
        router.nas_identifier = f"jl-{router.slug}"[:64]
        router.save(update_fields=["nas_identifier"])
        return Response(_router_data(request, router, detail=True), status=status.HTTP_201_CREATED)


class RouterDetailView(OwnerView):
    def get(self, request, pk):
        router = get_object_or_404(request.owner.routers, pk=pk)
        return Response(_router_data(request, router, _today_by_router(request.owner).get(router.pk, 0), detail=True))


class RouterActionView(OwnerView):
    """reboot · reapply · rotate (siri mpya ya mstari wa usanidi)."""

    def post(self, request, pk):
        router = get_object_or_404(request.owner.routers, pk=pk)
        action = request.data.get("action")
        if action == "rotate":
            router.provision_token = generate_provision_token()
            router.save(update_fields=["provision_token"])
        elif action in ("reboot", "reapply"):
            kind = RouterCommand.Action.REBOOT if action == "reboot" else RouterCommand.Action.REAPPLY_SETUP
            RouterCommand.objects.create(router=router, action=kind)
        else:
            return Response({"errors": {"action": _("Agizo halijulikani.")}}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_router_data(request, router, detail=True))


# --- Vifurushi ----------------------------------------------------------------------------

def _package_data(package):
    return {
        "id": package.pk,
        "name": package.name,
        "price": package.price,
        "duration_minutes": package.duration_minutes,
        "duration_label": package.duration_label,
        "rate_limit": package.rate_limit,
        "shared_users": package.shared_users,
        "is_active": package.is_active,
        "sold_30_days": getattr(package, "sold", None),
    }


def _package_form_data(data, package=None):
    """App inatuma duration_minutes; fomu ya dashboard inataka muda na kipimo."""
    merged = {}
    if package is not None:
        merged.update(name=package.name, price=package.price, rate_limit=package.rate_limit,
                      shared_users=package.shared_users, is_active=package.is_active,
                      duration_minutes=package.duration_minutes)
    merged.update({k: v for k, v in data.items()})
    try:
        minutes = int(merged.pop("duration_minutes", 0) or 0)
    except (TypeError, ValueError):
        minutes = 0
    # Kipimo kikubwa kinachogawanya muda bila baki (mfano 43200 → mwezi 1).
    for unit, _label in reversed(DURATION_UNITS):
        if minutes and minutes % unit == 0:
            merged.setdefault("duration_value", minutes // unit)
            merged.setdefault("duration_unit", unit)
            break
    else:
        merged.setdefault("duration_value", minutes)
        merged.setdefault("duration_unit", 1)
    if merged.get("is_active") in (False, "false", "False", 0, "0"):
        merged.pop("is_active")
    merged.setdefault("rate_limit", "")
    merged.setdefault("shared_users", 1)
    return merged


class PackagesView(OwnerView):
    def get(self, request):
        since = timezone.now() - timedelta(days=30)
        items = request.owner.packages.annotate(
            sold=Count("payments", filter=Q(payments__status=Payment.Status.PAID, payments__paid_at__gte=since)),
        )
        return Response({"results": [_package_data(p) for p in items]})

    def post(self, request):
        owner = request.owner
        if request.data.get("starter"):
            if not owner.packages.exists():
                Package.objects.bulk_create(
                    Package(owner=owner, name=str(name), price=price, duration_minutes=minutes, sort_order=i)
                    for i, (name, price, minutes) in enumerate(STARTER_PACKAGES)
                )
            return Response({"results": [_package_data(p) for p in owner.packages.all()]}, status=status.HTTP_201_CREATED)
        form = PackageForm(_package_form_data(request.data))
        if not form.is_valid():
            return _form_errors(form)
        package = form.save(commit=False)
        package.owner = owner
        package.sort_order = owner.packages.count()
        package.save()
        return Response(_package_data(package), status=status.HTTP_201_CREATED)


class PackageDetailView(OwnerView):
    def patch(self, request, pk):
        package = get_object_or_404(request.owner.packages, pk=pk)
        form = PackageForm(_package_form_data(request.data, package), instance=package)
        if not form.is_valid():
            return _form_errors(form)
        return Response(_package_data(form.save()))


# --- Vocha ----------------------------------------------------------------------------------

class VouchersView(OwnerView):
    def get(self, request):
        batches = (
            Voucher.objects.filter(router__owner=request.owner, payment__isnull=True)
            .exclude(batch="")
            .values("batch", "package__name", "router__name")
            .annotate(count=Count("pk"), used=Count("pk", filter=Q(activated_at__isnull=False)), created_at=Min("created_at"))
            .order_by("-created_at")[:20]
        )
        return Response({"results": [
            {"batch": b["batch"], "package": b["package__name"], "router": b["router__name"], "count": b["count"],
             "used": b["used"], "created_at": _when(b["created_at"]),
             "pdf_url": request.build_absolute_uri(reverse("api:voucher_pdf", args=[b["batch"]]))}
            for b in batches
        ]})

    def post(self, request):
        owner = request.owner
        form = VoucherBatchForm(owner, request.data)
        if not form.is_valid():
            return _form_errors(form)
        if not subscriptions.ensure_active(owner):
            return Response({"errors": {"detail": _("Usajili wako umeisha. Lipia ada ya mwezi ili kutengeneza vocha mpya.")}},
                            status=status.HTTP_402_PAYMENT_REQUIRED)
        batch = secrets.token_hex(6)
        with transaction.atomic():
            Voucher.objects.bulk_create(
                Voucher(router=form.cleaned_data["router"], package=form.cleaned_data["package"], batch=batch)
                for _i in range(form.cleaned_data["count"])
            )
        codes = list(Voucher.objects.filter(router__owner=owner, batch=batch).values_list("code", flat=True))
        return Response({
            "batch": batch, "codes": codes, "package": form.cleaned_data["package"].name,
            "router": form.cleaned_data["router"].name,
            "pdf_url": request.build_absolute_uri(reverse("api:voucher_pdf", args=[batch])),
        }, status=status.HTTP_201_CREATED)


class VoucherPdfView(OwnerView):
    def get(self, request, batch):
        owner = request.owner
        items = list(Voucher.objects.filter(router__owner=owner, batch=batch).select_related("package", "router"))
        if not items:
            return Response(status=status.HTTP_404_NOT_FOUND)
        pdf = voucher_pdf_render(owner, items, settings.JAMIILITE_VOUCHER_SITE)
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="vocha-{slugify(owner.business_name) or "jamiilite"}-{batch}.pdf"'
        return response


# --- Salio na kutoa pesa -----------------------------------------------------------------

class WalletView(OwnerView):
    def get(self, request):
        owner = request.owner
        return Response({
            "balance": wallet.balance(owner),
            "min_withdrawal": config.current().min_withdrawal,
            "ledger": [
                {"kind": e.kind, "kind_label": e.get_kind_display(), "amount": e.amount,
                 "description": e.description, "created_at": _when(e.created_at)}
                for e in owner.ledger.all()[:30]
            ],
            "withdrawals": [
                {"id": str(w.pk), "amount": w.amount, "phone": w.phone, "status": w.status,
                 "status_label": w.get_status_display(), "created_at": _when(w.created_at)}
                for w in owner.withdrawals.all()[:10]
            ],
        })


class WithdrawView(OwnerView):
    """Kutoa pesa kunahitaji password tena: token peke yake (simu iliyoibiwa) haitoshi."""

    def post(self, request):
        owner = request.owner
        key = f"api-withdraw-pw:{request.user.pk}"
        if ratelimit.is_blocked(key, 5):
            return Response(
                {"errors": {"detail": _("Umejaribu mara nyingi. Subiri dakika %(n)s, kisha ujaribu tena.") % {"n": ratelimit.minutes_left(key)}}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if not request.user.check_password(str(request.data.get("password", ""))):
            ratelimit.hit(key, timedelta(minutes=15))
            return Response({"errors": {"password": _("Password si sahihi.")}}, status=status.HTTP_400_BAD_REQUEST)
        ratelimit.clear(key)
        form = WithdrawForm(request.data)
        if not form.is_valid():
            return _form_errors(form)
        try:
            withdrawal = wallet.request_withdrawal(owner, form.cleaned_data["amount"], form.cleaned_data["phone"])
        except ValidationError as exc:
            return Response({"errors": {"amount": exc.messages[0]}}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": str(withdrawal.pk), "amount": withdrawal.amount, "status": withdrawal.status,
                         "balance": wallet.balance(owner)}, status=status.HTTP_201_CREATED)


# --- Toleo la app ---------------------------------------------------------------------------

class AppVersionView(APIView):
    """Bila kuingia: app inauliza kama kuna toleo jipya la kupakua."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        release = latest_release()
        apk_url = release.get("apk_url", "")
        if apk_url.startswith("/"):
            apk_url = request.build_absolute_uri(apk_url)
        return Response({
            "latest_version": release.get("version", ""),
            "latest_build": release.get("build", 0),
            "min_version": release.get("min_version", ""),
            "apk_url": apk_url,
            "size_bytes": release.get("size_bytes", 0),
            "download_page": request.build_absolute_uri(reverse("pages:app")),
        })


class AppAnnounceView(APIView):
    """
    Codemagic inaita hii baada ya kupakia APK: toleo jipya linatangazwa kwa arifa kwa simu zote.

    Haihitaji siri: inasoma `app/latest.json` yenyewe (si data ya mwombaji), kila build inatangazwa
    mara moja tu, na toleo la zamani kuliko saa 24 halitangazwi.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        key = f"app-announce:{ratelimit.client_ip(request)}"
        if ratelimit.is_blocked(key, limit=10):
            return Response({"announced": False, "reason": "rate_limited"}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        ratelimit.hit(key, timedelta(hours=1))
        release = refresh_release()
        version, build = release.get("version", ""), release.get("build", 0)
        if not version or build <= 0:
            return Response({"announced": False, "reason": "no_release"})
        released = parse_datetime(release.get("released_at") or "")
        if released is None or timezone.now() - released > timedelta(hours=24):
            return Response({"announced": False, "reason": "too_old", "version": version})
        announcement, created = AppAnnouncement.objects.get_or_create(build=build, defaults={"version": version})
        if not created:
            return Response({"announced": False, "reason": "already", "version": version})
        announcement.devices = push.app_update(version)
        announcement.save(update_fields=["devices"])
        return Response({"announced": True, "version": version, "devices": announcement.devices})
