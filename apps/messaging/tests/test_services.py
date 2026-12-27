from django.test import SimpleTestCase

from apps.messaging.services import extract_recipients, payload_is_complete

from .test_govstack_api import BATCH_RECIPIENTS, SINGLE_BODY, _batch_body


class MessagingServiceTests(SimpleTestCase):
    def test_extract_single_and_batch_recipients(self):
        self.assertEqual(len(extract_recipients(SINGLE_BODY)), 1)
        self.assertEqual(len(extract_recipients(_batch_body())), 2)
        self.assertEqual(BATCH_RECIPIENTS[1]["recipientInfo"]["email"], "dear-customer@example.com")

    def test_incomplete_payload_is_rejected(self):
        self.assertFalse(payload_is_complete({}))
        self.assertFalse(payload_is_complete({"emailContent": {"title": "x"}}))
        self.assertTrue(payload_is_complete(SINGLE_BODY))
