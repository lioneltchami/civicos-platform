"""Seed disposable state required by the pinned GovStack Messaging API suite.

The command is fail-closed: it runs only when ``GOVSTACK_TEST_TARGET=local``.
The official suite creates its own dispatches and does not need fixture rows.
"""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Prepare a local-only GovStack Messaging candidate. Creates no production records."

    def handle(self, *args, **options) -> None:  # noqa: ANN002, ANN003
        if os.environ.get("GOVSTACK_TEST_TARGET") != "local":
            raise CommandError(
                "seed_govstack_messaging_candidate requires GOVSTACK_TEST_TARGET=local."
            )
        self.stdout.write(
            self.style.SUCCESS(
                "seed_govstack_messaging_candidate: local candidate is ready; "
                "the official suite creates its own requestUID values."
            )
        )
