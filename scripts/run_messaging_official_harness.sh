#!/usr/bin/env bash
# Run the unmodified official bb-messaging Cucumber suite against the local
# CivicOS Messaging candidate. This records local evidence only.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIN="b1f705a06c227f3757725b26e565ad6b791560f3"
HARNESS_DIR="${GOVSTACK_BB_MESSAGING_DIR:-/tmp/govstack/bb-messaging}"
ARCHIVE_DIR="${1:-$ROOT/docs/govstack/testing/runs/messaging-2026-12-27-pinned-b1f705a}"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required." >&2
  exit 69
fi

if [[ ! -d "$HARNESS_DIR/.git" ]]; then
  mkdir -p "$(dirname "$HARNESS_DIR")"
  git clone https://github.com/GovStackWorkingGroup/bb-messaging.git "$HARNESS_DIR"
fi
git -C "$HARNESS_DIR" fetch --depth 1 origin "$PIN"
git -C "$HARNESS_DIR" checkout --detach "$PIN"
actual="$(git -C "$HARNESS_DIR" rev-parse HEAD)"
if [[ "$actual" != "$PIN" ]]; then
  echo "Harness checkout $actual does not match pin $PIN" >&2
  exit 70
fi

cleanup() {
  docker compose --project-name civicos-messaging-testing down --volumes >/dev/null 2>&1 || true
}
trap cleanup EXIT

"$ROOT/examples/civicos-messaging/test_entrypoint.sh" --config api-suite

mkdir -p "$ARCHIVE_DIR"
set +e
(
  cd "$HARNESS_DIR/test/openAPI"
  yarn install --frozen-lockfile || yarn install
  npx cucumber-js --format json:"$ARCHIVE_DIR/official-suite.result.json" \
    --format junit:"$ARCHIVE_DIR/official-suite.xml"
) >"$ARCHIVE_DIR/official-suite.stdout.log" 2>"$ARCHIVE_DIR/official-suite.stderr.log"
suite_status=$?
set -e

echo "$suite_status" >"$ARCHIVE_DIR/official-suite.exit-code.txt"

python3 - "$ARCHIVE_DIR" "$PIN" "$suite_status" <<'PY'
import json
import pathlib
import sys

archive = pathlib.Path(sys.argv[1])
pin = sys.argv[2]
status = int(sys.argv[3])
result_path = archive / "official-suite.result.json"
features = scenarios = steps = failed_scenarios = failed_steps = 0
passed_features = 0
if result_path.is_file():
    payload = json.loads(result_path.read_text())
    if isinstance(payload, list):
        features = len(payload)
        for feature in payload:
            feature_failed = False
            for element in feature.get("elements", []):
                if element.get("type") == "scenario":
                    scenarios += 1
                    scenario_failed = False
                    for step in element.get("steps", []):
                        steps += 1
                        step_status = step.get("result", {}).get("status")
                        if step_status not in {None, "passed", "skipped"}:
                            failed_steps += 1
                            scenario_failed = True
                    if scenario_failed:
                        failed_scenarios += 1
                        feature_failed = True
            if not feature_failed:
                passed_features += 1

manifest = {
    "building_block": "Messaging",
    "official_repository": "GovStackWorkingGroup/bb-messaging",
    "official_revision": pin,
    "execution_scope": "local-only",
    "command": "npx cucumber-js --format json --format junit",
    "result": "passed" if status == 0 and failed_scenarios == 0 and scenarios else "failed",
    "feature_summary": f"{passed_features} passed, {features - passed_features} failed",
    "scenario_summary": f"{scenarios - failed_scenarios} passed, {failed_scenarios} failed",
    "step_summary": f"{steps - failed_steps} passed, {failed_steps} failed",
    "adapter_endpoint": "http://127.0.0.1:3333",
    "harness_exit_code": status,
    "interpretation": (
        "Pinned official suite executed locally through the constrained inbound "
        "Messaging adapter; this is not a testing-site submission or certification claim."
    ),
}
(archive / "run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps(manifest, indent=2))
if status != 0 or failed_scenarios or not scenarios:
    raise SystemExit(status or 1)
PY
