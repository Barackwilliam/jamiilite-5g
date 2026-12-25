import math
import secrets
from urllib.parse import urlsplit
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.forms.utils import ErrorDict
from django.db import transaction
from django.db.models import Count, Min, Q, Sum
from django.db.models.functions import TruncDate
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods, require_POST

from billing import subscriptions, wallet
from billing.phone import normalize_tz_phone
from billing.models import Payment, SubscriptionCharge, SubscriptionPayment, Voucher
from core import config
from core.models import NetworkEvent, Owner, Package, RouterCommand, generate_provision_token
from radius import routeros
from ui import live as live_data
from ui import ratelimit
from ui.charts import bar_chart, daily_totals, day_abbr

from .accounts import create_owner_account
from .voucher_pdf import render as voucher_pdf_render
from .forms import (
    LoginForm,
    OwnerSettingsForm,
    PackageForm,
    SPEED_CHOICES,
    RouterForm,
    SignupForm,
    VoucherBatchForm,
    WifiNameForm,
    WithdrawForm,
)
from .stats import greeting, local_day_start, sales_summary, top_by, trend

NAV = [
    ("home", gettext_lazy("Muhtasari"), "home"),
    ("live", gettext_lazy("Live"), "pulse"),
    ("routers", gettext_lazy("Routers"), "router"),
    ("packages", gettext_lazy("Vifurushi"), "package"),
    ("vouchers", gettext_lazy("Vocha"), "ticket"),
    ("sales", gettext_lazy("Mauzo"), "chart"),
    ("wallet", gettext_lazy("Salio"), "wallet"),
    ("subscription", gettext_lazy("Usajili"), "calendar"),
    ("settings", gettext_lazy("Mipangilio"), "settings"),
]
# Kwenye simu, hizi zinakaa chini ya skrini kama app; nyingine ziko kwenye "Zaidi".
BOTTOM_NAV = {"home", "live", "vouchers", "wallet"}


# --- Kuingia na kujisajili ------------------------------------------------------

def _after_login_url(user, next_url, request):
    if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
        return next_url
    if user.is_superuser and not Owner.objects.filter(user=user).exists():
        return reverse("control:home")
    return reverse("dashboard:home")


def _supported(language):
    return language if language in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE


def _remember_language(response, language, request):
    """Cookie ya lugha, ili hata akitoka kurasa za kuingia zibaki kwa lugha yake."""
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME, language,
        max_age=settings.LANGUAGE_COOKIE_AGE, samesite="Lax", secure=request.is_secure(),
    )
    return response


@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect(_after_login_url(request.user, "", request))
    cfg = config.current()
    if not cfg.signups_open:
        return render(request, "dashboard/signup_closed.html", {"whatsapp": cfg.whatsapp_number})
    form = SignupForm(request.POST or None, initial={"language": translation.get_language()})
    if request.method == "POST":
        limit, window = SIGNUP_LIMIT
        key = f"signup:ip:{ratelimit.client_ip(request)}"
        if ratelimit.hit(key, window) > limit:
            _limit_error(form, _("Akaunti nyingi zimefunguliwa kutoka hapa. Subiri dakika %(n)s, kisha ujaribu tena.") % {"n": ratelimit.minutes_left(key)})
            return render(request, "dashboard/signup.html", {"form": form, "trial_days": cfg.trial_days}, status=429)
    if request.method == "POST" and form.is_valid():
        owner = create_owner_account(
            form.cleaned_data["business_name"], form.cleaned_data["phone"], form.cleaned_data["password1"],
            language=form.cleaned_data["language"] or _supported(translation.get_language()),
        )
        login(request, owner.user)
        translation.activate(owner.language)
        messages.success(
            request, _("Karibu %(name)s! Una siku %(days)s za majaribio bure.") % {"name": owner.business_name, "days": cfg.trial_days}
        )
        return _remember_language(redirect("dashboard:home"), owner.language, request)
    return render(request, "dashboard/signup.html", {"form": form, "trial_days": cfg.trial_days})


@require_http_methods(["GET", "POST"])
def login_view(request):
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if request.user.is_authenticated:
        return redirect(_after_login_url(request.user, next_url, request))
    form = LoginForm(request, request.POST or None)
    if request.method == "POST":
        keys = _login_limit_keys(request)
        if any(ratelimit.is_blocked(key, limit) for key, limit, _window in keys):
            wait = max(ratelimit.minutes_left(key) for key, _limit, _window in keys)
            _limit_error(form, _("Umejaribu mara nyingi. Subiri dakika %(n)s, kisha ujaribu tena.") % {"n": wait})
            return render(request, "dashboard/login.html", {"form": form, "next": next_url}, status=429)
    if request.method == "POST" and form.is_valid():
        ratelimit.clear(keys[0][0])
        login(request, form.user)
        response = redirect(_after_login_url(form.user, next_url, request))
        owner = Owner.objects.filter(user=form.user).first()
        return _remember_language(response, owner.language, request) if owner else response
    if request.method == "POST":
        for key, _limit, window in keys:
            ratelimit.hit(key, window)
    return render(request, "dashboard/login.html", {"form": form, "next": next_url})


def _limit_error(form, message):
    """Onyesha kosa la "subiri" bila kuendesha uhakiki wa fomu (wala kujaribu password)."""
    form._errors = ErrorDict()
    form.cleaned_data = {}
    form.add_error(None, message)


# Namba moja: majaribio 5 kwa dakika 15. IP moja (namba nyingi): 30 kwa dakika 15.
LOGIN_LIMITS = ((5, timedelta(minutes=15)), (30, timedelta(minutes=15)))
SIGNUP_LIMIT = (10, timedelta(hours=1))


def _login_limit_keys(request):
    try:
        phone = normalize_tz_phone(request.POST.get("phone", ""))
    except ValidationError:
        # Jina la Super Admin (si namba): kila jina na hesabu yake.
        phone = request.POST.get("phone", "").strip().lower()[:60] or "?"
    (phone_limit, phone_window), (ip_limit, ip_window) = LOGIN_LIMITS
    return [
        (f"login:phone:{phone}", phone_limit, phone_window),
        (f"login:ip:{ratelimit.client_ip(request)}", ip_limit, ip_window),
    ]


@require_POST
def logout_view(request):
    logout(request)
    return redirect("pages:home")


# --- Msaada wa kurasa za mmiliki ---------------------------------------------------

def owner_required(view):
    @login_required(login_url="dashboard:login")
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        # Middleware ya lugha imeshamleta mmiliki (user.owner), kwa hiyo hakuna swali jipya.
        owner = getattr(request.user, "owner", None)
        if owner is None:
            if request.user.is_superuser:
                return redirect("control:home")
            raise Http404
        if not owner.is_active:
            return render(request, "dashboard/suspended.html", {"owner": owner}, status=403)
        request.owner = owner
        return view(request, *args, **kwargs)

    return wrapper


def subscription_status(owner, now=None):
    now = now or timezone.now()
    ends = owner.subscription_ends_at
    if not owner.has_active_subscription(now):
        return {"state": "expired", "ends": ends, "days_left": 0}
    # Siku iliyoanza inahesabika: aliyejisajili leo anaona "siku 14", si 13.
    days_left = max(0, math.ceil((ends - now).total_seconds() / 86400))
    return {"state": "trial" if owner.is_in_trial(now) else "active", "ends": ends, "days_left": days_left}


def render_owner(request, template, context, active, title):
    owner = request.owner
    nav = [
        {"url": reverse(f"dashboard:{name}"), "label": label, "icon": icon, "active": name == active,
         "bottom": name in BOTTOM_NAV}
        for name, label, icon in NAV
    ]
    cfg = config.current()
    sub = subscription_status(owner)
    context.update(
        owner=owner,
        area="dashboard",
        nav=nav,
        page_title=title,
        home_url=reverse("dashboard:home"),
        who_name=owner.business_name,
        who_detail=owner.user.username,
        who_initial=owner.business_name[:1].upper(),
        sub=sub,
        sub_meter=_sub_meter(sub, cfg),
        monthly_fee=cfg.monthly_fee,
        announcement=cfg.announcement,
        announcement_style=cfg.announcement_style,
        guide_pdf_url=guide_pdf_url(),
    )
    return render(request, template, context)


def guide_pdf_url():
    """Mwongozo wa kuunganisha MikroTik (PDF) kwa lugha ya mmiliki; Kiingereza kwa lugha nyingine yoyote."""
    language = (get_language() or "en")[:2]
    return static(f"docs/mwongozo-jamiilite-{'sw' if language == 'sw' else 'en'}.pdf")


def _sub_meter(sub, cfg):
    """Asilimia ya muda uliobaki, kwa mstari mdogo kwenye sidebar."""
    if sub["state"] == "expired":
        return 0
    total = cfg.trial_days if sub["state"] == "trial" else 30
    return max(4, min(100, round(sub["days_left"] * 100 / max(total, 1))))


def _mini_bars(points):
    """Siku 7 kama vipau vidogo ndani ya kadi ya mapato ya leo."""
    peak = max((value for _, value in points), default=0) or 1
    last = len(points) - 1
    return [
        {"label": day_abbr(day), "value": value, "pct": max(4, round(value * 100 / peak)), "today": i == last}
        for i, (day, value) in enumerate(points)
    ]


def owner_payments(owner):
    return Payment.objects.filter(router__owner=owner)


def _today_by_router(owner):
    """{router_id: mauzo ya leo}"""
    paid = owner_payments(owner).filter(status=Payment.Status.PAID, paid_at__gte=local_day_start())
    return dict(paid.values_list("router").annotate(total=Sum("amount")))


# --- Muhtasari ---------------------------------------------------------------------

@owner_required
def home(request):
    owner = request.owner
    subscriptions.ensure_active(owner)
    owner.refresh_from_db()
    routers = list(owner.routers.all())
    payments = owner_payments(owner)
    paid = payments.filter(status=Payment.Status.PAID)
    summary = sales_summary(payments)
    today_by_router = _today_by_router(owner)
    for router in routers:
        router.today_amount = today_by_router.get(router.pk, 0)
    context = {
        "summary": summary,
        "greet": greeting(),
        "today_trend": trend(summary["today_amount"], summary["yesterday_so_far_amount"]),
        "week_trend": trend(summary["week_amount"], summary["prev_week_amount"]),
        "top_packages": top_by(payments, "package__name"),
        "top_routers": top_by(payments, "router__name") if len(routers) > 1 else [],
        "balance": wallet.balance(owner),
        "chart": bar_chart(daily_totals(paid, "paid_at", "amount", days=14)),
        "hero_week": _mini_bars(daily_totals(paid, "paid_at", "amount", days=7)),
        "routers": routers,
        "online_routers": sum(1 for r in routers if r.is_online),
        "online_clients": sum(r.active_clients for r in routers if r.is_online),
        "recent_sales": paid.select_related("package", "router").order_by("-paid_at")[:6],
        "has_packages": owner.packages.exists(),
        "has_sales": paid.exists(),
    }
    # Hatua inayofuata ya kuanza kuuza; mmiliki anaona moja tu kwa wakati mmoja.
    done = [bool(routers), context["online_routers"] > 0, context["has_packages"], context["has_sales"]]
    context["steps_done"] = sum(done)
    context["next_step"] = done.index(False) + 1 if not all(done) else 0
    first_online = next((r for r in routers if r.is_online), None)
    if first_online:
        context["try_portal_url"] = reverse("portal:home", args=[first_online.slug])
    return render_owner(request, "dashboard/home.html", context, "home", _("Muhtasari"))


# --- Ramani ya Live -------------------------------------------------------------------

@owner_required
def live(request):
    return render_owner(
        request, "dashboard/live.html",
        {"live_url": reverse("dashboard:live_data"), "start_demo": not request.owner.routers.exists()},
        "live", _("Mtandao live"),
    )


@owner_required
def live_feed(request):
    owner = request.owner
    return live_data.payload(
        request,
        routers=owner.routers.filter(is_active=True),
        events=NetworkEvent.objects.filter(router__owner=owner),
        payments=owner_payments(owner),
    )


# --- Routers -----------------------------------------------------------------------

@owner_required
@require_http_methods(["GET", "POST"])
def routers(request):
    owner = request.owner
    form = RouterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        router = form.save(commit=False)
        router.owner = owner
        router.save()
        router.nas_identifier = f"jl-{router.slug}"[:64]
        router.save(update_fields=["nas_identifier"])
        messages.success(request, _("%(name)s imeongezwa. Sasa iunganishe kwa mstari wa usanidi.") % {"name": router.name})
        return redirect("dashboard:router_detail", pk=router.pk)
    router_list = list(owner.routers.order_by("name"))
    today_by_router = _today_by_router(owner)
    for router in router_list:
        router.today_amount = today_by_router.get(router.pk, 0)
    online = [r for r in router_list if r.is_online]
    return render_owner(
        request, "dashboard/routers.html",
        {"routers": router_list, "form": form, "online_count": len(online),
         "clients_online": sum(r.active_clients for r in online),
         "today_total": sum(today_by_router.values())},
        "routers", _("Routers"),
    )


@owner_required
@require_http_methods(["GET", "POST"])
def router_detail(request, pk):
    router = get_object_or_404(request.owner.routers, pk=pk)
    wifi_form = WifiNameForm(instance=router)
    if request.method == "POST" and request.POST.get("action") == "wifi":
        before = router.wifi_name
        wifi_form = WifiNameForm(request.POST, instance=router)
        if wifi_form.is_valid():
            router = wifi_form.save()
            if router.wifi_name != before:
                RouterCommand.objects.create(router=router, action=RouterCommand.Action.REAPPLY_SETUP)
                messages.success(request, _("Jina la WiFi litabadilika kuwa “%(name)s” ndani ya dakika 1.") % {"name": router.wifi_name})
            return redirect("dashboard:router_detail", pk=router.pk)
    elif request.method == "POST" and request.POST.get("action") == "rotate":
        # Mstari wa usanidi ukivuja: siri mpya, na router ya zamani inaacha kupokea vocha mpaka ibandikwe tena.
        router.provision_token = generate_provision_token()
        router.save(update_fields=["provision_token"])
        messages.success(request, _("Siri mpya imewekwa. Mstari wa zamani haufanyi kazi tena: bandika huu mpya kwenye router."))
        return redirect("dashboard:router_detail", pk=router.pk)
    elif request.method == "POST":
        actions = {"reboot": RouterCommand.Action.REBOOT, "reapply": RouterCommand.Action.REAPPLY_SETUP}
        action = actions.get(request.POST.get("action"))
        if action:
            RouterCommand.objects.create(router=router, action=action)
            messages.success(request, _("Agizo limetumwa. Router italitekeleza ndani ya dakika 1 ikiwa online."))
        return redirect("dashboard:router_detail", pk=router.pk)
    return render_owner(
        request, "dashboard/router_detail.html",
        {
            "router": router,
            "today_amount": _today_by_router(request.owner).get(router.pk, 0),
            "setup_command": routeros.provision_command(router) if router.nas_identifier else "",
            "portal_url": request.build_absolute_uri(reverse("portal:home", args=[router.slug])),
            "commands": router.commands.order_by("-created_at")[:5],
            "wifi_form": wifi_form,
            "old_routeros": routeros.version_supported(router.routeros_version) is False,
            "min_routeros": "%d.%d" % routeros.MIN_ROUTEROS,
        },
        "routers", router.name,
    )


@owner_required
def router_status(request, pk):
    """Ukurasa wa kuunganisha unauliza hapa mpaka router ionekane kwa mara ya kwanza."""
    router = get_object_or_404(request.owner.routers, pk=pk)
    return JsonResponse({"seen": router.last_seen_at is not None, "online": router.is_online})


# --- Vifurushi ---------------------------------------------------------------------

# Vifurushi vya kuanzia: mmiliki mpya anaviweka kwa kubofya mara moja, kisha anabadilisha bei akitaka.
STARTER_PACKAGES = [
    (gettext_lazy("Saa 1"), 500, 60),
    (gettext_lazy("Siku 1"), 1_000, 24 * 60),
    (gettext_lazy("Wiki 1"), 5_000, 7 * 24 * 60),
    (gettext_lazy("Mwezi 1"), 20_000, 30 * 24 * 60),
]


@owner_required
@require_http_methods(["GET", "POST"])
def packages(request):
    owner = request.owner
    if request.method == "POST" and request.POST.get("action") == "starter":
        if not owner.packages.exists():
            Package.objects.bulk_create(
                Package(owner=owner, name=str(name), price=price, duration_minutes=minutes, sort_order=i)
                for i, (name, price, minutes) in enumerate(STARTER_PACKAGES)
            )
            messages.success(request, _("Vifurushi 4 vimewekwa. Gusa kifurushi chochote kubadilisha bei au kasi."))
        return redirect("dashboard:packages")
    form = PackageForm(request.POST or None, initial={"is_active": True, "shared_users": 1})
    if request.method == "POST" and form.is_valid():
        package = form.save(commit=False)
        package.owner = owner
        package.sort_order = owner.packages.count()
        package.save()
        messages.success(request, _("Kifurushi “%(name)s” kimeongezwa.") % {"name": package.name})
        return redirect("dashboard:packages")
    since = timezone.now() - timedelta(days=30)
    package_list = list(owner.packages.annotate(
        sold=Count("payments", filter=Q(payments__status=Payment.Status.PAID, payments__paid_at__gte=since)),
    ))
    speeds = dict(SPEED_CHOICES)
    for package in package_list:
        parts = []
        if package.name.strip().lower() != package.duration_label:
            parts.append(package.duration_label)
        if package.rate_limit:
            parts.append(str(speeds.get(package.rate_limit, package.rate_limit)))
        if package.shared_users > 1:
            parts.append(ngettext("simu %(n)s", "simu %(n)s", package.shared_users) % {"n": package.shared_users})
        package.meta = " · ".join(parts)
    return render_owner(
        request, "dashboard/packages.html",
        {"packages": package_list, "form": form}, "packages", _("Vifurushi"),
    )


@owner_required
@require_http_methods(["GET", "POST"])
def package_edit(request, pk):
    package = get_object_or_404(request.owner.packages, pk=pk)
    form = PackageForm(request.POST or None, instance=package)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Mabadiliko yamehifadhiwa. Yanaanza kufanya kazi papo hapo."))
        return redirect("dashboard:packages")
    return render_owner(
        request, "dashboard/package_edit.html", {"form": form, "package": package}, "packages", package.name,
    )


# --- Vocha za kuuza kwa mkono --------------------------------------------------------

@owner_required
@require_http_methods(["GET", "POST"])
def vouchers(request):
    owner = request.owner
    form = VoucherBatchForm(owner, request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not subscriptions.ensure_active(owner):
            messages.error(request, _("Usajili wako umeisha. Lipia ada ya mwezi ili kutengeneza vocha mpya."))
            return redirect("dashboard:subscription")
        batch = secrets.token_hex(6)
        with transaction.atomic():
            Voucher.objects.bulk_create(
                Voucher(router=form.cleaned_data["router"], package=form.cleaned_data["package"], batch=batch)
                for _ in range(form.cleaned_data["count"])
            )
        return redirect("dashboard:voucher_print", batch=batch)

    batches = (
        Voucher.objects.filter(router__owner=owner, payment__isnull=True)
        .exclude(batch="")
        .values("batch", "package__name")
        .annotate(
            count=Count("pk"),
            used=Count("pk", filter=Q(activated_at__isnull=False)),
            created_at=Min("created_at"),
        )
        .order_by("-created_at")[:10]
    )
    return render_owner(
        request, "dashboard/vouchers.html",
        {"form": form, "batches": batches, "count_choices": VoucherBatchForm.COUNT_CHOICES,
         "has_routers": owner.routers.exists(), "has_packages": owner.packages.exists()},
        "vouchers", _("Vocha"),
    )


@owner_required
def voucher_print(request, batch):
    owner = request.owner
    items = Voucher.objects.filter(router__owner=owner, batch=batch).select_related("package", "router")
    if not items:
        raise Http404
    return render(request, "dashboard/voucher_print.html", {"owner": owner, "vouchers": items, "site_host": _site_host(request), "batch": batch})


@owner_required
def voucher_pdf(request, batch):
    owner = request.owner
    items = list(Voucher.objects.filter(router__owner=owner, batch=batch).select_related("package", "router"))
    if not items:
        raise Http404
    pdf = voucher_pdf_render(owner, items, _site_host(request))
    filename = f"vocha-{slugify(owner.business_name) or 'jamiilite'}-{batch}.pdf"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _site_host(request):
    return settings.JAMIILITE_VOUCHER_SITE


# --- Mauzo -------------------------------------------------------------------------

@owner_required
def sales(request):
    paid = owner_payments(request.owner).filter(status=Payment.Status.PAID)
    page = Paginator(paid.select_related("package", "router").order_by("-paid_at"), 25).get_page(request.GET.get("ukurasa"))
    summary = sales_summary(owner_payments(request.owner))
    return render_owner(
        request, "dashboard/sales.html",
        {"page": page, "days": _sales_by_day(paid, page.object_list), "summary": summary,
         "month_average": summary["month_amount"] // 30,
         "chart": bar_chart(daily_totals(paid, "paid_at", "amount", days=30))},
        "sales", _("Mauzo"),
    )


def _sales_by_day(paid, sales):
    """Mauzo ya ukurasa huu yakiwa yamepangwa kwa siku, kila siku na jumla yake kamili."""
    tz = timezone.get_current_timezone()
    days = []
    for sale in sales:
        day = timezone.localtime(sale.paid_at, tz).date()
        if not days or days[-1]["date"] != day:
            days.append({"date": day, "first": sale.paid_at, "sales": []})
        days[-1]["sales"].append(sale)
    if days:
        totals = {
            row["day"]: row
            for row in paid.filter(paid_at__date__in=[d["date"] for d in days])
            .annotate(day=TruncDate("paid_at", tzinfo=tz)).values("day")
            .annotate(total=Sum("amount"), count=Count("pk"))
        }
        for day in days:
            row = totals.get(day["date"], {})
            day["total"], day["count"] = row.get("total", 0), row.get("count", 0)
    return days


# --- Salio na kutoa pesa -------------------------------------------------------------

QUICK_WITHDRAW_AMOUNTS = (5_000, 10_000, 20_000, 50_000, 100_000)


@owner_required
@require_http_methods(["GET", "POST"])
def wallet_view(request):
    owner = request.owner
    phone = "0" + owner.phone[3:] if owner.phone.startswith("255") else owner.phone
    form = WithdrawForm(request.POST or None, initial={"phone": phone})
    if request.method == "POST" and form.is_valid():
        try:
            wallet.request_withdrawal(owner, form.cleaned_data["amount"], form.cleaned_data["phone"])
        except ValidationError as exc:
            form.add_error("amount", exc.messages[0])
        else:
            messages.success(request, _("Ombi lako limepokelewa. Pesa itatumwa kwenye namba yako hivi karibuni."))
            return redirect("dashboard:wallet")
    page = Paginator(owner.ledger.all(), 20).get_page(request.GET.get("ukurasa"))
    balance = wallet.balance(owner)
    min_withdrawal = config.current().min_withdrawal
    quick_amounts = [v for v in QUICK_WITHDRAW_AMOUNTS if min_withdrawal <= v < balance][:3]
    return render_owner(
        request, "dashboard/wallet.html",
        {"balance": balance, "form": form, "page": page, "quick_amounts": quick_amounts if balance >= min_withdrawal else [],
         "withdrawals": owner.withdrawals.all()[:8], "min_withdrawal": min_withdrawal},
        "wallet", _("Salio"),
    )


# --- Usajili -----------------------------------------------------------------------

@owner_required
@require_http_methods(["GET", "POST"])
def subscription(request):
    owner = request.owner
    if request.method == "POST" and request.POST.get("pay_with") == "mobile":
        return _start_mobile_subscription(request, owner)
    if request.method == "POST":
        months = 3 if request.POST.get("months") == "3" else 1
        try:
            subscriptions.pay_from_balance(owner, months=months)
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, _("Asante! Umelipia miezi %(months)s.") % {"months": months})
        return redirect("dashboard:subscription")
    return render_owner(
        request, "dashboard/subscription.html",
        {"balance": wallet.balance(owner), "charges": owner.subscription_charges.all()[:12],
         "fee_3": config.current().monthly_fee * 3, "cash_source": SubscriptionCharge.Source.CASH,
         "pay_phone": _local_phone(owner.phone)},
        "subscription", _("Usajili"),
    )


def _local_phone(phone):
    return "0" + phone[3:] if phone.startswith("255") else phone


# Maombi 3 ya kulipia ada kwa simu kwa dakika 10, ili mtu asitumie ukurasa kutuma maombi mengi.
MOBILE_SUB_LIMIT = (3, timedelta(minutes=10))
PESAPAL_CHECKOUT_HOSTS = ("pay.pesapal.com", "cybqa.pesapal.com")


def _start_mobile_subscription(request, owner):
    months = 3 if request.POST.get("months") == "3" else 1
    try:
        phone = normalize_tz_phone(request.POST.get("phone", ""))
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("dashboard:subscription")
    key = f"subpay:owner:{owner.pk}"
    if ratelimit.is_blocked(key, MOBILE_SUB_LIMIT[0]):
        messages.error(request, _("Maombi mengi ya malipo. Subiri dakika chache, kisha ujaribu tena."))
        return redirect("dashboard:subscription")
    ratelimit.hit(key, MOBILE_SUB_LIMIT[1])
    sub_payment = subscriptions.start_mobile_payment(owner, months, phone)
    if sub_payment.status == SubscriptionPayment.Status.FAILED:
        messages.error(request, sub_payment.failure_reason or _("Malipo hayakukamilika."))
        return redirect("dashboard:subscription")
    checkout = sub_payment.checkout_url
    if sub_payment.status == SubscriptionPayment.Status.PENDING and checkout and urlsplit(checkout).scheme == "https" \
            and urlsplit(checkout).hostname in PESAPAL_CHECKOUT_HOSTS:
        return redirect(checkout)
    return redirect("dashboard:subscription_payment", pk=sub_payment.pk)


@owner_required
@require_http_methods(["GET"])
def subscription_payment(request, pk):
    """Pesapal inamrudisha mmiliki hapa baada ya kulipa; tunamuuliza Pesapal hali halisi."""
    sub_payment = get_object_or_404(SubscriptionPayment, pk=pk, owner=request.owner)
    if sub_payment.status == SubscriptionPayment.Status.PENDING:
        sub_payment = subscriptions.sync_mobile_payment(sub_payment)
    return render_owner(
        request, "dashboard/subscription_payment.html", {"sub_payment": sub_payment},
        "subscription", _("Usajili"),
    )


# --- Mipangilio --------------------------------------------------------------------

@owner_required
@require_http_methods(["GET", "POST"])
def settings_view(request):
    owner = request.owner
    local_phone = "0" + owner.phone[3:] if owner.phone.startswith("255") else owner.phone
    form = OwnerSettingsForm(request.POST or None, request.FILES or None, instance=owner, initial={"phone": local_phone})
    if request.method == "POST" and form.is_valid():
        owner = form.save()
        translation.activate(owner.language)
        messages.success(request, _("Mipangilio imehifadhiwa."))
        return _remember_language(redirect("dashboard:settings"), owner.language, request)
    return render_owner(request, "dashboard/settings.html", {"form": form}, "settings", _("Mipangilio"))
