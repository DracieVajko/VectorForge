#!/usr/bin/env bash
# Run the test that installs the newest published release. GitHub's machines
# share addresses, so its API sometimes refuses them for a while; only that is
# a warning, every other failure fails the job.
set -uo pipefail
log="$(mktemp)"
for attempt in 1 2 3; do
  cargo test --lib real_update -- --ignored 2>&1 | tee "$log" && exit 0
  grep -q "API rate limit exceeded" "$log" || exit 1
  [ "$attempt" = 3 ] || sleep 120
done
echo "::warning::The real update was not tested: GitHub's API limit is used up."
