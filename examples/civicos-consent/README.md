# CivicOS Consent candidate for the official bb-consent harness

This directory is the local adapter package the official
`GovStackWorkingGroup/bb-consent` test harness expects: a
`test_entrypoint.sh --config api-suite` launcher, a Compose overlay, and a
Caddy adaptor that publishes the Consent API on `https://localhost:8888`.

It is preparation material. A passing local harness run is not a testing-site
submission or a certification.

## What the harness calls

The unmodified suite at `bb-consent@7af4b62` (`test/gherkin/`) does four
scenarios:

1. `GET /service/policy/1/` must return JSON with `policy` and `revision` objects.
2. `GET /config/data-agreement/1/` must return HTTP 200 and `dataAgreement.id == "1"`.
3. `GET /config/data-agreement/invalid_id/` must return HTTP 400.
4. `GET /config/data-agreement/123!@#/` must return HTTP 400.

The suite sends no Authorization header and talks HTTPS to
`CONSENTBB_API_HOST` (default `localhost:8888`) with certificate verification
disabled.

## Adaptor behaviour

CivicOS mounts the same GovStack paths under `/api/v1/consent/`. The Caddyfile
rewrites inbound `/config`, `/service`, and `/audit` to that prefix and
terminates TLS with Caddy's internal issuer. The adaptor does not transform
payloads, inject credentials, or call Identity / Information Mediator
services.

The candidate overlay also:

- seeds policy alias `1` and data agreement `1`
- leaves `GOVSTACK_REQUIRE_CONSENT_AUTH` unset/false so the two harness GETs
  stay public, matching the official suite
- binds the adaptor to `127.0.0.1:8888`

Production (`api.civicosbb.ca`) keeps Consent auth required and is not a
drop-in harness target.

## Run locally

From the CivicOS repository root, with Docker Compose v2:

```bash
./examples/civicos-consent/test_entrypoint.sh --config api-suite
```

Then, from a checkout of `bb-consent` at
`7af4b62a1c0b0d7073d42b37c71b0f08bea63dda`:

```bash
cd test/gherkin
CONSENTBB_API_HOST=host.docker.internal:8888 \
CONSENTBB_API_PATH='' \
bash ./test_entrypoint.sh
```

Or use the CivicOS helper, which clones the pinned harness if needed:

```bash
./scripts/run_consent_official_harness.sh
```

Stop the candidate afterwards:

```bash
docker compose --project-name civicos-consent-testing down --volumes
```

## Official repository pull request

GovStack API compliance is published after a candidate is added under
`examples/<name>/` in `GovStackWorkingGroup/bb-consent` and the maintainers
merge that pull request. Copy this package, keep `test_entrypoint.sh`
executable, and point Compose at a published CivicOS image digest rather than
a developer bind-mount before opening that pull request. Do not open the
official pull request until the owner authorises it.

## Identity and Information Mediator

`apps/consent/integration_boundary.py` is a fail-closed stub. The current
Gherkin suite never calls Identity or Information Mediator. Outbound BB-to-BB
transport is a deployment concern and is out of scope for this API harness.
