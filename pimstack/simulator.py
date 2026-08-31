"""Trace-driven translation/TLB simulator with prefetch metrics."""

from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import asdict, dataclass, field

from .prefetch import DemandContext, TranslationPrefetcher
from .trace import TraceData
from .vm import PTE, PageTable


@dataclass
class TLBEntry:
    pte: PTE
    prefetched: bool
    used: bool = False


class LruTLB:
    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("TLB capacity must be positive")
        self.capacity = capacity
        self.entries: OrderedDict[tuple[int, int], TLBEntry] = OrderedDict()
        self.unused_prefetch_evictions = 0

    def lookup(self, key: tuple[int, int]) -> TLBEntry | None:
        entry = self.entries.get(key)
        if entry is not None:
            self.entries.move_to_end(key)
        return entry

    def insert(self, pte: PTE, prefetched: bool) -> None:
        key = pte.key
        if key in self.entries:
            entry = self.entries[key]
            entry.prefetched = entry.prefetched or prefetched
            self.entries.move_to_end(key)
            return
        if len(self.entries) >= self.capacity:
            _, victim = self.entries.popitem(last=False)
            if victim.prefetched and not victim.used:
                self.unused_prefetch_evictions += 1
        self.entries[key] = TLBEntry(pte=pte, prefetched=prefetched)


@dataclass(frozen=True)
class Walk:
    pte: PTE
    completion: int
    prefetched: bool


@dataclass
class SimulationMetrics:
    prefetcher: str
    operations: int = 0
    cycles: int = 0
    translation_stall_cycles: int = 0
    demand_requests: int = 0
    tlb_hits: int = 0
    tlb_misses: int = 0
    demand_walks: int = 0
    prefetches_issued: int = 0
    useful_prefetches: int = 0
    late_prefetches: int = 0
    unused_prefetches: int = 0
    page_requests_by_size: dict[str, int] = field(default_factory=dict)

    @property
    def accuracy(self) -> float:
        return self.useful_prefetches / self.prefetches_issued if self.prefetches_issued else 0.0

    @property
    def coverage(self) -> float:
        denominator = self.useful_prefetches + self.demand_walks
        return self.useful_prefetches / denominator if denominator else 0.0

    @property
    def timely_fraction(self) -> float:
        if not self.useful_prefetches:
            return 0.0
        return (self.useful_prefetches - self.late_prefetches) / self.useful_prefetches

    def to_json(self) -> dict:
        result = asdict(self)
        result.update(
            accuracy=self.accuracy,
            coverage=self.coverage,
            timely_fraction=self.timely_fraction,
        )
        return result


class TranslationSimulator:
    def __init__(
        self,
        trace: TraceData,
        *,
        tlb_entries: int = 64,
        walk_latency: int = 120,
        issue_gap: int = 8,
    ) -> None:
        if walk_latency <= 0 or issue_gap < 0:
            raise ValueError("invalid timing parameters")
        self.trace = trace
        self.page_table: PageTable = trace.page_table
        self.tlb_entries = tlb_entries
        self.walk_latency = walk_latency
        self.issue_gap = issue_gap

    def run(self, prefetcher: TranslationPrefetcher) -> SimulationMetrics:
        operations = self.trace.operations
        # Hardware predictors receive only architecturally visible fields.
        # Keep mb/kb and host pointers in the trace for offline validation, but
        # remove them from the predictor-facing decode stream.
        visible_operations = [
            {
                "event": operation["event"],
                "seq": operation["seq"],
                "pc": operation["pc"],
                "asid": operation["asid"],
                "cfg_id": operation["cfg_id"],
                "phase": operation["phase"],
                "first_k": operation["first_k"],
                "last_k": operation["last_k"],
                "valid_rows": operation["valid_rows"],
                "valid_cols": operation["valid_cols"],
                "matrix_va": operation["matrix_va"],
                "vector_va": operation["vector_va"],
                "result_va": operation["result_va"],
                "footprints": [
                    {
                        "operand": fp["operand"],
                        "access": fp["access"],
                        "va": fp["va"],
                        "length": fp["length"],
                        "required_now": fp["required_now"],
                    }
                    for fp in operation["footprints"]
                ],
            }
            for operation in operations
        ]
        prefetcher.reset()
        metrics = SimulationMetrics(prefetcher=prefetcher.name, operations=len(operations))
        tlb = LruTLB(self.tlb_entries)
        pending: dict[tuple[int, int], Walk] = {}
        current_cycle = 0
        used_prefetch_keys: set[tuple[int, int]] = set()
        page_counts: defaultdict[str, int] = defaultdict(int)

        def complete_until(cycle: int) -> None:
            ready = sorted(
                (walk for walk in pending.values() if walk.completion <= cycle),
                key=lambda walk: walk.completion,
            )
            for walk in ready:
                pending.pop(walk.pte.key, None)
                tlb.insert(walk.pte, prefetched=walk.prefetched)

        def issue_prefetch(pte: PTE) -> None:
            complete_until(current_cycle)
            if tlb.lookup(pte.key) is not None or pte.key in pending:
                return
            pending[pte.key] = Walk(pte, current_cycle + self.walk_latency, True)
            metrics.prefetches_issued += 1

        class API:
            def prefetch_interval(self, va: int, length: int) -> None:
                try:
                    pages = self_outer.page_table.cover(va, length)
                except KeyError:
                    return
                for page in pages:
                    issue_prefetch(page)

        self_outer = self
        api = API()

        for index, operation in enumerate(operations):
            complete_until(current_cycle)
            prefetcher.on_decode(index, visible_operations, api)

            required: list[tuple[PTE, str]] = []
            seen: set[tuple[int, int]] = set()
            for footprint in operation["footprints"]:
                if not footprint["required_now"]:
                    continue
                for pte in self.page_table.cover(int(footprint["va"]), int(footprint["length"])):
                    if pte.key not in seen:
                        required.append((pte, str(footprint["operand"])))
                        seen.add(pte.key)

            ready_cycle = current_cycle
            required_prefetched: set[tuple[int, int]] = set()
            late_keys: set[tuple[int, int]] = set()
            for pte, operand in required:
                metrics.demand_requests += 1
                page_counts[str(pte.page_size)] += 1
                entry = tlb.lookup(pte.key)
                if entry is not None:
                    metrics.tlb_hits += 1
                    if entry.prefetched and not entry.used:
                        required_prefetched.add(pte.key)
                    prefetcher.on_demand(
                        DemandContext(int(operation["pc"]), operand, pte.va_base, pte.page_size), api
                    )
                    continue

                metrics.tlb_misses += 1
                walk = pending.get(pte.key)
                if walk is None:
                    walk = Walk(pte, current_cycle + self.walk_latency, False)
                    pending[pte.key] = walk
                    metrics.demand_walks += 1
                elif walk.prefetched:
                    required_prefetched.add(pte.key)
                    if walk.completion > current_cycle:
                        late_keys.add(pte.key)
                ready_cycle = max(ready_cycle, walk.completion)
                prefetcher.on_demand(
                    DemandContext(int(operation["pc"]), operand, pte.va_base, pte.page_size), api
                )

            metrics.translation_stall_cycles += ready_cycle - current_cycle
            current_cycle = ready_cycle
            complete_until(current_cycle)
            for pte, _ in required:
                entry = tlb.lookup(pte.key)
                if entry is None:
                    raise RuntimeError("required translation was evicted before PIM launch")
                if pte.key in required_prefetched and pte.key not in used_prefetch_keys:
                    entry.used = True
                    used_prefetch_keys.add(pte.key)
                    metrics.useful_prefetches += 1
                    if pte.key in late_keys:
                        metrics.late_prefetches += 1
            current_cycle += self.issue_gap

        complete_until(1 << 62)
        resident_unused = sum(
            1 for entry in tlb.entries.values() if entry.prefetched and not entry.used
        )
        pending_unused = sum(1 for walk in pending.values() if walk.prefetched)
        metrics.unused_prefetches = (
            tlb.unused_prefetch_evictions + resident_unused + pending_unused
        )
        metrics.cycles = current_cycle
        metrics.page_requests_by_size = dict(sorted(page_counts.items(), key=lambda item: int(item[0])))
        return metrics
