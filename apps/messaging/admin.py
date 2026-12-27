from django.contrib import admin

from .models import MessagingCallbackReceipt, MessagingDispatch, MessagingRecipient


@admin.register(MessagingDispatch)
class MessagingDispatchAdmin(admin.ModelAdmin):
    list_display = ("request_uid", "kind", "created_at")
    search_fields = ("request_uid",)
    readonly_fields = (
        "request_uid",
        "kind",
        "api_key_fingerprint",
        "payload_hash",
        "callback_uri",
        "sender_email",
        "sender_name",
        "reply_to",
        "subject",
        "body",
        "encoding",
        "created_at",
        "updated_at",
    )


@admin.register(MessagingRecipient)
class MessagingRecipientAdmin(admin.ModelAdmin):
    list_display = ("dispatch", "status", "created_at")
    list_filter = ("status",)
    readonly_fields = (
        "dispatch",
        "email",
        "email_cc",
        "email_bcc",
        "name",
        "status",
        "created_at",
        "updated_at",
    )


@admin.register(MessagingCallbackReceipt)
class MessagingCallbackReceiptAdmin(admin.ModelAdmin):
    list_display = ("dispatch", "created_at")
    readonly_fields = ("dispatch", "meta", "content", "created_at", "updated_at")
