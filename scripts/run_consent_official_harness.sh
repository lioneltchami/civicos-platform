#!/usr/bin/env bash
# Run the unmodified official bb-consent Gherkin suite against the local
# CivicOS Consent candidate. This records local evidence only.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIN="7af4b62a1c0b0d7073d42b37c71b0f08bea63dda"
HARNESS_DIR="${GOVSTACK_BB_CONSENT_DIR:-/tmp/govstack/bb-consent}"
ARCHIVE_DIR="${1:-$ROOT/docs/govstack/testing/runs/consent-2026-12-27-pinned-7af4b62}"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required." >&2
  exit 69
fi

if [[ ! -d "$HARNESS_DIR/.git" ]]; then
  mkdir -p "$(dirname "$HARNESS_DIR")"
  git clone https://github.com/GovStackWorkingGroup/bb-consent.git "$HARNESS_DIR"
fi
git -C "$HARNESS_DIR" fetch --depth 1 origin "$PIN"
git -C "$HARNESS_DIR" checkout --detach "$PIN"
actual="$(git -C "$HARNESS_DIR" rev-parse HEAD)"
if [[ "$actual" != "$PIN" ]]; then
  echo "Harness checkout $actual does not match pin $PIN" >&2
  exit 70
fi

cleanup() {
  docker compose --project-name civicos-consent-testing down --volumes >/dev/null 2>&1 || true
}
trap cleanup EXIT

"$ROOT/examples/civicos-consent/test_entrypoint.sh" --config api-suite

mkdir -p "$ARCHIVE_DIR"
set +e
(
  cd "$HARNESS_DIR/test/gherkin"
  CONSENTBB_API_HOST="${CONSENTBB_API_HOST:-host.docker.internal:8888}" \
  CONSENTBB_API_PATH="${CONSENTBB_API_PATH:-}" \
  bash ./test_entrypoint.sh
) >"$ARCHIVE_DIR/official-suite.stdout.log" 2>"$ARCHIVE_DIR/official-suite.stderr.log"
suite_status=$?
set -e

if [[ -f "$HARNESS_DIR/test/gherkin/result/example_result.message" ]]; then
  cp "$HARNESS_DIR/test/gherkin/result/example_result.message" \
    "$ARCHIVE_DIR/official-suite.result.json"
elif [[ -f "$HARNESS_DIR/test/gherkin/test_data/results.json" ]]; then
  cp "$HARNESS_DIR/test/gherkin/test_data/results.json" \
    "$ARCHIVE_DIR/official-suite.result.json"
fi

python3 - "$ARCHIVE_DIR" "$PIN" "$suite_status" <<'PY'
import json
import pathlib
import sys

archive = pathlib.Path(sys.argv[1])
pin = sys.argv[2]
status = int(sys.argv[3])
result_path = archive / "official-suite.result.json"
features = scenarios = steps = failed = 0
if result_path.is_file():
    payload = json.loads(result_path.read_text())
    if isinstance(payload, list):
        features = len(payload)
        for feature in payload:
            for element in feature.get("elements", []):
                if element.get("type") == "scenario":
                    scenarios += 1
                    if element.get("status") != "passed":
                        failed += 1
                for step in element.get("steps", []):
                    steps += 1
                    if step.get("result", {}).get("status") not in {None, "passed", "skipped"}:
                        failed += 1

manifest = {
    "building_block": "Consent",
    "official_repository": "GovStackWorkingGroup/bb-consent",
    "official_revision": pin,
    "execution_scope": "local-only",
    "command": "CONSENTBB_API_HOST=host.docker.internal:8888 CONSENTBB_API_PATH= bash test/gherkin/test_entrypoint.sh",
    "result": "passed" if status == 0 and failed == 0 and scenarios else "failed",
    "feature_summary": f"{features} features",
    "scenario_summary": f"{scenarios} scenarios, {failed} non-passing elements",
    "step_summary": f"{steps} steps",
    "adapter_endpoint": "https://host.docker.internal:8888",
    "harness_exit_code": status,
    "interpretation": (
        "Pinned official suite executed locally through the constrained inbound "
        "Consent adapter; this is not a testing-site submission or certification claim."
    ),
}
(archive / "run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps(manifest, indent=2))
if status != 0 or failed or not scenarios:
    raise SystemExit(status or 1)
PY
