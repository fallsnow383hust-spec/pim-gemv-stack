#!/usr/bin/env bash
set -euo pipefail

OUTPUT="${1:-server_profile.txt}"

{
  echo "# timestamp"
  date --iso-8601=seconds
  echo
  echo "# kernel"
  uname -a
  echo
  echo "# cpu"
  lscpu
  echo
  echo "# base page size"
  getconf PAGE_SIZE
  echo
  echo "# huge pages"
  grep -E '^(AnonHugePages|ShmemHugePages|FileHugePages|HugePages_|Hugepagesize|Hugetlb):' /proc/meminfo || true
  echo
  echo "# transparent huge pages"
  for item in enabled defrag shmem_enabled; do
    path="/sys/kernel/mm/transparent_hugepage/${item}"
    if [[ -r "${path}" ]]; then
      printf '%s: ' "${item}"
      cat "${path}"
    fi
  done
  echo
  echo "# numa"
  if command -v numactl >/dev/null 2>&1; then
    numactl --hardware
  else
    echo "numactl is not installed"
  fi
} > "${OUTPUT}"

printf 'Wrote %s\n' "${OUTPUT}"
