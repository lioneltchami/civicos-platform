"""Regression tests for the local GovStack Messaging candidate fixture."""

from __future__ import annotations

from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase


class GovStackMessagingCandidateFixtureTests(TestCase):
    def test_fixture_command_refuses_any_non_local_target(self):
        with patch.dict("os.environ", {"GOVSTACK_TEST_TARGET": "staging"}, clear=False):
            with self.assertRaises(CommandError):
                call_command("seed_govstack_messaging_candidate")

    def test_fixture_command_succeeds_for_local_target(self):
        with patch.dict("os.environ", {"GOVSTACK_TEST_TARGET": "local"}, clear=False):
            call_command("seed_govstack_messaging_candidate")
            call_command("seed_govstack_messaging_candidate")
