# CivicOS Messaging candidate for the official bb-messaging harness

This directory is the local adapter package for
`GovStackWorkingGroup/bb-messaging@b1f705a06c227f3757725b26e565ad6b791560f3`.
The unmodified Cucumber helpers call `http://localhost:3333/`.

A passing local harness run is not a testing-site submission or a certification.

## What the harness calls

1. `POST /send/email/single`
2. `POST /send/email/batch`
3. `GET /status/email`
4. `POST /callback/email`

Successful calls send header `api_key`. Status and callback also send
`requestUID`. Missing required inputs and unsupported methods must return 405.

## Adaptor behaviour

CivicOS mounts the GovStack paths under `/api/v1/messaging/`. The Caddyfile
rewrites inbound `/send`, `/status`, and `/callback` to that prefix and maps
`/healthcheck` to `/health/`. The candidate overlay:

- seeds nothing beyond the fail-closed local fixture command
- sets `GOVSTACK_REQUIRE_MESSAGING_AUTH=False` so any present harness key is accepted
- runs a Celery worker so accepted mail is delivered asynchronously
- binds the adaptor to `127.0.0.1:3333`

## Run locally

```bash
./examples/civicos-messaging/test_entrypoint.sh --config api-suite
```

Then, from `bb-messaging/test/openAPI`:

```bash
yarn install
npx cucumber-js --format json
```

Or use `./scripts/run_messaging_official_harness.sh`.

Stop the candidate afterwards:

```bash
docker compose --project-name civicos-messaging-testing down --volumes
```
