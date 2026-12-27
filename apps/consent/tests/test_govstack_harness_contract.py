"""Harness-facing Consent contract checks for the official bb-consent suite."""

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.consent.management.commands.seed_govstack_consent_candidate import Command
from apps.consent.models import ConsentCategory, ConsentPolicy


class GovStackHarnessContractTests(TestCase):
    def setUp(self):
        with patch.dict("os.environ", {"GOVSTACK_TEST_TARGET": "local"}, clear=False):
            Command().handle(verbosity=0)

    def test_seeded_policy_alias_returns_policy_and_revision(self):
        response = self.client.get("/api/v1/consent/service/policy/1/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIsInstance(payload["policy"], dict)
        self.assertIsInstance(payload["revision"], dict)
        self.assertEqual(ConsentPolicy.objects.get(harness_alias_id=1).harness_alias_id, 1)

    def test_seeded_data_agreement_id_is_the_harness_string(self):
        response = self.client.get("/api/v1/consent/config/data-agreement/1/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["dataAgreement"]["id"], "1")
        self.assertTrue(ConsentCategory.objects.filter(pk=1).exists())

    def test_malformed_data_agreement_ids_return_400(self):
        for path in (
            "/api/v1/consent/config/data-agreement/invalid_id/",
            "/api/v1/consent/config/data-agreement/123%21%40%23/",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 400, path)
            self.assertEqual(response["Content-Type"].split(";")[0], "application/json")

    @override_settings(GOVSTACK_REQUIRE_CONSENT_AUTH=True)
    def test_production_auth_mode_rejects_unauthenticated_harness_gets(self):
        policy = self.client.get("/api/v1/consent/service/policy/1/")
        agreement = self.client.get("/api/v1/consent/config/data-agreement/1/")
        self.assertEqual(policy.status_code, 401)
        self.assertEqual(agreement.status_code, 401)
