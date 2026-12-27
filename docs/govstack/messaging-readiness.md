# Messaging Building Block readiness

**Date:** 2026-12-27  
**Official source:** [GovStackWorkingGroup/bb-messaging](https://github.com/GovStackWorkingGroup/bb-messaging)  
**Pinned revision:** `b1f705a06c227f3757725b26e565ad6b791560f3` (`main`, 2024-07-16). Branch `23Q4.1` (`a7f3ed07f5e8416dd96a4ed2a57bd5e3b996306d`) carries the same `api/` and `test/openAPI/` files.  
**CivicOS surface before this work:** `apps/notifications` (email/SMS/in-app inbox). No GovStack Messaging paths.

This document is a gap analysis against the official OpenAPI file and the Cucumber suite. It is not a certification or a testing-site submission.

## Local official-suite result

On 2026-12-27 the unmodified suite at `bb-messaging@b1f705a` was run against the local candidate at `http://127.0.0.1:3333`:

- 4 features passed, 0 failed
- 33 scenarios passed, 0 failed
- 243 steps passed, 0 failed

Evidence: [`testing/runs/messaging-2026-12-27-pinned-b1f705a/`](testing/runs/messaging-2026-12-27-pinned-b1f705a/).

## What the official suite actually exercises

The unmodified harness in `test/openAPI/` talks HTTP to `http://localhost:3333/` and sends four features:

| Feature | Endpoint | Method | What the suite checks |
|---|---|---|---|
| `send_email_single.feature` | `/send/email/single` | POST | 200 + JSON `{response, requestUID}`; missing `api_key` or body → 405; GET/PUT/DELETE → 405 + `Allow: POST` |
| `send_email_batch.feature` | `/send/email/batch` | POST | Same success contract; GET/PUT/DELETE → 405 + `Allow: POST` |
| `status_email.feature` | `/status/email` | GET | 200 + JSON counts for the requested status keys; missing `api_key`, `requestUID`, or `status[]` → 405; POST/PUT → 405 + `Allow: GET` |
| `callback_email.feature` | `/callback/email` | POST | 200 + `application/json`; missing `api_key`, `requestUID`, or payload → 405; GET/PUT → 405 + `Allow: POST` |

Harness contract details that differ from the published OpenAPI:

| Topic | OpenAPI (`api/swagger.yaml`) | Cucumber suite / mock |
|---|---|---|
| Auth header | `apiKey` | `api_key` |
| Correlation header | `requestUid` | `requestUID` |
| Success id field | `requestUid` | `requestUID` |
| Send payload | query parameter `body` | JSON request body |
| Status filter | query `status` array | repeated `status[]` |
| Not-sent key | `notSent` | `not sent` and `not_sent` (both appear in features) |
| Invalid input | 405 | 405 (including missing auth/body) |
| Candidate URL | `/v1/...` over HTTPS | `http://localhost:3333/` with no `/v1` prefix |
| Information Mediator | mentioned in the narrative spec | never sent |
| Health wait | n/a | Docker entrypoint curls `API_URL` default `localhost:3333/healthcheck` |

The suite accepts any non-empty `api_key`. It does not validate the key value.

## CivicOS before this work

| Capability | CivicOS today | Suite / spec need | Gap |
|---|---|---|---|
| `POST /send/email/single` | `apps/notifications` sends templated/ad-hoc mail to a CivicOS user | GovStack JSON body, `api_key`, `requestUID` | Missing endpoint |
| `POST /send/email/batch` | No batch GovStack API | Base64 recipient list, shared content | Missing endpoint |
| `GET /status/email` | Notification row status (`pending/sent/delivered/failed/bounced`) | Counts for `scheduled`, `processing`, `deferred`, `bounced`, `not sent`/`not_sent`, `delivered` keyed by `requestUID` | Missing endpoint and status vocabulary |
| `POST /callback/email` | No inbound reply callback | Store/accept `meta` + base64 `content` for a `requestUID` | Missing endpoint |
| Auth | Session/JWT for CivicOS APIs | Header `api_key`; production can require a configured key | Missing |
| Async delivery | Celery notification tasks | Queue on accept, deliver in a worker | Notifications tasks are CivicOS-user scoped |
| Candidate adaptor | Consent/Payments/Scheduler/Documents packages only | `examples/<candidate>/test_entrypoint.sh --config api-suite` on port 3333 | Missing |
| SMS / WhatsApp / voice | Appointments has optional Twilio SMS; notifications list SMS as a channel | Spec narrative mentions SMS; **suite is email-only** | Not required to pass the suite |

## Implementation decisions

- New Django app `apps/messaging` so GovStack Messaging stays separate from the citizen inbox in `apps/notifications`. Delivery still uses Django's mail backend (anymail in production).
- CivicOS mounts the GovStack paths at `/api/v1/messaging/...`. The local Caddy adaptor rewrites `/send`, `/status`, and `/callback` onto that prefix and publishes HTTP `127.0.0.1:3333`, which is the URL hardcoded in the official Cucumber helpers.
- `GOVSTACK_REQUIRE_MESSAGING_AUTH` mirrors Consent: production default `True` requires a configured key; the local harness sets `False` and accepts any present `api_key`. A missing `api_key` still returns 405, because that is what the suite asserts.
- Accept both OpenAPI names (`apiKey`, `requestUid`) and harness names (`api_key`, `requestUID`). Django/WSGI drops underscore headers, so the Caddy adaptor copies `api_key` to `Api-Key` / `X-Api-Key`.
- Status responses echo the exact keys the caller requested, including both `not sent` and `not_sent`.

## Spec items the suite does not cover

These remain Yes/No form items. The official Cucumber suite does not call them.

| Spec item | Suite coverage | CivicOS position after this work |
|---|---|---|
| Email single/batch/status/callback APIs | Covered | Implemented |
| SMS, WhatsApp, voice, CAP alerts | Not in OpenAPI suite | Not implemented as GovStack channels |
| Information Mediator registration and `Information-Mediator-Client` | Not sent by the suite | Not implemented; same boundary as Consent |
| Identity BB authentication | Suite sends only `api_key` | API key header; no Identity BB round-trip |
| Outbound callback to `callback.URI` after delivery | Suite never receives that POST | Best-effort POST after delivery; failures are logged without PII |
| Emergency vs FIFO priority queues | Not tested | FIFO Celery queue only |
| Duplicate detection by MHASH/UMID | Not tested | Payload hash stored; duplicate hash still accepted so retries in the suite stay independent |
| Pub/Sub rooms | Not tested | Not implemented |
| `/v1` basePath | Suite omits it | Adaptor publishes root paths the suite calls |

## GovStack requirements form (Yes/No)

Use these answers for the email API surface the suite tests. Narrative SMS/IM/Identity items stay **No** until a later workstream.

| Requirement | Answer |
|---|---|
| Send a single email through the Messaging API | Yes |
| Send batch emails through the Messaging API | Yes |
| Query send status by request UID | Yes |
| Accept an email callback for a prior request UID | Yes |
| Require an API key header | Yes |
| Return 405 for unsupported methods and missing required inputs | Yes |
| SMS / other modalities | No |
| Information Mediator publication | No |
| Identity Building Block integration | No |
