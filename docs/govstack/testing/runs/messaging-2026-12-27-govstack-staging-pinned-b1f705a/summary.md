# Messaging BB — public GovStack staging run (bb-messaging @ b1f705a)

- **CivicOS revision:** `7ef93692b984788df739861079601403377ecfc5` (main after PR #7)
- **Target:** https://govstack-api.civicosbb.ca/ (GovStack staging stack `civicosgs`, non-production)
- **Official suite:** GovStackWorkingGroup/bb-messaging `b1f705a06c227f3757725b26e565ad6b791560f3`, `test/openAPI`
- **Run:** 2026-12-27 18:57 UTC (12:57 America/Resolute, UTC-6)

## Result

| | Passed | Failed |
|---|---|---|
| Features | 4 | 0 |
| Scenarios | 33 | 0 |
| Steps | 243 | 0 |

Harness exit code: 0.

## Suite change

Only the base URL in `test/openAPI/features/support/helpers/helpers.js`:

```diff
-  localhost: 'http://localhost:3333/',
+  localhost: 'https://govstack-api.civicosbb.ca/',
```

See `official-suite-base-url.diff`. Command: `command.txt`.

## Staging adaptor

The staging nginx mirrors `examples/civicos-messaging/Caddyfile`:

- `^/(send|status|callback)(/|$)` is rewritten to `/api/v1/messaging/...` with `last`.
- `/healthcheck` is rewritten to `/health/`.
- `underscores_in_headers on`, and on `/api/` the suite's `api_key` header is copied to `Api-Key` and `X-Api-Key` (WSGI drops underscore headers).
- `/api/` uses a roomier staging rate-limit zone (`govstack_harness`, 1200r/m, burst 300).

Environment: `GOVSTACK_REQUIRE_MESSAGING_AUTH=False`, `GOVSTACK_TEST_TARGET=local`, `EMAIL_BACKEND=django.core.mail.backends.dummy.EmailBackend` (no real email leaves staging). A `messaging-worker` Celery service delivers accepted dispatches. See `staging-nginx.conf` and `staging-docker-compose.govstack.yml`.

## First attempt

The first public run (18:55 UTC) failed: 6 of 33 scenarios passed, 87 of 243 steps passed, 27 failed, 129 skipped. nginx's `api` rate-limit zone (30 requests/minute, burst 10) answered HTTP 503 to the suite's burst from a single client IP. After `/api/` was moved to the roomier staging zone, the rerun passed. No application code changed.

## Consent regression

The unmodified official bb-consent suite at `7af4b62` was rerun against the same public URL after the Messaging deploy, and again after the rate-limit change and the passing Messaging run. Both runs: 2 features, 4 scenarios, 16 steps passed, exit 0 (`consent-rerun.result.json`, `consent-rerun.stdout.log` are from the second run).

Production was not touched.

This is not a testing-site submission, an official API Compliance result, or a certification claim.
