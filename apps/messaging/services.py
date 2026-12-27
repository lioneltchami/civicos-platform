"""GovStack Messaging BB service layer."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
from typing import Any

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from .models import (
    MessagingCallbackReceipt,
    MessagingDispatch,
    MessagingDispatchKind,
    MessagingRecipient,
    MessagingRecipientStatus,
)

logger = logging.getLogger(__name__)

STATUS_ALIASES = {
    "scheduled": MessagingRecipientStatus.SCHEDULED,
    "processing": MessagingRecipientStatus.PROCESSING,
    "deferred": MessagingRecipientStatus.DEFERRED,
    "bounced": MessagingRecipientStatus.BOUNCED,
    "delivered": MessagingRecipientStatus.DELIVERED,
    "not_sent": MessagingRecipientStatus.NOT_SENT,
    "not sent": MessagingRecipientStatus.NOT_SENT,
    "notSent": MessagingRecipientStatus.NOT_SENT,
}


def fingerprint_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def generate_request_uid() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(6)]
    return "-".join(groups)


def payload_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _valid_email(value: str) -> bool:
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


def _decode_batch_recipients(encoded: str) -> list[dict[str, Any]]:
    try:
        raw = base64.b64decode(encoded, validate=True)
        decoded = json.loads(raw.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    if not isinstance(decoded, list):
        return []
    recipients: list[dict[str, Any]] = []
    for item in decoded:
        if not isinstance(item, dict):
            continue
        info = item.get("recipientInfo", item)
        if isinstance(info, dict):
            recipients.append(info)
    return recipients


def extract_recipients(payload: dict[str, Any]) -> list[dict[str, str]]:
    """
    Accept both the OpenAPI single-recipient object and the batch base64 list.

    The official Cucumber helpers mutate a shared fixture, so the batch
    endpoint can receive a single-recipient body and the single endpoint can
    receive ``batchEmailAsBase64``. Both shapes are accepted.
    """
    recipient_info = _as_dict(payload.get("recipientInfo"))
    raw_recipients: list[dict[str, Any]] = []
    encoded = recipient_info.get("batchEmailAsBase64")
    if isinstance(encoded, str) and encoded.strip():
        raw_recipients.extend(_decode_batch_recipients(encoded.strip()))
    elif recipient_info.get("email"):
        raw_recipients.append(recipient_info)

    recipients: list[dict[str, str]] = []
    for info in raw_recipients:
        email = str(info.get("email") or "").strip()
        if not email or not _valid_email(email):
            continue
        cc = str(info.get("emailCC") or "").strip()
        bcc = str(info.get("emailBCC") or "").strip()
        recipients.append(
            {
                "email": email,
                "email_cc": cc if cc and _valid_email(cc) else "",
                "email_bcc": bcc if bcc and _valid_email(bcc) else "",
                "name": str(info.get("name") or "").strip(),
            }
        )
    return recipients


def extract_content(payload: dict[str, Any]) -> tuple[str, str, str]:
    content = _as_dict(payload.get("emailContent"))
    title = str(content.get("title") or "").strip()
    body = str(content.get("content") or "").strip()
    encoding = str(content.get("encoding") or "UTF-8").strip() or "UTF-8"
    return title, body, encoding


def extract_callback_uri(payload: dict[str, Any]) -> str:
    callback = payload.get("callback") or payload.get("callbackURI") or {}
    if isinstance(callback, str):
        return callback.strip()
    if isinstance(callback, dict):
        return str(callback.get("URI") or "").strip()
    return ""


def extract_sender(payload: dict[str, Any]) -> tuple[str, str, str]:
    sender = _as_dict(payload.get("senderInfo"))
    email = str(sender.get("email") or "").strip()
    reply_to = str(sender.get("replyTo") or "").strip()
    name = str(sender.get("name") or sender.get("organisationName") or "").strip()
    if email and not _valid_email(email):
        email = ""
    if reply_to and not _valid_email(reply_to):
        reply_to = ""
    return email, name, reply_to


def payload_is_complete(payload: Any) -> bool:
    if not isinstance(payload, dict) or not payload:
        return False
    title, body, _encoding = extract_content(payload)
    return bool(title and body and extract_recipients(payload))


@transaction.atomic
def accept_dispatch(
    *,
    kind: str,
    api_key: str,
    payload: dict[str, Any],
) -> MessagingDispatch:
    title, body, encoding = extract_content(payload)
    sender_email, sender_name, reply_to = extract_sender(payload)
    dispatch = MessagingDispatch.objects.create(
        request_uid=generate_request_uid(),
        kind=kind,
        api_key_fingerprint=fingerprint_api_key(api_key),
        payload_hash=payload_hash(payload),
        callback_uri=extract_callback_uri(payload),
        sender_email=sender_email,
        sender_name=sender_name,
        reply_to=reply_to,
        subject=title,
        body=body,
        encoding=encoding,
    )
    MessagingRecipient.objects.bulk_create(
        [
            MessagingRecipient(
                dispatch=dispatch,
                email=item["email"],
                email_cc=item["email_cc"],
                email_bcc=item["email_bcc"],
                name=item["name"],
                status=MessagingRecipientStatus.SCHEDULED,
            )
            for item in extract_recipients(payload)
        ]
    )
    return dispatch


def status_counts(dispatch: MessagingDispatch, requested: list[str]) -> dict[str, int]:
    counts_by_status: dict[str, int] = {
        choice: 0 for choice, _label in MessagingRecipientStatus.choices
    }
    for status in dispatch.recipients.values_list("status", flat=True):
        counts_by_status[status] = counts_by_status.get(status, 0) + 1

    response: dict[str, int] = {}
    for key in requested:
        mapped = STATUS_ALIASES.get(key)
        response[key] = counts_by_status.get(mapped, 0) if mapped else 0
    return response


def record_callback(
    *,
    dispatch: MessagingDispatch,
    meta: str,
    content: str,
) -> MessagingCallbackReceipt:
    return MessagingCallbackReceipt.objects.create(
        dispatch=dispatch,
        meta=meta,
        content=content,
    )


def lookup_dispatch(request_uid: str) -> MessagingDispatch | None:
    if not request_uid:
        return None
    return MessagingDispatch.objects.filter(request_uid=request_uid).first()


def kind_single() -> str:
    return MessagingDispatchKind.SINGLE


def kind_batch() -> str:
    return MessagingDispatchKind.BATCH
