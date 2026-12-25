"""
Usajili wa mmiliki: siku za majaribio, kisha ada ya kila mwezi.

Muda ukiisha, mfumo unajaribu kulipa ada kutoka kwenye salio lake lenyewe.
Salio lisipotosha, mauzo mapya yanasimama, lakini vocha zilizokwisha kuuzwa
zinaendelea kufanya kazi hadi ziishe.
"""

import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core import config


from .models import LedgerEntry, SubscriptionCharge, SubscriptionPayment
from .providers import get_provider
from .providers.base import PaymentRequestResult
from .wallet import balance, lock_owner

logger = logging.getLogger(__name__)

PERIOD = timedelta(days=30)


def start_trial(owner, now=None):
    owner.trial_ends_at = (now or timezone.now()) + timedelta(days=config.current().trial_days)
    owner.save(update_fields=["trial_ends_at"])


def _extend(owner, months, now):
    start = max(now, owner.subscription_ends_at or now)
    owner.paid_until = start + PERIOD * months
    owner.save(update_fields=["paid_until"])
    return owner.paid_until


def pay_from_balance(owner, months=1, now=None, only_if_expired=False):
    """
    Lipa ada kutoka kwenye salio. Inarudisha SubscriptionCharge, au None kama
    `only_if_expired` na ombi lingine limeshalipa (hali inahakikiwa baada ya kufunga safu).
    """
    now = now or timezone.now()
    amount = config.current().monthly_fee * months
    with transaction.atomic():
        owner = lock_owner(owner)
        if only_if_expired and owner.has_active_subscription(now):
            return None
        if balance(owner) < amount:
            raise ValidationError(_("Salio halitoshi. Unahitaji Tsh %(amount)s.") % {"amount": f"{amount:,}"})
        period_end = _extend(owner, months, now)
        LedgerEntry.objects.create(
            owner=owner,
            kind=LedgerEntry.Kind.SUBSCRIPTION,
            amount=-amount,
            description=f"Ada ya JamiiLite, miezi {months}",
        )
        return SubscriptionCharge.objects.create(
            owner=owner, months=months, amount=amount,
            source=SubscriptionCharge.Source.BALANCE, period_end=period_end,
        )


def record_cash_payment(owner, months, by, now=None):
    """Super admin amepokea ada nje ya mfumo (mfano pesa taslimu)."""
    now = now or timezone.now()
    with transaction.atomic():
        owner = lock_owner(owner)
        period_end = _extend(owner, months, now)
        return SubscriptionCharge.objects.create(
            owner=owner, months=months, amount=config.current().monthly_fee * months,
            source=SubscriptionCharge.Source.CASH, period_end=period_end, created_by=by,
        )


def ensure_active(owner, now=None):
    """True kama mmiliki anaweza kuuza. Ikiisha, inajaribu kulipa kutoka salio."""
    now = now or timezone.now()
    if not owner.is_active:
        return False
    if owner.has_active_subscription(now):
        return True
    try:
        # Maombi mawili ya wakati mmoja (mfano wateja wawili kwenye ukurasa wa kulipia)
        # yasilipe ada mara mbili: la pili linaona usajili umeshalipwa.
        pay_from_balance(owner, now=now, only_if_expired=True)
    except ValidationError:
        return False
    owner.refresh_from_db()
    return owner.has_active_subscription(now)


# --- Kulipia ada kwa simu (Pesapal) ---------------------------------------------------

MOBILE_PENDING_TIMEOUT = timedelta(minutes=30)
MOBILE_CHECK_EVERY = timedelta(seconds=5)


def start_mobile_payment(owner, months, phone):
    """Anzisha malipo ya ada kwa simu. Yakithibitishwa, usajili unaongezwa wenyewe."""
    provider = get_provider()
    sub_payment = SubscriptionPayment.objects.create(
        owner=owner, months=months, amount=config.current().monthly_fee * months,
        phone=phone, provider=provider.name,
    )
    try:
        result = provider.request_subscription_payment(sub_payment)
    except Exception as exc:  # Mtoa huduma hakujibu: malipo yasibaki "yanasubiri".
        logger.exception("Ombi la malipo ya ada %s limeshindwa", sub_payment.pk)
        result = PaymentRequestResult(error=_("Imeshindwa kuwasiliana na mtoa huduma wa malipo. Jaribu tena.") + f" ({type(exc).__name__})")
    if result.error:
        sub_payment.status = SubscriptionPayment.Status.FAILED
        sub_payment.failure_reason = result.error[:255]
        sub_payment.save(update_fields=["status", "failure_reason"])
        return sub_payment
    sub_payment.provider_reference = result.reference
    sub_payment.checkout_url = result.checkout_url
    sub_payment.save(update_fields=["provider_reference", "checkout_url"])
    if result.confirmed:
        confirm_mobile_payment(sub_payment.pk)
        sub_payment.refresh_from_db()
    return sub_payment


def confirm_mobile_payment(sub_payment_id, now=None):
    """Malipo ya ada yamethibitishwa: ongeza usajili. Salama kuitwa mara nyingi."""
    now = now or timezone.now()
    with transaction.atomic():
        sub_payment = SubscriptionPayment.objects.select_for_update().get(pk=sub_payment_id)
        if sub_payment.status == SubscriptionPayment.Status.PAID:
            return sub_payment
        owner = lock_owner(sub_payment.owner)
        period_end = _extend(owner, sub_payment.months, now)
        sub_payment.charge = SubscriptionCharge.objects.create(
            owner=owner, months=sub_payment.months, amount=sub_payment.amount,
            source=SubscriptionCharge.Source.MOBILE, period_end=period_end,
        )
        sub_payment.status = SubscriptionPayment.Status.PAID
        sub_payment.paid_at = now
        sub_payment.save(update_fields=["charge", "status", "paid_at"])
        return sub_payment


def sync_mobile_payment(sub_payment, throttle=True, now=None):
    """Muulize mtoa huduma hali ya malipo ya ada; kiasi na sarafu lazima vilingane."""
    now = now or timezone.now()
    if sub_payment.status == SubscriptionPayment.Status.PAID:
        return sub_payment
    if throttle and sub_payment.last_checked_at and now - sub_payment.last_checked_at < MOBILE_CHECK_EVERY:
        return sub_payment
    SubscriptionPayment.objects.filter(pk=sub_payment.pk).update(last_checked_at=now)
    provider = get_provider()
    if provider.name != sub_payment.provider:
        return sub_payment
    try:
        result = provider.check_status(sub_payment)
    except Exception:
        logger.exception("Kukagua malipo ya ada %s kumeshindwa", sub_payment.pk)
        return sub_payment
    if result is None or result.state == "pending":
        if (sub_payment.status == SubscriptionPayment.Status.PENDING
                and now - sub_payment.created_at > MOBILE_PENDING_TIMEOUT):
            SubscriptionPayment.objects.filter(pk=sub_payment.pk, status=SubscriptionPayment.Status.PENDING).update(
                status=SubscriptionPayment.Status.FAILED, failure_reason=_("Muda wa kuthibitisha malipo umeisha."),
            )
    elif result.state == "paid":
        if result.amount != sub_payment.amount or (result.currency and result.currency != "TZS"):
            logger.error("Malipo ya ada %s: kiasi %s %s hakilingani na %s TZS",
                         sub_payment.pk, result.amount, result.currency, sub_payment.amount)
        else:
            confirm_mobile_payment(sub_payment.pk, now=now)
            if result.confirmation:
                SubscriptionPayment.objects.filter(pk=sub_payment.pk).update(confirmation_code=result.confirmation[:100])
    elif sub_payment.status == SubscriptionPayment.Status.PENDING:
        SubscriptionPayment.objects.filter(pk=sub_payment.pk, status=SubscriptionPayment.Status.PENDING).update(
            status=SubscriptionPayment.Status.FAILED,
            failure_reason=(result.reason or _("Malipo hayakukamilika."))[:255],
        )
    sub_payment.refresh_from_db()
    return sub_payment
