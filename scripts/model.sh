#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
model_dir=.cache/models/faster-whisper-tiny.en
revision=0d3d19a32d3338f10357c0889762bd8d64bbdeba
source_url="https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/$revision"
mkdir -p "$model_dir"
exec 9>"$model_dir/.setup.lock"
flock -w 180 9
while read -r digest name; do
  path="$model_dir/$name"
  if printf '%s  %s\n' "$digest" "$path" | sha256sum --check --status; then
    continue
  fi
  temporary=$(mktemp "$model_dir/.download.XXXXXXXX")
  trap 'rm -f -- "$temporary"' EXIT
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 12 --max-time 130 --max-filesize 90000000 "$source_url/$name" -o "$temporary"
  printf '%s  %s\n' "$digest" "$temporary" | sha256sum --check --status
  mv -f -- "$temporary" "$path"
  trap - EXIT
done <<'HASHES'
14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5 config.json
929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df tokenizer.json
ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf vocabulary.txt
1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a model.bin
HASHES
printf 'Verified faster-whisper-tiny.en (%s)\n' "$revision"
