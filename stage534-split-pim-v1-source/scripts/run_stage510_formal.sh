#!/usr/bin/env bash
# One supervised, restart-inspectable chain: full 8+32 capture -> replay -> audit.
set -euo pipefail
if [[ $# -ne 8 ]]; then
  echo "usage: $0 PIN_ROOT PINTOOL DRIVER MODEL PROMPT NATIVE_BINARY NEW_JOB_DIR CPU" >&2
  exit 2
fi
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
pin=$(realpath "$1")
tool=$(realpath "$2")
driver=$(realpath "$3")
model=$(realpath "$4")
prompt=$(realpath "$5")
binary=$(realpath "$6")
job=$(realpath -m "$7")
cpu=$8
[[ ! -e "$job" ]] || { echo "refusing existing job directory" >&2; exit 2; }
[[ $cpu =~ ^[0-9]+$ ]] || exit 2
mkdir -p "$job"
cd "$root"
exec > "$job/job.log" 2>&1
phase=preflight
finish() {
  rc=$?
  printf '%s\t%s\texit=%s\n' "$(date -u +%FT%TZ)" "$phase" "$rc" >> "$job/state.tsv"
  printf '%s\n' "$rc" > "$job/exit-code.txt"
}
trap finish EXIT
mark() {
  phase=$1
  printf '%s\t%s\n' "$(date -u +%FT%TZ)" "$phase" | tee -a "$job/state.tsv"
}
printf '%s\n' "$$" > "$job/pid.txt"
# Freeze the small Python/config/script input set for this many-hour run.
# The already-validated binaries are immutable inputs, checked again before replay.
bundle="$job/source"
mkdir -p "$bundle/pimstack" "$bundle/configs" "$bundle/scripts"
cp "$root"/pimstack/*.py "$bundle/pimstack/"
cp "$root/configs/stage510_decode_baseline.json" "$root/configs/stage510_decode_mmu.cfg" "$bundle/configs/"
cp "$root/scripts/run_stage510_llama_trace.sh" "$root/scripts/finish_stage510_smoke.sh" \
   "$root/scripts/revalidate_stage510_smoke.sh" "$root/scripts/run_stage510_formal.sh" "$bundle/scripts/"
sha256sum "$pin/pin" "$tool" "$driver" "$model" "$prompt" "$binary" > "$job/binary-inputs.sha256"
find "$bundle" -type f -print0 | sort -z | xargs -0 sha256sum > "$job/source-inputs.sha256"
df -h "$job"
mark capture_8_warmup_32_measured
STAGE510_COMPRESS_TRACE=1 STAGE510_TRACE_MAX_INSTRUCTIONS=10000000000 \
  bash "$bundle/scripts/run_stage510_llama_trace.sh" "$pin" "$tool" "$driver" "$model" "$prompt" \
    "$job/trace" "$cpu" 8 32
mark capture_complete
sha256sum --check "$job/binary-inputs.sha256"
sha256sum --check "$job/source-inputs.sha256"
# Stop before normalization if its conservative size estimate would consume the
# last 8 GiB. Preserve the complete raw compressed trace for a safe resume.
python3 - "$job" <<'PY'
import json
import pathlib
import shutil
import sys
job = pathlib.Path(sys.argv[1])
with (job / "trace/markers.jsonl").open() as handle:
    summary = json.loads(list(handle)[-1])
instructions = summary["cpu_instructions"]
# Prior complete short run: 38.56 compressed mixed bytes / CPU instruction.
estimate = instructions * 43
free = shutil.disk_usage(job).free
record = {"cpu_instructions": instructions, "estimated_mixed_gzip_bytes": estimate,
          "free_bytes": free, "reserve_bytes": 8 * 1024**3}
with (job / "disk-preflight.json").open("x") as handle:
    json.dump(record, handle, indent=2)
if free < estimate + record["reserve_bytes"]:
    raise RuntimeError("insufficient normalization headroom; captured trace preserved")
PY
mark normalize_then_native_replay
bash "$bundle/scripts/finish_stage510_smoke.sh" "$job/trace" "$binary" "$job/replay"
mark revalidate
bash "$bundle/scripts/revalidate_stage510_smoke.sh" "$job/replay" "$job/trace" "$job/accounting-audit"
mark completed_accounting_only_not_model_quality_accepted
