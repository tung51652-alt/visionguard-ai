#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'HELP'
Usage: scripts/download_models.sh [--local-from <triton_model_repo>]

Verify existing ONNX files and fetch missing artifacts from the model manifest.
Set MODELS_BASE_URL to fetch <name>.onnx files from a mirror.
Use --local-from to copy <name>/<version>/model.onnx files from a local repository.
HELP
}

local_from=
case "$#" in
  0) ;;
  1)
    if [[ "$1" == -h || "$1" == --help ]]; then
      usage
      exit 0
    fi
    usage >&2
    exit 2
    ;;
  2)
    if [[ "$1" != --local-from || ! -d "$2" ]]; then
      usage >&2
      exit 2
    fi
    local_from=$2
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
entries=$(python3 -c '
import json
import sys

with open(sys.argv[1], encoding="utf-8") as manifest:
    models = json.load(manifest)
for model in models:
    print("\t".join(model[key] for key in ("name", "version", "file", "url", "sha256")))
' "$repo_dir/models/manifest.json")

verify() {
  local actual
  actual=$(sha256sum < "$2") || return 1
  [[ "${actual%% *}" == "$1" ]]
}

temp_file=
trap 'if [[ -n "$temp_file" ]]; then rm -f -- "$temp_file"; fi' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

while IFS=$'\t' read -r name version file url digest; do
  destination="$repo_dir/$file"
  if [[ -e "$destination" ]]; then
    if ! verify "$digest" "$destination"; then
      printf 'Checksum mismatch for %s. Move it aside before trying again.\n' "$file" >&2
      exit 1
    fi
    printf 'Verified %s\n' "$file"
    continue
  fi

  if [[ -z "$local_from" ]]; then
    if [[ -n "${MODELS_BASE_URL:-}" ]]; then
      url="${MODELS_BASE_URL%/}/$name.onnx"
    elif [[ "$url" == *'<OWNER>'* ]]; then
      printf 'Release owner is pending for %s. Set MODELS_BASE_URL or use --local-from.\n' "$name" >&2
      exit 1
    fi
  fi

  mkdir -p -- "$(dirname -- "$destination")"
  temp_file=$(mktemp "${destination}.part.XXXXXX")
  if [[ -n "$local_from" ]]; then
    cp -- "$local_from/$name/$version/model.onnx" "$temp_file"
  else
    curl --fail --silent --show-error --location --retry 3 --output "$temp_file" -- "$url"
  fi

  if ! verify "$digest" "$temp_file"; then
    printf 'Checksum mismatch for %s.\n' "$file" >&2
    exit 1
  fi
  chmod 644 "$temp_file"
  mv -- "$temp_file" "$destination"
  temp_file=
  printf 'Installed %s\n' "$file"
done <<< "$entries"
