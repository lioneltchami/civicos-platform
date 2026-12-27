"""
GovStack Messaging BB API views.

The official Cucumber suite uses header names ``api_key`` and ``requestUID``,
JSON bodies, and HTTP 405 for missing required inputs. OpenAPI uses
``apiKey`` / ``requestUid``. Both spellings are accepted.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .services import (
    accept_dispatch,
    kind_batch,
    kind_single,
    lookup_dispatch,
    payload_is_complete,
    record_callback,
    status_counts,
)
from .tasks import deliver_dispatch

_SUCCESS_MESSAGE = 'Request successfully accepted. Use "requestUID" to track it\'s status.'


def _header(request, *names: str) -> str:  # noqa: ANN001
    for name in names:
        value = request.headers.get(name)
        if value:
            return str(value).strip()
    return ""


def api_key_from_request(request) -> str:  # noqa: ANN001
    # Django/WSGI drops HTTP headers whose names contain underscores, so the
    # official suite header ``api_key`` is also accepted as ``Api-Key`` /
    # ``X-Api-Key`` after the local Caddy adaptor rewrites it.
    value = _header(request, "api_key", "apiKey", "Api-Key", "X-Api-Key")
    if value:
        return value
    meta = getattr(request, "META", {})
    for key in ("HTTP_API_KEY", "HTTP_APIKEY", "HTTP_X_API_KEY"):
        raw = meta.get(key)
        if raw:
            return str(raw).strip()
    return ""


def request_uid_from_request(request) -> str:  # noqa: ANN001
    return _header(request, "requestUID", "requestUid")


def _configured_api_keys() -> set[str]:
    raw = getattr(settings, "GOVSTACK_MESSAGING_API_KEYS", "") or ""
    if isinstance(raw, list | tuple | set):
        return {str(item).strip() for item in raw if str(item).strip()}
    return {part.strip() for part in str(raw).split(",") if part.strip()}


def api_key_is_accepted(api_key: str) -> bool:
    if not api_key:
        return False
    if not getattr(settings, "GOVSTACK_REQUIRE_MESSAGING_AUTH", False):
        return True
    allowed = _configured_api_keys()
    return bool(allowed) and api_key in allowed


def method_not_allowed(allow: str) -> Response:
    response = Response({}, status=status.HTTP_405_METHOD_NOT_ALLOWED)
    response["Allow"] = allow
    return response


def parse_payload(request) -> dict[str, Any] | None:  # noqa: ANN001
    data = request.data
    if isinstance(data, dict) and data:
        return data
    raw_query = request.query_params.get("body")
    if raw_query:
        import json

        try:
            parsed = json.loads(raw_query)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


class MessagingAPIKeyPermission(BasePermission):
    """Require a present api_key; optionally require a configured production key."""

    def has_permission(self, request, view) -> bool:  # noqa: ANN001
        return api_key_is_accepted(api_key_from_request(request))


class MessagingGovStackAPIView(APIView):
    authentication_classes: list = []  # noqa: RUF012
    permission_classes = [MessagingAPIKeyPermission]  # noqa: RUF012
    throttle_classes = [ScopedRateThrottle]  # noqa: RUF012
    throttle_scope = "govstack_bb"

    def permission_denied(
        self,
        request: Request,
        message: str | None = None,
        code: str | None = None,
    ) -> None:
        # The official suite treats a missing api_key as 405, not 401/403.
        raise MessagingMethodNotAllowedError(self.allowed_method)

    def handle_exception(self, exc: Exception) -> Response:
        if isinstance(exc, MessagingMethodNotAllowedError):
            return method_not_allowed(exc.allow)
        return super().handle_exception(exc)

    @property
    def allowed_method(self) -> str:
        return "POST"


class MessagingMethodNotAllowedError(Exception):
    def __init__(self, allow: str) -> None:
        super().__init__(allow)
        self.allow = allow


class SendEmailView(MessagingGovStackAPIView):
    kind = kind_single()
    allowed_method = "POST"

    def post(self, request: Request) -> Response:
        payload = parse_payload(request)
        if payload is None or not payload_is_complete(payload):
            return method_not_allowed("POST")
        dispatch = accept_dispatch(
            kind=self.kind,
            api_key=api_key_from_request(request),
            payload=payload,
        )
        deliver_dispatch.delay(str(dispatch.pk))
        return Response(
            {
                "response": _SUCCESS_MESSAGE,
                "requestUID": dispatch.request_uid,
                "requestUid": dispatch.request_uid,
            },
            status=status.HTTP_200_OK,
        )


class SendSingleEmailView(SendEmailView):
    kind = kind_single()


class SendBatchEmailView(SendEmailView):
    kind = kind_batch()


class StatusEmailView(MessagingGovStackAPIView):
    allowed_method = "GET"

    def get(self, request: Request) -> Response:
        request_uid = request_uid_from_request(request)
        requested = request.query_params.getlist("status[]") or request.query_params.getlist(
            "status"
        )
        if not request_uid or not requested:
            return method_not_allowed("GET")
        dispatch = lookup_dispatch(request_uid)
        if dispatch is None:
            return method_not_allowed("GET")
        return Response(status_counts(dispatch, requested), status=status.HTTP_200_OK)


class CallbackEmailView(MessagingGovStackAPIView):
    allowed_method = "POST"

    def post(self, request: Request) -> Response:
        request_uid = request_uid_from_request(request)
        payload = parse_payload(request)
        if not request_uid or payload is None:
            return method_not_allowed("POST")
        meta = str(payload.get("meta") or "").strip()
        content = str(payload.get("content") or "").strip()
        if not meta or not content:
            return method_not_allowed("POST")
        dispatch = lookup_dispatch(request_uid)
        if dispatch is None:
            return method_not_allowed("POST")
        record_callback(dispatch=dispatch, meta=meta, content=content)
        return Response({}, status=status.HTTP_200_OK)
