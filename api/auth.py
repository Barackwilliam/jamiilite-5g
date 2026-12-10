"""Token ya app inaisha muda wake: simu ikiibiwa au token ikivuja, haidumu milele."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed


def token_expired(token, now=None):
    now = now or timezone.now()
    return token.created < now - timedelta(days=settings.JAMIILITE_APP_TOKEN_DAYS)


class ExpiringTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if token_expired(token):
            token.delete()
            raise AuthenticationFailed(_("Muda wa kuingia umeisha. Ingia tena."))
        return user, token
