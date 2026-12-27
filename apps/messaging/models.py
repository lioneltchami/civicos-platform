"""
GovStack Messaging BB persistence.

Stores one dispatch per accepted send request and one recipient row per
destination address. Contact fields are operational delivery data; application
logs must not copy them.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


class MessagingDispatchKind(models.TextChoices):
    SINGLE = "single", _("Single")
    BATCH = "batch", _("Batch")


class MessagingRecipientStatus(models.TextChoices):
    SCHEDULED = "scheduled", _("Scheduled")
    PROCESSING = "processing", _("Processing")
    DEFERRED = "deferred", _("Deferred")
    BOUNCED = "bounced", _("Bounced")
    NOT_SENT = "not_sent", _("Not sent")
    DELIVERED = "delivered", _("Delivered")


class MessagingDispatch(BaseModel):
    """An accepted GovStack send request, addressed later by requestUID."""

    request_uid = models.CharField(max_length=64, unique=True, db_index=True)
    kind = models.CharField(max_length=16, choices=MessagingDispatchKind.choices)
    api_key_fingerprint = models.CharField(max_length=64)
    payload_hash = models.CharField(max_length=64, db_index=True)
    callback_uri = models.URLField(max_length=500, blank=True)
    sender_email = models.EmailField(blank=True)
    sender_name = models.CharField(max_length=255, blank=True)
    reply_to = models.EmailField(blank=True)
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField(blank=True)
    encoding = models.CharField(max_length=32, default="UTF-8")

    class Meta:
        verbose_name = _("Messaging dispatch")
        verbose_name_plural = _("Messaging dispatches")
        ordering = ["-created_at"]  # noqa: RUF012

    def __str__(self) -> str:
        return f"{self.kind}:{self.request_uid}"


class MessagingRecipient(BaseModel):
    """One destination address belonging to a dispatch."""

    dispatch = models.ForeignKey(
        MessagingDispatch,
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    email = models.EmailField()
    email_cc = models.EmailField(blank=True)
    email_bcc = models.EmailField(blank=True)
    name = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=16,
        choices=MessagingRecipientStatus.choices,
        default=MessagingRecipientStatus.SCHEDULED,
        db_index=True,
    )

    class Meta:
        verbose_name = _("Messaging recipient")
        verbose_name_plural = _("Messaging recipients")
        indexes = [  # noqa: RUF012
            models.Index(fields=["dispatch", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.dispatch.request_uid}:{self.status}"


class MessagingCallbackReceipt(BaseModel):
    """Inbound callback posted to /callback/email for a prior dispatch."""

    dispatch = models.ForeignKey(
        MessagingDispatch,
        on_delete=models.CASCADE,
        related_name="callback_receipts",
    )
    meta = models.CharField(max_length=255, blank=True)
    content = models.TextField(blank=True)

    class Meta:
        verbose_name = _("Messaging callback receipt")
        verbose_name_plural = _("Messaging callback receipts")
        ordering = ["-created_at"]  # noqa: RUF012
