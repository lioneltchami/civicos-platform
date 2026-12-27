"""GovStack Messaging BB paths, mounted at /api/v1/messaging/."""

from django.urls import path

from . import govstack_views as v

urlpatterns = [
    path("send/email/single", v.SendSingleEmailView.as_view(), name="gs-messaging-send-single"),
    path("send/email/batch", v.SendBatchEmailView.as_view(), name="gs-messaging-send-batch"),
    path("status/email", v.StatusEmailView.as_view(), name="gs-messaging-status"),
    path("callback/email", v.CallbackEmailView.as_view(), name="gs-messaging-callback"),
]
