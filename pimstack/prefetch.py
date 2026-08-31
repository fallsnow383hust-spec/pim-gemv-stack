"""Pluggable translation-prefetcher policies.

New predictors should subclass TranslationPrefetcher and use only fields that
would be architecturally visible.  Analysis tags such as mb/kb are deliberately
not passed through a special side channel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class PrefetchAPI(Protocol):
    def prefetch_interval(self, va: int, length: int) -> None: ...


@dataclass(frozen=True)
class DemandContext:
    pc: int
    operand: str
    va: int
    page_size: int


class TranslationPrefetcher:
    name = "base"

    def reset(self) -> None:
        pass

    def on_decode(self, index: int, operations: list[dict], api: PrefetchAPI) -> None:
        pass

    def on_demand(self, context: DemandContext, api: PrefetchAPI) -> None:
        pass


class DemandOnlyPrefetcher(TranslationPrefetcher):
    name = "demand"


class NextPagePrefetcher(TranslationPrefetcher):
    name = "next-page"

    def on_demand(self, context: DemandContext, api: PrefetchAPI) -> None:
        api.prefetch_interval(context.va + context.page_size, 1)


class StridePrefetcher(TranslationPrefetcher):
    name = "stride"

    def __init__(self, confidence: int = 2) -> None:
        self.confidence_threshold = confidence
        self.reset()

    def reset(self) -> None:
        self._state: dict[tuple[int, str], tuple[int, int | None, int]] = {}

    def on_demand(self, context: DemandContext, api: PrefetchAPI) -> None:
        key = (context.pc, context.operand)
        previous = self._state.get(key)
        current_base = context.va - (context.va % context.page_size)
        if previous is None:
            self._state[key] = (current_base, None, 0)
            return
        last_base, last_stride, confidence = previous
        stride = current_base - last_base
        if stride != 0 and stride == last_stride:
            confidence += 1
        else:
            confidence = 1 if stride != 0 else 0
        self._state[key] = (current_base, stride, confidence)
        if stride and confidence >= self.confidence_threshold:
            api.prefetch_interval(current_base + stride, 1)


class PIMWindowPrefetcher(TranslationPrefetcher):
    """Use future decoded PIM operands, never mb/kb analysis tags."""

    name = "pim-window"

    def __init__(self, distance: int = 4, include_result: bool = True) -> None:
        if distance < 0:
            raise ValueError("distance must be non-negative")
        self.distance = distance
        self.include_result = include_result

    def on_decode(self, index: int, operations: list[dict], api: PrefetchAPI) -> None:
        target = index + self.distance
        if target >= len(operations):
            return
        operation = operations[target]
        for footprint in operation["footprints"]:
            if footprint["operand"] == "result" and not self.include_result:
                continue
            api.prefetch_interval(int(footprint["va"]), int(footprint["length"]))


def make_prefetcher(name: str, *, distance: int = 4) -> TranslationPrefetcher:
    normalized = name.lower()
    if normalized == "demand":
        return DemandOnlyPrefetcher()
    if normalized in ("next", "next-page"):
        return NextPagePrefetcher()
    if normalized == "stride":
        return StridePrefetcher()
    if normalized in ("pim", "pim-window", "bulk"):
        return PIMWindowPrefetcher(distance=distance)
    raise ValueError(f"unknown prefetcher: {name}")
