"""Minimal example of a user-defined translation prefetcher.

Run from the repository root:
  python examples/custom_prefetcher.py artifacts/demo.jsonl
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow direct execution without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pimstack.prefetch import TranslationPrefetcher
from pimstack.simulator import TranslationSimulator
from pimstack.trace import read_trace


class TwoInstructionLookahead(TranslationPrefetcher):
    name = "two-op-lookahead"

    def on_decode(self, index, operations, api) -> None:
        target = index + 2
        if target >= len(operations):
            return
        # Only architectural operand footprints are used.  mb/kb analysis tags
        # must not be used by a hardware predictor.
        for footprint in operations[target]["footprints"]:
            api.prefetch_interval(footprint["va"], footprint["length"])


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python examples/custom_prefetcher.py TRACE.jsonl")
    trace = read_trace(sys.argv[1])
    metrics = TranslationSimulator(trace).run(TwoInstructionLookahead())
    print(metrics.to_json())


if __name__ == "__main__":
    main()
