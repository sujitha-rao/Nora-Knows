#!/usr/bin/env bash
# Build the Docker image and prove that it starts. GitHub runs this for every pull request.
# It needs Docker and the development packages, but no OpenAI key and no copy of Aetna's handbook.
#
#     scripts/check_image.sh
set -euo pipefail
cd "$(dirname "$0")/.."

image=nora-check
code=made-up-words-for-this-check # not a secret: the container lives for a few seconds
port=8130
python=$(command -v "$PWD/.venv/bin/python" || command -v python)
files=$(mktemp -d)

# Remove the container and the sample files, whatever happens.
clean_up() {
  docker rm --force "$image" >/dev/null 2>&1 || true
  docker volume rm "$image-users" >/dev/null 2>&1 || true
  rm -r "$files"
}
trap clean_up EXIT

# Say what went wrong, with the container's own words, and stop.
fail() {
  echo "FAILED: $1"
  docker logs "$image" 2>&1 | tail -30 || true
  exit 1
}

docker build --tag "$image" .

echo "Without an access code, everyone could use the demo account, so it must not start."
if docker run --rm --name "$image" "$image" >"$files/refused.log" 2>&1; then
  fail "it started with the public demo account open"
fi
grep -q "refused_to_start" "$files/refused.log" || { cat "$files/refused.log"; fail "it stopped for another reason"; }

echo "With an access code and a made-up handbook, it must start."
(cd backend && "$python" - "$files") <<'PYTHON'
import sys
from pathlib import Path

from tests import sample_handbook

folder = Path(sys.argv[1])
pdf = sample_handbook.write(folder / "handbook.pdf")
sample_handbook.write_transcripts(pdf, folder / "charts.json")
PYTHON
# The same locked-down options as in docs/operations.md, so that page is tested too.
docker run --detach --name "$image" --publish "127.0.0.1:$port:8000" \
  --read-only --tmpfs /tmp:size=64m \
  --cap-drop ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 200 \
  --volume "$image-users:/app/users" \
  --env NORA_ACCESS_CODE="$code" \
  --volume "$files/handbook.pdf:/app/data/handbook.pdf:ro" \
  --volume "$files/charts.json:/app/data/chart_transcripts.json:ro" \
  "$image" >/dev/null

site="http://127.0.0.1:$port"
for _ in $(seq 60); do
  curl --silent --fail "$site/api/health" >"$files/health.json" && break
  sleep 1
done
grep -q '"pages":53' "$files/health.json" || fail "the health check did not answer with the sample's 53 pages"
curl --silent --fail "$site/" | grep -q "<title>" || fail "the page is missing"

# Try to sign in with a code, and print only the HTTP status.
sign_in() {
  curl --silent --output /dev/null --write-out "%{http_code}" "$site/api/session" \
    --header "Content-Type: application/json" \
    --data "{\"username\": \"demo\", \"password\": \"demo\", \"code\": \"$1\"}"
}
[ "$(sign_in "")" = 403 ] || fail "it let someone in without the access code"
[ "$(sign_in "$code")" = 200 ] || fail "signing in with the access code did not work"
[ "$(docker exec "$image" whoami)" = nora ] || fail "it runs as root"
if docker exec "$image" touch /app/backend/changed 2>/dev/null; then
  fail "its own files can be changed"
fi
echo "The image builds, refuses unsafe settings, starts locked down, and lets the right person in."
