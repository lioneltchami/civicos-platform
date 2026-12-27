"""Celery delivery for accepted GovStack Messaging dispatches."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail import EmailMessage

from celery import shared_task

from .models import MessagingDispatch, MessagingRecipientStatus

logger = logging.getLogger(__name__)


def _notify_callback(dispatch: MessagingDispatch) -> None:
    if not dispatch.callback_uri:
        return
    payload = json.dumps(
        {
            "requestUID": dispatch.request_uid,
            "requestUid": dispatch.request_uid,
        }
    ).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 — callback URI is caller-supplied by design
        dispatch.callback_uri,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=5)  # noqa: S310
    except (urllib.error.URLError, TimeoutError, ValueError):
        logger.info(
            "Messaging callback delivery failed for request_uid=%s",
            dispatch.request_uid,
        )


@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
    name="messaging.deliver_dispatch",
)
def deliver_dispatch(dispatch_id: str) -> None:
    try:
        dispatch = MessagingDispatch.objects.prefetch_related("recipients").get(pk=dispatch_id)
    except MessagingDispatch.DoesNotExist:
        logger.warning("deliver_dispatch: dispatch_id=%s not found", dispatch_id)
        return

    from_email = dispatch.sender_email or getattr(
        settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"
    )
    recipients = list(dispatch.recipients.all())
    for recipient in recipients:
        recipient.status = MessagingRecipientStatus.PROCESSING
        recipient.save(update_fields=["status", "updated_at"])
        message = EmailMessage(
            subject=dispatch.subject,
            body=dispatch.body,
            from_email=from_email,
            to=[recipient.email],
            cc=[recipient.email_cc] if recipient.email_cc else None,
            bcc=[recipient.email_bcc] if recipient.email_bcc else None,
            reply_to=[dispatch.reply_to] if dispatch.reply_to else None,
        )
        try:
            sent = message.send(fail_silently=False)
        except Exception:
            recipient.status = MessagingRecipientStatus.NOT_SENT
            recipient.save(update_fields=["status", "updated_at"])
            logger.exception(
                "Messaging delivery failed for request_uid=%s recipient_id=%s",
                dispatch.request_uid,
                recipient.pk,
            )
            raise
        recipient.status = (
            MessagingRecipientStatus.DELIVERED if sent else MessagingRecipientStatus.NOT_SENT
        )
        recipient.save(update_fields=["status", "updated_at"])

    _notify_callback(dispatch)
