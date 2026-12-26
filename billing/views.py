import uuid

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import Payment, SubscriptionPayment
from .services import sync_with_provider
from .subscriptions import sync_mobile_payment


@csrf_exempt  # Inaitwa na Pesapal, si browser. Hatuamini maudhui yake: tunamuuliza Pesapal mwenyewe.
@require_http_methods(["GET", "POST"])
def pesapal_ipn(request):
    params = request.GET if request.method == "GET" else request.POST
    tracking_id = params.get("OrderTrackingId", "")
    reference = params.get("OrderMerchantReference", "")
    reply = {
        "orderNotificationType": params.get("OrderNotificationType", "IPNCHANGE"),
        "orderTrackingId": tracking_id,
        "orderMerchantReference": reference,
        "status": 500,
    }
    payment = Payment.objects.filter(pk=reference, provider_reference=tracking_id).first() if _is_uuid(reference) and tracking_id else None
    if payment is None and _is_uuid(reference) and tracking_id:
        sub_payment = SubscriptionPayment.objects.filter(pk=reference, provider_reference=tracking_id).first()
        if sub_payment is not None:
            sync_mobile_payment(sub_payment, throttle=False)
            reply["status"] = 200
            return JsonResponse(reply)
    if payment is not None:
        # Hata malipo yaliyokwisha lipwa yanaulizwa tena: Pesapal inaweza kuripoti kuwa yamerudishwa.
        sync_with_provider(payment, throttle=False, check_paid=True)
        reply["status"] = 200
    return JsonResponse(reply)


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True
