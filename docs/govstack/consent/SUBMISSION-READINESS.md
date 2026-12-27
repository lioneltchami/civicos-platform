# Consent submission readiness

**Date:** 2026-12-27  
**Building Block:** Consent  
**CivicOS branch target:** Consent submission package  
**Decision:** ready for an authorised human to complete the remaining portal
and official-repository steps. This document is not a submission, receipt, or
certification.

## Spec version targeted, and why

| Layer | Version | Evidence |
|---|---|---|
| Testing platform label | `23Q4.1` | `https://api.testing.govstack.global/compliance/list` lists every Consent row, including CivicOS (`2026-07-16`) and Streamline Pulse (`2026-09-01`), as `bb-consent` / `23Q4.1`. No Consent row uses `1.3.0`. |
| Published specification | `1.3.0` (December 2025) | [specs.govstack.global/consent](https://specs.govstack.global/consent) and `bb-consent` `main` commit `7af4b62` (`GITBOOK-85: 1.3 Release`). |
| API / harness contract | OpenAPI `1.1.0-rc1`, 32 paths, 42 operations | Current `bb-consent` `main` OpenAPI SHA-256 `5d35ed438e60293046522cb69229133ddb0bf23fccafec4d1e9fcf11e0b542cf`. Same paths, operations, and schemas as tag `v23Q4`; `main` only comments out the OpenAPI `security` blocks. |
| Not targeted | Git tag `1.1.0-rc1` | That tag still uses `/agreement/`, `/consentrecord/`, and tracker APIs. The live harness and current OpenAPI use `/data-agreement/` and `/consent-record/`. |

Spec 1.3.0 is a narrative / terminology / requirements release. Its own
service-API chapter still points at the v23Q4 OpenAPI. CivicOS implements
that 32/42 camelCase surface. Aligning to the obsolete `1.1.0-rc1` tag would
break the current harness.

## What is done

- All 32 official paths / 42 operations are mounted in
  `apps/consent/govstack_urls.py` and implemented in
  `apps/consent/govstack_views.py`.
- Response field names used by the harness and OpenAPI are camelCase
  (`industrySector`, `dataRetentionPeriodDays`, `optIn`, string
  `dataAgreement.id`).
- Malformed harness IDs return HTTP 400 with a JSON body.
- Local candidate adapter, seed fixture, and evaluator README live in
  `examples/civicos-consent/`.
- Public submission URLs are `https://civicosbb.ca` and
  `https://api.civicosbb.ca`.
- Identity / Information Mediator transport remains a fail-closed stub
  because the official Consent Gherkin suite never calls those BBs. See
  `apps/consent/integration_boundary.py`.

## Evidence

| Item | Location |
|---|---|
| Focused Consent tests | `apps/consent` plus `tests/govstack` Consent modules |
| Candidate package | `examples/civicos-consent/` |
| Harness runner | `scripts/run_consent_official_harness.sh` |
| Release-candidate procedure | `docs/govstack/consent/RELEASE-CANDIDATE.md` |
| Form checklist | `CONSENT-SUBMISSION-CHECKLIST.md` |
| This run's harness archive | `docs/govstack/testing/runs/consent-2026-12-27-pinned-7af4b62/` |
| 2026-12-27 harness result | 2 features, 4 scenarios, 16 steps passed against `bb-consent@7af4b62` |

A local harness pass is evidence that the candidate answered the official
suite. It is not an API Compliance result on testing.govstack.global.

## Production host is not the harness target

Unauthenticated probes on 2026-12-27:

- `https://api.civicosbb.ca/config/data-agreement/1/` → 404 (no root adaptor)
- `https://api.civicosbb.ca/api/v1/consent/config/data-agreement/1/` → 401
- `https://api.civicosbb.ca/api/v1/consent/service/policy/1/` → 404

Use the candidate adaptor for API testing. Keep production auth enabled.

## Remaining human steps

These need the owner's accounts, signatures, or infrastructure. This agent
cannot complete them.

1. **GovStack testing account.** Sign in at
   `https://testing.govstack.global/requirements/form`. Confirm whether the
   existing CivicOS Consent `23Q4.1` listing from 2026-07-16 should be
   completed or replaced. Do not create a duplicate without checking.
2. **Form fields.** Use `CONSENT-SUBMISSION-CHECKLIST.md`: website
   `https://civicosbb.ca`, docs `https://civicosbb.ca/docs/consent`, logo
   `civicos-site/public/civicos-mark-square.png`.
3. **Self-assessment.** Complete requirement-specification answers against
   Consent 1.3.0 functional requirements, labelled as testing-platform
   `23Q4.1` if the form still offers only that BB version.
4. **Staging rehearsal.** Deploy a non-production candidate on the owner's
   VPS with synthetic data, the adaptor, harness seed, and
   `GOVSTACK_REQUIRE_CONSENT_AUTH=False` only on that candidate. Do not point
   the official suite at production.
5. **Release identity.** After merge, tag and publish an image using
   `docs/govstack/consent/RELEASE-CANDIDATE.md`. Record the tag and digest.
6. **Official bb-consent pull request.** Copy `examples/civicos-consent/`
   into `GovStackWorkingGroup/bb-consent/examples/`, using the published
   image digest. Request maintainer review. This agent has no authority to
   open that pull request.
7. **API compliance upload / wait for CircleCI.** Official results appear on
   the testing site after the candidate workflow runs.
8. **Signatures and approval.** Product, security, and release owners sign
   the readiness record. Only the authorised account holder submits.
9. **Later Building Blocks.** Payments, Scheduler, and File Management stay
   out of this Consent package.

## Access this agent would need to submit

- GovStack testing-site account and permission to edit the CivicOS entry
- GitHub permission to open a pull request on
  `GovStackWorkingGroup/bb-consent`
- SSH or deploy access to the owner's VPS for the staging candidate
- Authority to create the CivicOS git tag and push a container image
- The owner's approval to publish self-assessment answers

None of those accesses were available in this run, and none of the portal
actions were taken.
