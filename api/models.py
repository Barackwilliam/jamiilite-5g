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


class AppAnnouncement(models.Model):
    """Toleo la app lililotangazwa kwa arifa: kila build inatangazwa mara moja tu."""

    build = models.PositiveIntegerField("build", unique=True)
    version = models.CharField("toleo", max_length=20)
    devices = models.PositiveIntegerField("simu zilizotumiwa", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "tangazo la toleo"
        verbose_name_plural = "matangazo ya toleo"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.version} ({self.build})"
