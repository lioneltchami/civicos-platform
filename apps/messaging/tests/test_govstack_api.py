"""GovStack Messaging API tests covering the official Cucumber contract."""

from __future__ import annotations

import base64
import json

from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.messaging.models import MessagingCallbackReceipt, MessagingDispatch, MessagingRecipient

SINGLE_BODY = {
    "callback": {"URI": "https://example.com/callback/emails/requestUID"},
    "senderInfo": {
        "organisationName": "Example Medical Insitution",
        "organisationRegNr": "GOV1234567890",
        "onBehalfOfName": "Example Medical Insitution",
        "onBehalfOfRegNr": "GOV1234567890",
        "email": "sender@example.com",
        "replyTo": "reply-to@example.com",
        "name": "Example Doctor",
    },
    "recipientInfo": {
        "email": "customer@example.com",
        "emailCC": "customer-cc@example.com",
        "emailBCC": "customer-bcc@example.com",
        "name": "Example Customer",
    },
    "emailContent": {
        "encoding": "UTF-8",
        "title": "Example Title Of An Email",
        "content": "Example Customer",
    },
}

BATCH_RECIPIENTS = [
    {
        "recipientInfo": {
            "email": "customer@example.com",
            "emailCC": "customer-cc@example.com",
            "emailBCC": "customer-bcc@example.com",
            "name": "Example Customer",
        }
    },
    {"recipientInfo": {"email": "dear-customer@example.com", "name": "Unknown Customer"}},
]


def _batch_body() -> dict:
    body = json.loads(json.dumps(SINGLE_BODY))
    body["recipientInfo"] = {
        "batchEmailAsBase64": base64.b64encode(json.dumps(BATCH_RECIPIENTS).encode()).decode()
    }
    return body


class MessagingGovStackAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _post(self, path, body=None, api_key="abcdef12345", extra_headers=None):
        headers = {}
        if api_key is not None:
            headers["HTTP_API_KEY"] = api_key
        if extra_headers:
            headers.update(extra_headers)
        return self.client.post(path, body, format="json", **headers)

    def test_send_single_returns_request_uid_and_delivers(self):
        response = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"].split(";")[0], "application/json")
        payload = response.json()
        self.assertTrue(payload["requestUID"])
        self.assertEqual(payload["requestUID"], payload["requestUid"])
        dispatch = MessagingDispatch.objects.get(request_uid=payload["requestUID"])
        self.assertEqual(dispatch.recipients.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_send_batch_decodes_base64_recipients(self):
        response = self._post(
            "/api/v1/messaging/send/email/batch", _batch_body(), api_key="xyz0987"
        )
        self.assertEqual(response.status_code, 200)
        dispatch = MessagingDispatch.objects.get(request_uid=response.json()["requestUID"])
        self.assertEqual(dispatch.recipients.count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_send_batch_accepts_single_recipient_shape_used_by_later_harness_steps(self):
        response = self._post("/api/v1/messaging/send/email/batch", SINGLE_BODY)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            MessagingRecipient.objects.filter(
                dispatch__request_uid=response.json()["requestUID"]
            ).count(),
            1,
        )

    def test_missing_api_key_or_body_returns_405(self):
        missing_key = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY, api_key=None)
        missing_body = self._post("/api/v1/messaging/send/email/single", {}, api_key="abcdef12345")
        self.assertEqual(missing_key.status_code, 405)
        self.assertEqual(missing_body.status_code, 405)

    def test_unallowed_methods_return_405_and_allow_header(self):
        for method in ("get", "put", "delete"):
            response = getattr(self.client, method)(
                "/api/v1/messaging/send/email/single",
                HTTP_API_KEY="abcdef12345",
            )
            self.assertEqual(response.status_code, 405, method)
            self.assertIn("POST", response["Allow"])

    def test_status_returns_requested_keys_including_not_sent_spellings(self):
        send = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY)
        request_uid = send.json()["requestUID"]
        response = self.client.get(
            "/api/v1/messaging/status/email",
            {
                "status[]": [
                    "scheduled",
                    "processing",
                    "deferred",
                    "bounced",
                    "not sent",
                    "delivered",
                ]
            },
            HTTP_API_KEY="abcdef12345",
            HTTP_REQUESTUID=request_uid,
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            set(payload),
            {"scheduled", "processing", "deferred", "bounced", "not sent", "delivered"},
        )
        self.assertEqual(payload["delivered"], 1)

        underscore = self.client.get(
            "/api/v1/messaging/status/email",
            {"status[]": ["not_sent", "delivered"]},
            HTTP_API_KEY="abcdef12345",
            HTTP_REQUESTUID=request_uid,
        )
        self.assertEqual(set(underscore.json()), {"not_sent", "delivered"})

    def test_status_missing_inputs_return_405(self):
        send = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY)
        request_uid = send.json()["requestUID"]
        missing_key = self.client.get(
            "/api/v1/messaging/status/email",
            {"status[]": ["delivered"]},
            HTTP_REQUESTUID=request_uid,
        )
        missing_uid = self.client.get(
            "/api/v1/messaging/status/email",
            {"status[]": ["delivered"]},
            HTTP_API_KEY="abcdef12345",
        )
        missing_status = self.client.get(
            "/api/v1/messaging/status/email",
            HTTP_API_KEY="abcdef12345",
            HTTP_REQUESTUID=request_uid,
        )
        self.assertEqual(missing_key.status_code, 405)
        self.assertEqual(missing_uid.status_code, 405)
        self.assertEqual(missing_status.status_code, 405)

    def test_callback_accepts_meta_and_content(self):
        send = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY)
        request_uid = send.json()["requestUID"]
        response = self.client.post(
            "/api/v1/messaging/callback/email",
            {
                "meta": "Meta-info",
                "content": "Q2xpZW50LXNwZWNpZmljIGNvbnRlbnQsIG1vc3QgbGlrZWx5IEpTT04=",
            },
            format="json",
            HTTP_API_KEY="abcdef12345",
            HTTP_REQUESTUID=request_uid,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(MessagingCallbackReceipt.objects.count(), 1)

    def test_callback_missing_payload_returns_405(self):
        send = self._post("/api/v1/messaging/send/email/single", SINGLE_BODY)
        response = self.client.post(
            "/api/v1/messaging/callback/email",
            {},
            format="json",
            HTTP_API_KEY="abcdef12345",
            HTTP_REQUESTUID=send.json()["requestUID"],
        )
        self.assertEqual(response.status_code, 405)

    def test_openapi_header_spellings_are_accepted(self):
        response = self.client.post(
            "/api/v1/messaging/send/email/single",
            SINGLE_BODY,
            format="json",
            HTTP_APIKEY="abcdef12345",
        )
        self.assertEqual(response.status_code, 200)
        status_response = self.client.get(
            "/api/v1/messaging/status/email",
            {"status": ["delivered"]},
            HTTP_APIKEY="abcdef12345",
            HTTP_REQUESTUID=response.json()["requestUid"],
        )
        self.assertEqual(status_response.status_code, 200)

    @override_settings(
        GOVSTACK_REQUIRE_MESSAGING_AUTH=True,
        GOVSTACK_MESSAGING_API_KEYS="prod-messaging-key",
    )
    def test_production_auth_rejects_unknown_key(self):
        denied = self._post(
            "/api/v1/messaging/send/email/single",
            SINGLE_BODY,
            api_key="abcdef12345",
        )
        allowed = self._post(
            "/api/v1/messaging/send/email/single",
            SINGLE_BODY,
            api_key="prod-messaging-key",
        )
        self.assertEqual(denied.status_code, 405)
        self.assertEqual(allowed.status_code, 200)
