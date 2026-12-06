#!/usr/bin/env bash
# Usage from repo root: bash docs/benchmarks/wave1/native/run.sh SNAPSHOT_DIR NEW_RESULT
set -euo pipefail
umask 077
snapshot=$(cd "${1:?snapshot directory}" && pwd -P)
result=${2:?new output JSON file}
[[ ! -e "$result" ]]
bench=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$bench/../../../.." && pwd -P)
cd "$repo"
scratch=$(mktemp -d "${TMPDIR:-/tmp}/lj-x7.XXXXXXXX")
project=lj-x7-$(uuidgen | tr '[:upper:]' '[:lower:]')
client=jl-plan2-legislation-cron:768e269
pg=jl-upstream-108-pg:latest
cleanup() {
    docker rm -fv "$project-db" >/dev/null 2>&1 || true
    docker network rm "$project" >/dev/null 2>&1 || true
    rm -rf "$scratch"
}
trap cleanup EXIT
docker network create --internal "$project" >/dev/null
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo" uv run --offline --no-project --python 3.12 --with pyyaml --with jsonschema python "$bench/prepare.py" "$snapshot" "$scratch" >&2
for trial in 1 2; do
    docker run --pull=never -d --name "$project-db" --network "$project" --memory 2g \
        -e POSTGRES_HOST_AUTH_METHOD=trust "$pg" postgres \
        -c shared_preload_libraries=pg_search,vchord,pg_cron -c cron.database_name=postgres >/dev/null
    for ((i=0; i<90; i++)); do
        docker exec "$project-db" pg_isready -h localhost -U postgres >/dev/null && break
        sleep 1
    done
    opts=(--pull=never --rm --network "$project" --memory 2g -e "LIBREJUSTICE_DB_URL=postgresql://postgres@$project-db/postgres"
          -e LIBREJUSTICE_STATE_DIR=/tmp/state -e PYTHONDONTWRITEBYTECODE=1
          -v "$repo/overlay:/app/overlay:ro" -v "$bench:/bench:ro")
    docker run "${opts[@]}" "$client" lj-ingest migrate >&2
    for phase in baseline refresh unchanged; do
        folder=$phase
        [[ $phase != unchanged ]] || folder=refresh
        docker run "${opts[@]}" -v "$scratch/$folder:/store:ro" -e JL_OVERLAY_STORE_DIR=/store \
            "$client" python3 /bench/phase.py "$phase" > "$scratch/$trial-$phase.json"
    done
    docker rm -fv "$project-db" >/dev/null
done
python3 - "$scratch" "$result" "$client" "$pg" <<'PY'
import json, sys, subprocess
from pathlib import Path
root = Path(sys.argv[1])
read = lambda path: json.loads((root / path).read_bytes())
result = dict(images={t: subprocess.check_output(["docker", "image", "inspect", "-f", "{{.Id}}", t], text=True).strip()
                      for t in sys.argv[3:]},
              inputs={p: read(p + "/inputs.json") for p in ("baseline", "refresh")},
              trials=[[read(f"{i}-{p}.json") for p in ("baseline", "refresh", "unchanged")] for i in (1, 2)])
with Path(sys.argv[2]).open("x") as f:
    json.dump(result, f, indent=2)
    f.write("\n")
PY
