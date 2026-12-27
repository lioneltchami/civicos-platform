# Consent release-candidate procedure

Do not push tags or images until the owner approves a release. These commands
are the procedure; they are not executed by the submission-readiness change.

## Version

Use a Consent-scoped pre-release tag until the testing-site entry is accepted:

```text
consent-v1.0.0-rc.1
```

If a CivicOS platform tag already exists, keep the Consent candidate bound to
one immutable git SHA and one image digest. Do not reuse a moving tag such as
`latest`.

## Changelog for this candidate

- Consent GovStack surface remains the 32-path / 42-operation OpenAPI
  `1.1.0-rc1` contract used by `bb-consent@7af4b62` and testing-platform
  label `23Q4.1`.
- Spec 1.3.0 narrative alignment; no API path rewrite.
- Submission docs now use `https://civicosbb.ca` and
  `https://api.civicosbb.ca`.
- Evaluator README, harness runner, and release-candidate procedure added.

## Commands

```bash
# After the submission PR is merged to main:
git checkout main
git pull origin main
git rev-parse HEAD

# Annotated tag. Requires owner approval.
git tag -a consent-v1.0.0-rc.1 -m "CivicOS Consent release candidate 1"
git push origin consent-v1.0.0-rc.1

# Build and record an immutable digest. Requires registry credentials.
docker build --target production -t civicos-consent:consent-v1.0.0-rc.1 .
docker image inspect civicos-consent:consent-v1.0.0-rc.1 --format '{{.Id}} {{index .RepoDigests 0}}'
```

Record in the dossier:

- git SHA
- tag `consent-v1.0.0-rc.1`
- image digest `sha256:...`
- candidate adaptor hashes

## Image use in the official candidate

The official `bb-consent` example should pull the digested production image,
run migrations, seed `seed_govstack_consent_candidate` only when
`GOVSTACK_TEST_TARGET=local`, and publish the Caddy adaptor on port 8888.
Do not bind-mount a developer worktree in the official pull request.
