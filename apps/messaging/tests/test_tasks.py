from django.core import mail
from django.test import TestCase

from apps.messaging.models import MessagingRecipientStatus
from apps.messaging.services import accept_dispatch, kind_single
from apps.messaging.tasks import deliver_dispatch

from .test_govstack_api import SINGLE_BODY


class MessagingTaskTests(TestCase):
    def test_deliver_dispatch_marks_recipient_delivered(self):
        dispatch = accept_dispatch(kind=kind_single(), api_key="abcdef12345", payload=SINGLE_BODY)
        deliver_dispatch(str(dispatch.pk))
        recipient = dispatch.recipients.get()
        recipient.refresh_from_db()
        self.assertEqual(recipient.status, MessagingRecipientStatus.DELIVERED)
        self.assertEqual(len(mail.outbox), 1)
