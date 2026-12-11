from django.db import models


class Device(models.Model):
    """Simu ya mmiliki inayopokea arifa (push) kupitia Firebase Cloud Messaging."""

    owner = models.ForeignKey(
        "core.Owner", on_delete=models.CASCADE, related_name="devices", verbose_name="mmiliki"
    )
    token = models.CharField("token ya FCM", max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "simu ya arifa"
        verbose_name_plural = "simu za arifa"
        ordering = ["-last_seen"]

    def __str__(self):
        return f"{self.owner} ({self.token[:12]}…)"
