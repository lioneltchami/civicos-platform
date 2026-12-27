# CivicOS Consent Submission Checklist

Use this file when filling the GovStack assessment form for the CivicOS
Consent Building Block.

## Spec version to declare

- Testing platform Consent label currently in use: `23Q4.1`
- Published Consent specification: `1.3.0` (December 2025)
- API contract evaluated by the official `bb-consent` harness: OpenAPI
  `1.1.0-rc1` at `GovStackWorkingGroup/bb-consent@7af4b62a1c0b0d7073d42b37c71b0f08bea63dda`
- Why this combination: `https://testing.govstack.global` still lists every
  Consent submission, including CivicOS on 2026-07-16 and Streamline Pulse on
  2026-09-01, as `bb-consent` / `23Q4.1`. Spec 1.3.0 did not change the
  32-path / 42-operation API. The older `1.1.0-rc1` Git tag is a different
  `/agreement/` surface and is not the current harness.

See `docs/govstack/consent/SUBMISSION-READINESS.md`.

## Current public URLs

- Software website: `https://civicosbb.ca`
- Software documentation: `https://civicosbb.ca/docs/consent`
- Live API host: `https://api.civicosbb.ca`
- Live API schema: `https://api.civicosbb.ca/api/v1/consent/schema/`
- Live API docs: `https://api.civicosbb.ca/api/v1/consent/docs/`

`https://civicosbb.pages.dev` still resolves, but the production website is
`https://civicosbb.ca`. Use the `.ca` URLs on the form.

## Recommended form values

- Software name: `CivicOS`
- Software version: `1.0.0` until a tagged release candidate is published;
  then use the tag from `docs/govstack/consent/RELEASE-CANDIDATE.md`
- Software website: `https://civicosbb.ca`
- Software documentation: `https://civicosbb.ca/docs/consent`
- Building Block: Consent
- BB version on the current testing form: `23Q4.1`

## Tool description

Use this text in the tool description field:

`CivicOS is a Django 5.2 and Wagtail-based public-sector platform for governments, municipalities, and communities. This submission covers the GovStack Consent Building Block, with public documentation, a live consent-specific API schema, and a live backend runtime exposing config, service, and audit consent routes.`

## Software logo

Use the modular C mark for the GovStack form upload:

- Preferred upload asset: `civicos-site/public/civicos-mark-512.png`
- SVG alternative: `civicos-site/public/civicos-mark.svg`
- Compatibility aliases: `civicos-site/public/civicos-mark-square.png` and `civicos-site/public/civicos-mark-square.svg`

Do not use the full wordmark in the GovStack logo upload field. The symbol
reads more clearly in small thumbnail contexts. Use the light mark on light
backgrounds and `civicos-mark-dark.svg` on dark backgrounds.

## Reviewer-facing evidence links

If a reviewer asks for direct implementation evidence, provide:

1. `https://civicosbb.ca/docs/consent`
2. `https://api.civicosbb.ca/api/v1/consent/schema/`
3. `https://api.civicosbb.ca/api/v1/consent/docs/`
4. `https://consent.govstack.global/8-service-apis`
5. `https://github.com/GovStackWorkingGroup/bb-consent/blob/7af4b62a1c0b0d7073d42b37c71b0f08bea63dda/api/consent-openapi.yaml`

## Production API is not the harness target

The official Gherkin suite calls root paths such as
`GET /service/policy/1/` and `GET /config/data-agreement/1/` with no
Authorization header. Production currently:

- mounts Consent under `/api/v1/consent/`
- requires authentication (`GOVSTACK_REQUIRE_CONSENT_AUTH=True`)
- does not expose the harness alias policy `1` on the public host

Use the local/staging candidate adapter in `examples/civicos-consent/`, not
the production hostname, for API compliance testing.

## Existing portal listing

The public compliance list at `https://api.testing.govstack.global/compliance/list`
already contains a CivicOS / Consent / `23Q4.1` row submitted
`2026-07-16T05:38:58.976Z` with requirement and API compliance still unset
(`-1`). An authorised account holder should inspect that existing entry
before creating a duplicate.
