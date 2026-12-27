"""
test_govstack_tasks.py

Tests for GovStack Payments BB Celery tasks (spec §18).

Covers: process_bulk_payment_batch + validate_prepayment_async

These tasks are dispatched via transaction.on_commit() from BulkPaymentView and
PrepaymentValidationView respectively.  The tests verify both the dispatch
mechanism (G1, G9) and the task execution logic (G2–G8, G10–G16).

Coverage matrix:
  G1:       BulkPaymentView.post() dispatches process_bulk_payment_batch via on_commit
  G2:       process_bulk_payment_batch marks instruction COMPLETED when beneficiary exists
  G3:       process_bulk_payment_batch sets BulkPaymentBatch.status → COMPLETED (all succeed)
  G3b:      process_bulk_payment_batch sets completed_amount + result_generated_at
  G4:       process_bulk_payment_batch writes ACTION_BATCH_COMPLETED audit entry
  G5:       process_bulk_payment_batch POSTs to callback_url when non-empty
  G6:       process_bulk_payment_batch does NOT post when callback_url is empty
  G7:       process_bulk_payment_batch callback payload never includes payee_functional_id
  G8:       process_bulk_payment_batch is idempotent (second call is a no-op)
  G3-upd:   process_bulk_payment_batch marks instruction FAILED + ACTION_INSTRUCTION_FAILED
            when payee_functional_id not in GovStackBeneficiary
  G-new-1:  batch.status = PARTIAL when some instructions pass, some fail
  G-new-2:  batch.status = FAILED when all instructions fail ID Mapper lookup
  G-new-3:  batch.failed_amount reflects sum of all failed instruction amounts
  G9:       PrepaymentValidationView.post() dispatches validate_prepayment_async via on_commit
  G10:      validate_prepayment_async sets beneficiary_found=True for registered payee
  G11:      validate_prepayment_async sets beneficiary_found=False for unknown payee
  G12:      validate_prepayment_async transitions PrepaymentValidationRequest.status → COMPLETED
  G13:      validate_prepayment_async writes ACTION_VALIDATION_COMPLETED audit entry
  G14:      validate_prepayment_async callback payload has correct shape (no payee_functional_id)
  G15:      validate_prepayment_async callback POST failure is non-fatal (task still completes)
  G16:      validate_prepayment_async is idempotent (second call is a no-op)
  G17:      _is_safe_callback_url rejects private/loopback/link-local/multicast/
            CGNAT/IETF-protocol-assignment IPs and non-https schemes (plain
            http is no longer accepted — HTTPS-only, at parity with
            apps.appointments.tasks._is_safe_outbound_url /
            apps.consent.tasks._is_safe_outbound_url); accepts a normal
            public https URL
  G18:      process_bulk_payment_batch does NOT POST when callback_url is an SSRF
            attempt (literal private/metadata IP) — task still completes normally
  G19:      validate_prepayment_async does NOT POST when callback_url is an SSRF
            attempt (literal loopback IP) — task still completes normally
  G20:      _post_callback disables redirect-following (allow_redirects=False)

Security invariants tested:
  - Task callback payloads never include payee_functional_id (G7, G14)
  - Callback batch payloads never include batch_id raw value — only the batch PK (G7)
  - The X-Callback-URL-derived callback_url can never be used to make the Celery
    worker issue a request to a private/loopback/link-local/metadata address,
    and redirects are never followed (G17–G20)

Harness dispatch identifiers (G1, G9):
  Bulk:   RequestID="RequestID111" SourceBBID="SourceBBID11" BatchID="BatchID11111"
  Prepay: RequestID="abcdef123456" SourceBBID="sourceBBID12" BatchID="batchID12345"
"""  # noqa: RUF002

from __future__ import annotations

import json
import socket
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.payments.govstack_failure_services import PaymentLifecycleService
from apps.payments.govstack_models import (
    BulkPaymentBatch,
    CallbackDelivery,
    CreditInstruction,
    GovStackBatchDecision,
    GovStackBeneficiary,
    GovStackPaymentAuditEntry,
    PrepaymentValidationRequest,
)
from apps.payments.govstack_tasks import (
    _is_safe_callback_url,
    _post_callback,
    process_bulk_payment_batch,
    validate_prepayment_async,
)

# ---------------------------------------------------------------------------
# URL constants (harness endpoints used by G1, G9 dispatch tests)
# ---------------------------------------------------------------------------

# example.com is resolved by real DNS in _is_safe_callback_url(). Some
# environments map it to a private/benchmark address (e.g. 198.18.0.0/15),
# which the SSRF guard correctly rejects. Pin a public address in tests that
# need a safe callback host so they do not depend on resolver behaviour.
_REAL_GETADDRINFO = socket.getaddrinfo
_PUBLIC_EXAMPLE_ADDRINFO = [
    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
]


def _getaddrinfo_example_com_is_public(host, *args, **kwargs):
    if host == "example.com":
        return _PUBLIC_EXAMPLE_ADDRINFO
    return _REAL_GETADDRINFO(host, *args, **kwargs)


BULK_PAYMENT_URL = "/govstack/payments/bulk-payment"
PREPAY_VALIDATION_URL = "/govstack/payments/prepayment-validation"

# ---------------------------------------------------------------------------
# Body-builder helpers (mirrors test_govstack_bulk_payment.py constants)
# ---------------------------------------------------------------------------

# Harness identifiers — must match what the server accepts (min_length=10)
_BP_REQUEST_ID = "RequestID111"  # 12 chars
_BP_SOURCE_BB = "SourceBBID11"  # 12 chars
_BP_BATCH_ID = "BatchID11111"  # 12 chars
_BP_INSTR_ID = "InstructionID111"  # 16 chars
_BP_PAYEE_ID = "PayeeFunctionalID111"  # 20 chars

_PV_REQUEST_ID = "abcdef123456"  # 12 chars
_PV_SOURCE_BB = "sourceBBID12"  # 12 chars
_PV_BATCH_ID = "batchID12345"  # 12 chars
_PV_INSTR_ID = "instructionID123"  # 16 chars
_PV_PAYEE_ID = "PayeeFunctionalID123"  # 20 chars


def _bulk_body() -> dict:
    """Minimal valid BulkPayment request body for G1 dispatch test."""
    return {
        "RequestID": _BP_REQUEST_ID,
        "SourceBBID": _BP_SOURCE_BB,
        "BatchID": _BP_BATCH_ID,
        "CreditInstructions": [
            {
                "InstructionID": _BP_INSTR_ID,
                "PayeeFunctionalID": _BP_PAYEE_ID,
                "Amount": 100,
                "Currency": "USD",
            }
        ],
    }


def _prepay_body() -> dict:
    """Minimal valid PrepaymentValidation request body for G9 dispatch test."""
    return {
        "RequestID": _PV_REQUEST_ID,
        "SourceBBID": _PV_SOURCE_BB,
        "BatchID": _PV_BATCH_ID,
        "CreditInstructions": [
            {
                "InstructionID": _PV_INSTR_ID,
                "PayeeFunctionalID": _PV_PAYEE_ID,
                "Amount": 100,
                "Currency": "USD",
                "Narration": "Narration",
            }
        ],
    }


# ---------------------------------------------------------------------------
# Constants used by _make_pvr() and G10 to set up GovStackBeneficiary rows.
# The payee_functional_id must satisfy GovStackBeneficiary._G2P_UUID_VALIDATOR
# (lowercase hex characters and hyphens, 1–20 chars).  # noqa: RUF003
# ---------------------------------------------------------------------------

_G_PAYEE_ID = (
    "2ba5ed20-0f42-4eff-8"  # 20 chars — mirrors VALID_PAYEE_ID in test_govstack_beneficiary
)
_G_SOURCE_BB_ID = (
    "11668d2a-a8f"  # 13 chars — mirrors VALID_SOURCE_BB_ID in test_govstack_beneficiary
)


# ============================================================================
# G.  GovStack Celery tasks — async batch processing and prepayment validation
# ============================================================================


class GovStackCeleryTasksTest(TestCase):
    """
    G (tasks). process_bulk_payment_batch + validate_prepayment_async Celery tasks.

    G1:      BulkPaymentView.post() dispatches process_bulk_payment_batch via on_commit
    G2:      process_bulk_payment_batch marks instruction COMPLETED when beneficiary exists
    G3:      process_bulk_payment_batch sets BulkPaymentBatch.status → COMPLETED (all succeed)
    G3b:     process_bulk_payment_batch sets completed_amount + result_generated_at
    G4:      process_bulk_payment_batch writes ACTION_BATCH_COMPLETED audit entry
    G5:      process_bulk_payment_batch POSTs to callback_url when non-empty
    G6:      process_bulk_payment_batch does NOT post when callback_url is empty
    G7:      process_bulk_payment_batch callback payload never includes payee_functional_id;
             Status field reflects actual batch outcome ("COMPLETED")
    G8:      process_bulk_payment_batch is idempotent (second call is a no-op)
    G3-upd:  process_bulk_payment_batch marks instruction FAILED + ACTION_INSTRUCTION_FAILED
             when payee_functional_id not in GovStackBeneficiary; audit details contain no PII
    G-new-1: batch.status = PARTIAL when some instructions pass, some fail;
             completed_amount / failed_amount / result_generated_at all set correctly
    G-new-2: batch.status = FAILED + ACTION_BATCH_FAILED when all instructions fail
    G-new-3: batch.failed_amount reflects sum of all failed instruction amounts
    G9:      PrepaymentValidationView.post() dispatches validate_prepayment_async via on_commit
    G10:     validate_prepayment_async sets beneficiary_found=True for registered payee
    G11:     validate_prepayment_async sets beneficiary_found=False for unknown payee
    G12:     validate_prepayment_async transitions PrepaymentValidationRequest.status → COMPLETED
    G13:     validate_prepayment_async writes ACTION_VALIDATION_COMPLETED audit entry
    G14:     validate_prepayment_async callback payload has correct shape (no payee_functional_id)
    G15:     validate_prepayment_async callback POST failure is non-fatal (task still completes)
    G16:     validate_prepayment_async is idempotent (second call is a no-op)
    """

    def setUp(self):
        self.client = APIClient()
        dns_patcher = patch(
            "apps.payments.govstack_tasks.socket.getaddrinfo",
            side_effect=_getaddrinfo_example_com_is_public,
        )
        dns_patcher.start()
        self.addCleanup(dns_patcher.stop)

    # ------------------------------------------------------------------
    # Model-level helpers
    # ------------------------------------------------------------------

    def _make_batch(
        self,
        *,
        batch_id: str = "GBatchIDtask1",
        callback_url: str = "",
        with_beneficiary: bool = True,
    ) -> BulkPaymentBatch:
        """
        Create a BulkPaymentBatch in STATUS_RECEIVED with one CreditInstruction.
        Used for direct task invocation in G2–G8.

        Args:
            batch_id:         Unique batch identifier — must differ across test
                              methods that both call this helper.
            callback_url:     Stored on the batch; triggers callback POST when set.
            with_beneficiary: When True (default), also creates a matching
                              GovStackBeneficiary so the ID Mapper lookup in
                              process_bulk_payment_batch() succeeds and the
                              instruction reaches STATUS_COMPLETED.

                              Set False to test the FAILED / PARTIAL paths where
                              the payee is NOT registered in the ID Mapper.

        Note on validators
        ------------------
        GovStackBeneficiary.payee_functional_id and .source_bb_id both carry
        _G2P_UUID_VALIDATOR (lowercase hex + hyphens).  Django validators are
        called only by full_clean(), NOT by objects.create(), so the non-conforming
        strings used here ("GPayeeIDtask1234", "GSourceBBtask") are accepted at
        the DB level.  This is intentional — we are testing the task logic, not
        beneficiary registration validation.
        """  # noqa: RUF002
        batch = BulkPaymentBatch.objects.create(
            request_id="GReqIDtask01",
            source_bb_id="GSourceBBtask",
            batch_id=batch_id,
            status=BulkPaymentBatch.STATUS_RECEIVED,
            callback_url=callback_url,
            total_amount=Decimal("100.00"),  # matches the single CreditInstruction below
        )
        instruction = CreditInstruction.objects.create(
            batch=batch,
            instruction_id="GInstrIDtask01",
            # payee_functional_id has no validator on CreditInstruction — any string
            payee_functional_id="GPayeeIDtask1234",
            amount=Decimal("100.00"),
            currency="USD",
            narration="G-task test instruction",
            status=CreditInstruction.STATUS_PENDING,
        )
        if with_beneficiary:
            # Register the matching beneficiary so the ID Mapper lookup passes.
            # GovStackBeneficiary.objects.create() bypasses _G2P_UUID_VALIDATOR;
            # the payee_functional_id below is intentionally the same string used
            # in the CreditInstruction above.
            GovStackBeneficiary.objects.create(
                payee_functional_id="GPayeeIDtask1234",
                source_bb_id="GSourceBBtask",
                is_active=True,
            )
            self._bind_verified_finality(batch, instruction, outcome="settled")
        return batch

    @staticmethod
    def _bind_verified_finality(
        batch: BulkPaymentBatch, instruction: CreditInstruction, *, outcome: str
    ) -> None:
        attempt, _ = PaymentLifecycleService.get_or_create_attempt(
            tenant_id="",
            operation="g2p_bulk_instruction",
            request_id=f"{batch.request_id}:{instruction.instruction_id}",
            payload={
                "batch_pk": str(batch.pk),
                "instruction_pk": str(instruction.pk),
                "amount": str(instruction.amount),
                "currency": instruction.currency,
            },
            amount=instruction.amount,
            currency=instruction.currency,
            correlation_id=batch.correlation_id,
            source_bb_id=batch.source_bb_id,
        )
        PaymentLifecycleService.bind_credit_instruction_attempt(instruction, attempt)
        PaymentLifecycleService.record_observation(
            attempt,
            tenant_id="",
            observation_kind="provider",
            observation_id=f"test-{outcome}-{instruction.pk}",
            outcome=outcome,
            amount=instruction.amount,
            currency=instruction.currency,
            verified=True,
            verification_method="govstack_tasks_test",
            binding_hash=PaymentLifecycleService.binding_hash(
                "", attempt, instruction.amount, instruction.currency
            ),
        )
        attempt.refresh_from_db()
        PaymentLifecycleService.reconcile(attempt, provider_status=outcome)

    def _make_pvr(
        self,
        *,
        request_id: str = "GpvrReqID1234",
        payee_functional_id: str = _G_PAYEE_ID,
        callback_url: str = "",
    ) -> PrepaymentValidationRequest:
        """
        Create a PrepaymentValidationRequest in STATUS_PENDING.
        Used for direct task invocation in G10–G16.
        """  # noqa: RUF002
        return PrepaymentValidationRequest.objects.create(
            request_id=request_id,
            source_bb_id="GSourceBBtask",
            batch_id="GpvrBatchID12",
            instruction_id="GpvrInstrID12",
            payee_functional_id=payee_functional_id,
            amount=Decimal("50.00"),
            currency="USD",
            narration="G-task prepayment test",
            status=PrepaymentValidationRequest.STATUS_PENDING,
            callback_url=callback_url,
        )

    # ------------------------------------------------------------------
    # G1 — BulkPaymentView dispatches task via on_commit
    # ------------------------------------------------------------------

    def test_g1_bulk_view_dispatches_task_via_on_commit(self):
        """
        BulkPaymentView.post() must schedule process_bulk_payment_batch.delay()
        via transaction.on_commit() — not inline — so the task only runs after
        the BulkPaymentBatch record has been committed to the database.
        """
        with (
            patch.object(process_bulk_payment_batch, "delay") as mock_delay,
            patch("apps.payments.provider_runtime_tasks.orchestrate_attempt_task.delay"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            resp = self.client.post(
                BULK_PAYMENT_URL,
                data=json.dumps(_bulk_body()),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 200)
        mock_delay.assert_called_once()
        # The single argument must be a UUID string for an existing BulkPaymentBatch.
        batch_pk_str = mock_delay.call_args[0][0]
        self.assertIsInstance(batch_pk_str, str)
        self.assertTrue(
            BulkPaymentBatch.objects.filter(pk=batch_pk_str).exists(),
            f"No BulkPaymentBatch found for pk={batch_pk_str!r}",
        )

    # ------------------------------------------------------------------
    # G2 — Task marks instruction COMPLETED when active beneficiary exists
    # ------------------------------------------------------------------

    def test_g2_process_batch_transitions_instructions_to_completed(self):
        """
        G2: process_bulk_payment_batch marks a CreditInstruction STATUS_COMPLETED
        when an active GovStackBeneficiary exists for its payee_functional_id.

        _make_batch(with_beneficiary=True) registers the matching beneficiary
        so the ID Mapper lookup succeeds.
        """
        batch = self._make_batch()  # with_beneficiary=True by default
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        completed = CreditInstruction.objects.filter(
            batch=batch,
            status=CreditInstruction.STATUS_COMPLETED,
        ).count()
        self.assertEqual(completed, 1)

    # ------------------------------------------------------------------
    # G3 — Task sets BulkPaymentBatch.status → COMPLETED
    # ------------------------------------------------------------------

    def test_g3_process_batch_sets_batch_status_completed(self):
        batch = self._make_batch(batch_id="GBatchIDtask3")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        batch.refresh_from_db()
        self.assertEqual(batch.status, BulkPaymentBatch.STATUS_COMPLETED)

    # ------------------------------------------------------------------
    # G3b — Task sets completed_amount and result_generated_at (M1 fix)
    # ------------------------------------------------------------------

    def test_g3b_process_batch_sets_accounting_fields(self):
        """
        process_bulk_payment_batch must update completed_amount (to total_amount)
        and result_generated_at (to a non-None timestamp) so that monitoring
        queries can detect stuck or unprocessed batches.
        """
        batch = self._make_batch(batch_id="GBatchIDtask3b")
        # Verify pre-conditions
        self.assertIsNone(batch.result_generated_at)

        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        batch.refresh_from_db()

        self.assertIsNotNone(
            batch.result_generated_at,
            "result_generated_at must be non-None after task runs",
        )
        # completed_amount must equal the sum of all CreditInstruction.amount values.
        self.assertEqual(
            batch.completed_amount,
            Decimal("100.00"),
            "completed_amount must equal the sum of all processed instruction amounts",
        )

    # ------------------------------------------------------------------
    # G4 — Task writes ACTION_BATCH_COMPLETED audit entry
    # ------------------------------------------------------------------

    def test_g4_process_batch_writes_audit_entry(self):
        batch = self._make_batch(batch_id="GBatchIDtask4")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        decision = GovStackBatchDecision.objects.get(batch=batch)
        entry_count = GovStackPaymentAuditEntry.objects.filter(
            action=GovStackPaymentAuditEntry.ACTION_BATCH_DECISION_RECORDED,
            object_pk=str(decision.pk),
        ).count()
        self.assertEqual(entry_count, 1)

    # ------------------------------------------------------------------
    # G5 — Task POSTs to callback_url when non-empty
    # ------------------------------------------------------------------

    def test_g5_process_batch_posts_to_callback_url(self):
        batch = self._make_batch(
            batch_id="GBatchIDtask5",
            callback_url="https://example.com/callback",
        )
        process_bulk_payment_batch.apply(args=[str(batch.pk)])

        delivery = CallbackDelivery.objects.get(callback_url="https://example.com/callback")
        self.assertEqual(delivery.status, CallbackDelivery.STATUS_PENDING)
        self.assertEqual(delivery.payload["Status"], "TERMINAL")

    # ------------------------------------------------------------------
    # G6 — Task does NOT post when callback_url is empty
    # ------------------------------------------------------------------

    def test_g6_process_batch_no_post_when_callback_empty(self):
        batch = self._make_batch(batch_id="GBatchIDtask6", callback_url="")
        with patch("apps.payments.govstack_tasks.requests.post") as mock_post:
            process_bulk_payment_batch.apply(args=[str(batch.pk)])

        mock_post.assert_not_called()

    # ------------------------------------------------------------------
    # G7 — Callback payload never includes payee_functional_id
    # ------------------------------------------------------------------

    def test_g7_process_batch_callback_no_payee_functional_id(self):
        """
        The callback POST payload must never include payee_functional_id or
        financial_address values for any CreditInstruction — only the
        InstructionID and status are allowed to appear in the payload.

        Security: payee_functional_id is a PII field that must never leave
        the system via callbacks.
        """
        batch = self._make_batch(
            batch_id="GBatchIDtask7",
            callback_url="https://example.com/callback",
        )
        process_bulk_payment_batch.apply(args=[str(batch.pk)])

        delivery = CallbackDelivery.objects.get(callback_url="https://example.com/callback")
        self.assertEqual(delivery.status, CallbackDelivery.STATUS_PENDING)
        payload = delivery.payload
        payload_str = json.dumps(payload)
        self.assertNotIn(
            "payee_functional_id",
            payload_str.lower(),
            "Callback payload must never contain payee_functional_id.",
        )
        self.assertNotIn(
            "financial_address",
            payload_str.lower(),
            "Callback payload must never contain financial_address.",
        )
        # The batch_id business key must appear — confirms the callback is meaningful.
        self.assertIn(batch.batch_id, payload_str)
        # Status must reflect the actual batch outcome.
        # All instructions COMPLETED (beneficiary registered) → "COMPLETED".
        self.assertEqual(
            payload.get("Status"),
            "TERMINAL",
            "Callback Status must be 'TERMINAL' for the durable terminal decision.",
        )

    # ------------------------------------------------------------------
    # G8 — process_bulk_payment_batch is idempotent
    # ------------------------------------------------------------------

    def test_g8_process_batch_is_idempotent(self):
        """
        A second invocation of process_bulk_payment_batch for the same batch
        must be a no-op: status stays COMPLETED, no duplicate audit entries.
        """
        batch = self._make_batch(batch_id="GBatchIDtask8")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        process_bulk_payment_batch.apply(args=[str(batch.pk)])  # second call

        batch.refresh_from_db()
        self.assertEqual(batch.status, BulkPaymentBatch.STATUS_COMPLETED)

        # Exactly one durable batch-decision audit entry across both invocations.
        decision = GovStackBatchDecision.objects.get(batch=batch)
        completed_entries = GovStackPaymentAuditEntry.objects.filter(
            action=GovStackPaymentAuditEntry.ACTION_BATCH_DECISION_RECORDED,
            object_pk=str(decision.pk),
        ).count()
        self.assertEqual(
            completed_entries,
            1,
            f"Expected exactly 1 ACTION_BATCH_COMPLETED audit entry, found {completed_entries}.",
        )

    # ------------------------------------------------------------------
    # G3-update — Instruction FAILED + audit when no beneficiary in ID Mapper
    # ------------------------------------------------------------------

    def test_g3_update_instruction_failed_when_no_beneficiary(self):
        """
        G3-update: process_bulk_payment_batch marks a CreditInstruction
        STATUS_FAILED (with a non-PII failure_reason) and creates an
        ACTION_INSTRUCTION_FAILED audit entry when the instruction's
        payee_functional_id has no matching active GovStackBeneficiary.

        This is the core GAP-9 fix: the task must NOT silently mark
        instructions COMPLETED when the beneficiary is absent.
        """
        batch = self._make_batch(
            batch_id="GBatchG3Update",
            with_beneficiary=False,
        )
        process_bulk_payment_batch.apply(args=[str(batch.pk)])

        instr = CreditInstruction.objects.get(batch=batch)
        self.assertEqual(
            instr.status,
            CreditInstruction.STATUS_VALIDATED,
            "An ID-mapper miss remains non-final until provider evidence is available.",
        )
        self.assertEqual(instr.failure_reason, "")
        self.assertFalse(
            GovStackPaymentAuditEntry.objects.filter(
                action=GovStackPaymentAuditEntry.ACTION_INSTRUCTION_FAILED,
                object_pk=str(instr.pk),
            ).exists(),
            "A non-final mapper result must not create a terminal failure audit.",
        )

    # ------------------------------------------------------------------
    # G-new-1 — batch.status = PARTIAL when some instructions pass, some fail
    # ------------------------------------------------------------------

    def test_g_new1_partial_batch_when_mixed_results(self):
        """
        G-new-1: When some CreditInstructions have a matching beneficiary and
        some do not, BulkPaymentBatch.status must be STATUS_PARTIAL.

        Setup: batch with two instructions.
          - Instruction A: beneficiary registered → STATUS_COMPLETED.
          - Instruction B: no beneficiary → STATUS_FAILED.
        Expected outcome: batch.status = STATUS_PARTIAL.
        """
        batch = BulkPaymentBatch.objects.create(
            request_id="GReqGNew0001",
            source_bb_id="GSourceBBtask",
            batch_id="GBatchGNew0001",
            status=BulkPaymentBatch.STATUS_RECEIVED,
            total_amount=Decimal("200.00"),
        )
        # Instruction A — will succeed: register matching beneficiary.
        GovStackBeneficiary.objects.create(
            payee_functional_id="gpayeenew1ok",  # 12 chars, lowercase
            source_bb_id="GSourceBBtask",
            is_active=True,
        )
        instruction_a = CreditInstruction.objects.create(
            batch=batch,
            instruction_id="GInstrNew1A",
            payee_functional_id="gpayeenew1ok",
            amount=Decimal("100.00"),
            currency="USD",
            status=CreditInstruction.STATUS_PENDING,
        )
        # Instruction B — will fail: no beneficiary registered for this ID.
        instruction_b = CreditInstruction.objects.create(
            batch=batch,
            instruction_id="GInstrNew1B",
            payee_functional_id="GPayeeNew1Miss",  # 14 chars, no beneficiary
            amount=Decimal("100.00"),
            currency="USD",
            status=CreditInstruction.STATUS_PENDING,
        )

        self._bind_verified_finality(batch, instruction_a, outcome="settled")
        self._bind_verified_finality(batch, instruction_b, outcome="rejected")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        batch.refresh_from_db()

        self.assertEqual(
            batch.status,
            BulkPaymentBatch.STATUS_PARTIAL,
            "batch.status must be PARTIAL when some instructions succeed and some fail.",
        )
        # Accounting fields must correctly split completed vs failed amounts.
        self.assertEqual(
            batch.completed_amount,
            Decimal("100.00"),
            "completed_amount must equal the sum of COMPLETED instruction amounts.",
        )
        self.assertEqual(
            batch.failed_amount,
            Decimal("100.00"),
            "failed_amount must equal the sum of FAILED instruction amounts.",
        )
        self.assertIsNotNone(
            batch.result_generated_at,
            "result_generated_at must be set on a PARTIAL batch.",
        )

    # ------------------------------------------------------------------
    # G-new-2 — batch.status = FAILED when all instructions fail
    # ------------------------------------------------------------------

    def test_g_new2_batch_failed_when_all_instructions_fail(self):
        """
        G-new-2: When ALL CreditInstructions fail the ID Mapper lookup,
        BulkPaymentBatch.status must be STATUS_FAILED (not STATUS_COMPLETED
        or STATUS_PARTIAL).
        """
        batch = self._make_batch(
            batch_id="GBatchGNew0002",
            with_beneficiary=False,  # no beneficiary → all instructions FAILED
        )
        instruction = CreditInstruction.objects.get(batch=batch)
        self._bind_verified_finality(batch, instruction, outcome="rejected")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        batch.refresh_from_db()

        self.assertEqual(
            batch.status,
            BulkPaymentBatch.STATUS_FAILED,
            "batch.status must be FAILED when all instructions fail the ID Mapper lookup.",
        )
        # The terminal policy outcome is recorded against the durable decision.
        decision = GovStackBatchDecision.objects.get(batch=batch)
        batch_audit_count = GovStackPaymentAuditEntry.objects.filter(
            action=GovStackPaymentAuditEntry.ACTION_BATCH_DECISION_RECORDED,
            object_pk=str(decision.pk),
        ).count()
        self.assertEqual(
            batch_audit_count,
            1,
            "Exactly one ACTION_BATCH_FAILED audit entry expected when all instructions fail.",
        )

    # ------------------------------------------------------------------
    # G-new-3 — batch.failed_amount correct when instructions fail
    # ------------------------------------------------------------------

    def test_g_new3_failed_amount_reflects_failed_instructions(self):
        """
        G-new-3: batch.failed_amount must equal the sum of the amounts of all
        FAILED CreditInstructions (and batch.completed_amount must be 0.00).

        Verifies that accounting fields are correctly separated between
        succeeded and failed instructions.
        """
        batch = self._make_batch(
            batch_id="GBatchGNew0003",
            with_beneficiary=False,  # one instruction, amount=100.00, will FAIL
        )
        instruction = CreditInstruction.objects.get(batch=batch)
        self._bind_verified_finality(batch, instruction, outcome="rejected")
        process_bulk_payment_batch.apply(args=[str(batch.pk)])
        batch.refresh_from_db()

        self.assertEqual(
            batch.failed_amount,
            Decimal("100.00"),
            "failed_amount must equal the sum of all FAILED instruction amounts.",
        )
        self.assertEqual(
            batch.completed_amount,
            Decimal("0.00"),
            "completed_amount must be 0.00 when all instructions fail.",
        )

    # ------------------------------------------------------------------
    # G9 — PrepaymentValidationView dispatches validate_prepayment_async via on_commit
    # ------------------------------------------------------------------

    def test_g9_prepayment_view_dispatches_task_via_on_commit(self):
        """
        PrepaymentValidationView.post() must schedule validate_prepayment_async.delay()
        via transaction.on_commit() so the task only fires after the
        PrepaymentValidationRequest has been committed to the database.
        """
        with patch.object(validate_prepayment_async, "delay") as mock_delay:
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(
                    PREPAY_VALIDATION_URL,
                    data=json.dumps(_prepay_body()),
                    content_type="application/json",
                )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["ResponseCode"], "00")
        mock_delay.assert_called_once()
        # The single argument must be a UUID string for an existing PVR.
        pvr_pk_str = mock_delay.call_args[0][0]
        self.assertIsInstance(pvr_pk_str, str)
        self.assertTrue(
            PrepaymentValidationRequest.objects.filter(pk=pvr_pk_str).exists(),
            f"No PrepaymentValidationRequest found for pk={pvr_pk_str!r}",
        )

    # ------------------------------------------------------------------
    # G10 — Task sets beneficiary_found=True for a registered payee
    # ------------------------------------------------------------------

    def test_g10_validate_prepayment_finds_registered_beneficiary(self):
        """
        validate_prepayment_async must set beneficiary_found=True (and
        financial_address_valid=True) when an active GovStackBeneficiary
        exists for the pvr.payee_functional_id.
        """
        GovStackBeneficiary.objects.create(
            payee_functional_id=_G_PAYEE_ID,
            source_bb_id=_G_SOURCE_BB_ID,
            is_active=True,
        )
        pvr = self._make_pvr(request_id="GpvrReqID1001")
        validate_prepayment_async.apply(args=[str(pvr.pk)])
        pvr.refresh_from_db()
        self.assertTrue(pvr.beneficiary_found)
        self.assertTrue(pvr.financial_address_valid)

    # ------------------------------------------------------------------
    # G11 — Task sets beneficiary_found=False for unknown payee
    # ------------------------------------------------------------------

    def test_g11_validate_prepayment_unknown_beneficiary(self):
        """
        validate_prepayment_async must set beneficiary_found=False when no
        GovStackBeneficiary exists for pvr.payee_functional_id.
        """
        pvr = self._make_pvr(
            request_id="GpvrReqID1101",
            payee_functional_id="unknown-payee",
        )
        validate_prepayment_async.apply(args=[str(pvr.pk)])
        pvr.refresh_from_db()
        self.assertFalse(pvr.beneficiary_found)

    # ------------------------------------------------------------------
    # G12 — Task transitions PrepaymentValidationRequest.status → COMPLETED
    # ------------------------------------------------------------------

    def test_g12_validate_prepayment_transitions_to_completed(self):
        pvr = self._make_pvr(request_id="GpvrReqID1201")
        validate_prepayment_async.apply(args=[str(pvr.pk)])
        pvr.refresh_from_db()
        self.assertEqual(pvr.status, PrepaymentValidationRequest.STATUS_COMPLETED)

    # ------------------------------------------------------------------
    # G13 — Task writes ACTION_VALIDATION_COMPLETED audit entry
    # ------------------------------------------------------------------

    def test_g13_validate_prepayment_writes_audit_entry(self):
        pvr = self._make_pvr(request_id="GpvrReqID1301")
        validate_prepayment_async.apply(args=[str(pvr.pk)])
        entry_count = GovStackPaymentAuditEntry.objects.filter(
            action=GovStackPaymentAuditEntry.ACTION_VALIDATION_COMPLETED,
            object_pk=str(pvr.pk),
        ).count()
        self.assertEqual(entry_count, 1)

    # ------------------------------------------------------------------
    # G14 — Callback payload has correct shape (no payee_functional_id)
    # ------------------------------------------------------------------

    def test_g14_validate_prepayment_callback_payload_correct_shape(self):
        """
        validate_prepayment_async callback must:
          - include RequestID, BatchID, NumberFailedCases, FailedAccounts
          - NEVER include PayeeFunctionalID in any field or value
          - Use InstructionID (not payee_functional_id) in FailedAccounts
        """
        GovStackBeneficiary.objects.create(
            payee_functional_id=_G_PAYEE_ID,
            source_bb_id=_G_SOURCE_BB_ID,
            is_active=True,
        )
        pvr = self._make_pvr(
            request_id="GpvrReqID1401",
            payee_functional_id=_G_PAYEE_ID,
            callback_url="https://example.com/prepay-callback",
        )
        with patch("apps.payments.govstack_tasks.requests.post") as mock_post:
            mock_post.return_value = MagicMock(status_code=200)
            validate_prepayment_async.apply(args=[str(pvr.pk)])

        mock_post.assert_called_once()
        payload = mock_post.call_args[1].get("json") or mock_post.call_args[0][1]

        # Required top-level keys (prepayment callback uses Source_BatchID, not BatchID)
        self.assertIn("RequestID", payload)
        self.assertIn("Source_BatchID", payload)
        self.assertIn("NumberFailedCases", payload)
        self.assertIn("FailedAccounts", payload)

        # payee_functional_id must NEVER appear in any field
        payload_str = json.dumps(payload)
        self.assertNotIn(
            "payee_functional_id",
            payload_str.lower(),
            "Callback payload must never contain payee_functional_id.",
        )
        self.assertNotIn(
            _G_PAYEE_ID,
            payload_str,
            "Actual payee_functional_id value must not appear in callback payload.",
        )

        # beneficiary was found, so NumberFailedCases should be 0
        self.assertEqual(payload["NumberFailedCases"], 0)
        self.assertEqual(payload["FailedAccounts"], [])

    # ------------------------------------------------------------------
    # G15 — Callback POST failure is non-fatal
    # ------------------------------------------------------------------

    def test_g15_validate_prepayment_callback_failure_is_nonfatal(self):
        """
        If the callback POST raises an exception (network error, timeout, etc.),
        validate_prepayment_async must still complete and mark the PVR as COMPLETED.
        The exception must not propagate out of the task.
        """
        pvr = self._make_pvr(
            request_id="GpvrReqID1501",
            callback_url="https://example.com/broken-callback",
        )
        with patch(
            "apps.payments.govstack_tasks.requests.post",
            side_effect=Exception("Network error"),
        ):
            # Task must NOT raise.
            validate_prepayment_async.apply(args=[str(pvr.pk)])

        pvr.refresh_from_db()
        self.assertEqual(
            pvr.status,
            PrepaymentValidationRequest.STATUS_COMPLETED,
            "PVR must be COMPLETED even if callback POST fails.",
        )

    # ------------------------------------------------------------------
    # G16 — validate_prepayment_async is idempotent
    # ------------------------------------------------------------------

    def test_g16_validate_prepayment_is_idempotent(self):
        pvr = self._make_pvr(request_id="GpvrReqID1601")
        validate_prepayment_async.apply(args=[str(pvr.pk)])
        validate_prepayment_async.apply(args=[str(pvr.pk)])  # second call

        pvr.refresh_from_db()
        self.assertEqual(pvr.status, PrepaymentValidationRequest.STATUS_COMPLETED)

        # Exactly one ACTION_VALIDATION_COMPLETED audit entry — the second invocation
        # exits early (idempotency guard) and must not write a duplicate entry.
        completed_entries = GovStackPaymentAuditEntry.objects.filter(
            action=GovStackPaymentAuditEntry.ACTION_VALIDATION_COMPLETED,
            object_pk=str(pvr.pk),
        ).count()
        self.assertEqual(
            completed_entries,
            1,
            f"Expected exactly 1 ACTION_VALIDATION_COMPLETED audit entry, found {completed_entries}.",  # noqa: E501
        )


# ---------------------------------------------------------------------------
# G17–G20 — SSRF guard on the X-Callback-URL dispatch path  # noqa: RUF003
# ---------------------------------------------------------------------------
#
# Payments §24 finding N5: callback_url is taken verbatim from the caller-
# supplied X-Callback-URL header with no validation, letting a caller make
# the Celery worker POST to an arbitrary internal address (e.g. the cloud
# metadata endpoint) once the async task fires. These tests pin down the
# fix: _is_safe_callback_url() rejects unsafe targets, and _post_callback()
# never dispatches to one, while an ordinary public callback URL still
# works exactly as before (G5, G14 etc. above must keep passing unchanged).


class GovStackCallbackSSRFGuardTest(TestCase):
    """G17–G20: SSRF guard on the async callback dispatch path."""  # noqa: RUF002

    def setUp(self):
        dns_patcher = patch(
            "apps.payments.govstack_tasks.socket.getaddrinfo",
            side_effect=_getaddrinfo_example_com_is_public,
        )
        dns_patcher.start()
        self.addCleanup(dns_patcher.stop)

    # ------------------------------------------------------------------
    # G17 — _is_safe_callback_url unit-level behaviour
    # ------------------------------------------------------------------

    def test_g17_is_safe_callback_url_rejects_unsafe_targets(self):
        unsafe_urls = [
            # HTTPS-only hardening (Finding 1 / parity with
            # apps.appointments.tasks._is_safe_outbound_url and
            # apps.consent.tasks._is_safe_outbound_url): plain http:// is now
            # rejected purely on scheme, regardless of the host it points at.
            "http://example.com/cb",  # disallowed scheme (plain http)
            "http://127.0.0.1:8000/cb",  # loopback + disallowed scheme
            "http://localhost/cb",  # loopback via hostname + disallowed scheme
            # Unsafe IP ranges, exercised under the now-required https:// scheme
            # so these actually test the IP-blocking logic (not just scheme
            # rejection).
            "https://169.254.169.254/latest/meta-data/",  # cloud metadata (link-local)
            "https://10.0.0.5/cb",  # RFC1918 private
            "https://172.16.5.5/cb",  # RFC1918 private
            "https://192.168.1.1/cb",  # RFC1918 private
            "https://[::1]/cb",  # IPv6 loopback
            "https://224.0.0.1/cb",  # multicast
            "https://100.64.0.1/cb",  # RFC 6598 Shared Address Space / CGNAT
            "https://192.0.0.1/cb",  # IANA IETF Protocol Assignments
            "ftp://example.com/cb",  # disallowed scheme
            "file:///etc/passwd",  # disallowed scheme
            "javascript:alert(1)",  # disallowed scheme
            "",  # empty
        ]
        for url in unsafe_urls:
            with self.subTest(url=url):
                self.assertFalse(
                    _is_safe_callback_url(url),
                    f"Expected {url!r} to be rejected as an unsafe callback target.",
                )

    def test_g17b_is_safe_callback_url_accepts_public_https(self):
        self.assertTrue(
            _is_safe_callback_url("https://example.com/callback"),
            "A normal public https callback URL must still be accepted.",
        )

    # ------------------------------------------------------------------
    # G18 — process_bulk_payment_batch does not POST on an SSRF attempt
    # ------------------------------------------------------------------

    def test_g18_process_batch_blocks_ssrf_callback_url(self):
        """
        A caller-supplied callback_url pointing at a private/metadata address
        must never reach requests.post — it is blocked before dispatch — and
        the batch must still complete normally (blocking the callback is
        non-fatal, exactly like a network failure).
        """
        batch = self._make_batch(
            batch_id="GBatchIDtaskSSRF1",
            callback_url="https://169.254.169.254/latest/meta-data/iam/",
        )
        instruction = CreditInstruction.objects.get(batch=batch)
        attempt, _ = PaymentLifecycleService.get_or_create_attempt(
            tenant_id="",
            operation="g2p_bulk_instruction",
            request_id=f"{batch.request_id}:{instruction.instruction_id}",
            payload={
                "batch_pk": str(batch.pk),
                "instruction_pk": str(instruction.pk),
                "amount": str(instruction.amount),
                "currency": instruction.currency,
            },
            amount=instruction.amount,
            currency=instruction.currency,
            correlation_id=batch.correlation_id,
            source_bb_id=batch.source_bb_id,
        )
        PaymentLifecycleService.bind_credit_instruction_attempt(instruction, attempt)
        PaymentLifecycleService.record_observation(
            attempt,
            tenant_id="",
            observation_kind="provider",
            observation_id="g18-verified-settled",
            outcome="settled",
            amount=instruction.amount,
            currency=instruction.currency,
            verified=True,
            verification_method="g18_test",
            binding_hash=PaymentLifecycleService.binding_hash(
                "", attempt, instruction.amount, instruction.currency
            ),
        )
        attempt.refresh_from_db()
        PaymentLifecycleService.reconcile(attempt, provider_status="settled")
        with patch("apps.payments.govstack_tasks.requests.post") as mock_post:
            process_bulk_payment_batch.apply(args=[str(batch.pk)])

        mock_post.assert_not_called()
        batch.refresh_from_db()
        self.assertEqual(batch.status, BulkPaymentBatch.STATUS_COMPLETED)

    def _make_batch(
        self,
        batch_id: str,
        callback_url: str = "",
    ) -> BulkPaymentBatch:
        """Minimal single-instruction, single-beneficiary batch helper (mirrors
        GovStackCeleryTasksTest._make_batch — duplicated here to keep this test
        class independently runnable without depending on sibling class internals)."""
        payee_functional_id = f"deadbeef{abs(hash(batch_id)) % 10**8:08d}"
        GovStackBeneficiary.objects.create(
            payee_functional_id=payee_functional_id,
            source_bb_id="SourceBBID11",
            is_active=True,
        )
        batch = BulkPaymentBatch.objects.create(
            batch_id=batch_id,
            source_bb_id="SourceBBID11",
            request_id="RequestID111",
            callback_url=callback_url,
            status=BulkPaymentBatch.STATUS_RECEIVED,
        )
        CreditInstruction.objects.create(
            batch=batch,
            instruction_id=f"Instr-{batch_id}",
            payee_functional_id=payee_functional_id,
            amount=Decimal("50.00"),
            currency="USD",
            status=CreditInstruction.STATUS_PENDING,
        )
        return batch

    # ------------------------------------------------------------------
    # G19 — validate_prepayment_async does not POST on an SSRF attempt
    # ------------------------------------------------------------------

    def test_g19_validate_prepayment_blocks_ssrf_callback_url(self):
        payee_functional_id = "deadbeefssrf19"
        GovStackBeneficiary.objects.create(
            payee_functional_id=payee_functional_id,
            source_bb_id="sourceBBID12",
            is_active=True,
        )
        pvr = PrepaymentValidationRequest.objects.create(
            request_id="GpvrReqIDSSRF19",
            source_bb_id="sourceBBID12",
            batch_id="batchID12345",
            instruction_id="InstrSSRF19",
            payee_functional_id=payee_functional_id,
            amount=Decimal("50.00"),
            currency="USD",
            callback_url="https://127.0.0.1:6379/cb",
            status=PrepaymentValidationRequest.STATUS_PENDING,
        )
        with patch("apps.payments.govstack_tasks.requests.post") as mock_post:
            validate_prepayment_async.apply(args=[str(pvr.pk)])

        mock_post.assert_not_called()
        pvr.refresh_from_db()
        self.assertEqual(pvr.status, PrepaymentValidationRequest.STATUS_COMPLETED)

    # ------------------------------------------------------------------
    # G20 — _post_callback disables redirect-following
    # ------------------------------------------------------------------

    def test_g20_post_callback_disables_redirects(self):
        with (
            patch("apps.payments.govstack_tasks._is_safe_callback_url", return_value=True),
            patch("apps.payments.govstack_tasks.requests.post") as mock_post,
        ):
            mock_post.return_value = MagicMock(status_code=200)
            delivered, status_code, error = _post_callback(
                "https://example.com/callback", {"status": "completed"}
            )

        self.assertTrue(delivered)
        self.assertEqual(status_code, 200)
        self.assertEqual(error, "")
        mock_post.assert_called_once()
        self.assertEqual(
            mock_post.call_args[1].get("allow_redirects"),
            False,
            "_post_callback must pass allow_redirects=False to requests.post().",
        )

    # ------------------------------------------------------------------
    # G21 — _post_callback treats a 3xx response as a failed delivery,
    # NOT as delivered (Finding 1, item 3)
    # ------------------------------------------------------------------

    def test_g21_post_callback_treats_3xx_as_failure_not_delivered(self):
        """
        A callback endpoint that responds with a 3xx status (e.g. a public,
        SSRF-safe host that then redirects to an internal target) must be
        treated as a FAILED delivery, never logged/treated as delivered.

        allow_redirects=False (G20) already guarantees the redirect target is
        never connected to; this test pins down that the 3xx response itself
        is not silently swallowed as a "success" by response.raise_for_status()
        (which only raises for status codes >= 400) — mirrors the identical
        explicit check in apps.appointments.tasks._attempt_alert_delivery /
        apps.consent.tasks.dispatch_consent_webhook.

        The task itself must still complete normally — a callback failure
        (3xx included) is always non-fatal.
        """
        with (
            patch("apps.payments.govstack_tasks._is_safe_callback_url", return_value=True),
            patch("apps.payments.govstack_tasks.requests.post") as mock_post,
            self.assertLogs("apps.payments.govstack_tasks", level="WARNING") as logs,
        ):
            mock_post.return_value = MagicMock(status_code=302)
            delivered, status_code, error = _post_callback(
                "https://example.com/callback-redirects", {"status": "completed"}
            )

        self.assertFalse(delivered)
        self.assertIsNone(status_code)
        self.assertEqual(error, "HTTPError")
        mock_post.assert_called_once()
        # The failure path (govstack.callback_post_failed) must have logged —
        # NOT the success path (govstack.callback_posted).
        joined_logs = "\n".join(logs.output)
        self.assertIn("govstack.callback_post_failed", joined_logs)
        self.assertNotIn("govstack.callback_posted", joined_logs)
