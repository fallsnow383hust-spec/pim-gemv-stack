"""Controlled virtual-memory replay and mixed-page translation tables."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict, dataclass

from .model import AddressMode, PagePolicy

PAGE_4K = 4 * 1024
PAGE_2M = 2 * 1024 * 1024
PAGE_1G = 1024 * 1024 * 1024


def align_down(value: int, alignment: int) -> int:
    return value & ~(alignment - 1)


def align_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


@dataclass(frozen=True)
class Allocation:
    name: str
    host_va: int
    length: int
    va: int

    def offset_va(self, host_address: int) -> int:
        offset = host_address - self.host_va
        if offset < 0 or offset >= self.length:
            raise ValueError(f"address is outside allocation {self.name}")
        return self.va + offset


@dataclass(frozen=True)
class MappingSegment:
    allocation: str
    va_base: int
    length: int
    page_size: int
    pa_base: int

    def to_json(self) -> dict:
        value = asdict(self)
        value["va_hex"] = hex(self.va_base)
        value["pa_hex"] = hex(self.pa_base)
        return value


@dataclass(frozen=True)
class PTE:
    va_base: int
    pa_base: int
    page_size: int
    allocation: str

    @property
    def va_end(self) -> int:
        return self.va_base + self.page_size

    @property
    def key(self) -> tuple[int, int]:
        return self.va_base, self.page_size


class ReplayAddressAllocator:
    """Assign stable, controlled user VAs without allocating huge host pages."""

    def __init__(self, start: int = 0x1000_0000_0000) -> None:
        self._next = start

    def allocate(self, name: str, host_va: int, length: int, alignment: int) -> Allocation:
        va = align_up(self._next, alignment)
        self._next = va + align_up(max(length, 1), alignment) + alignment
        return Allocation(name=name, host_va=host_va, length=length, va=va)


def create_allocations(
    buffers: list[tuple[str, int, int]],
    *,
    address_mode: AddressMode,
    page_policy: PagePolicy,
) -> list[Allocation]:
    if address_mode == AddressMode.HOST:
        return [Allocation(name, host, length, host) for name, host, length in buffers]

    allocator = ReplayAddressAllocator()
    allocations: list[Allocation] = []
    for name, host, length in buffers:
        if page_policy == PagePolicy.GIGA_1G:
            alignment = PAGE_1G
        elif page_policy == PagePolicy.HUGE_2M:
            alignment = PAGE_2M
        elif page_policy == PagePolicy.MIXED and name == "weights":
            alignment = PAGE_1G if length >= PAGE_1G else PAGE_2M
        else:
            alignment = PAGE_4K
        allocations.append(allocator.allocate(name, host, length, alignment))
    return allocations


def _uniform_segment(allocation: Allocation, page_size: int, pa_base: int) -> list[MappingSegment]:
    base = align_down(allocation.va, page_size)
    end = align_up(allocation.va + allocation.length, page_size)
    return [MappingSegment(allocation.name, base, end - base, page_size, pa_base)]


def _mixed_segments(allocation: Allocation, pa_base: int) -> list[MappingSegment]:
    if allocation.name != "weights":
        return _uniform_segment(allocation, PAGE_4K, pa_base)

    cursor = allocation.va
    remaining = allocation.length
    segments: list[MappingSegment] = []
    physical = pa_base
    if cursor % PAGE_1G == 0:
        length_1g = (remaining // PAGE_1G) * PAGE_1G
        if length_1g:
            segments.append(MappingSegment(allocation.name, cursor, length_1g, PAGE_1G, physical))
            cursor += length_1g
            remaining -= length_1g
            physical += length_1g
    if cursor % PAGE_2M == 0:
        length_2m = (remaining // PAGE_2M) * PAGE_2M
        if length_2m:
            segments.append(MappingSegment(allocation.name, cursor, length_2m, PAGE_2M, physical))
            cursor += length_2m
            remaining -= length_2m
            physical += length_2m
    if remaining:
        length_4k = align_up(remaining, PAGE_4K)
        segments.append(MappingSegment(allocation.name, cursor, length_4k, PAGE_4K, physical))
    return segments


def create_mapping_segments(
    allocations: list[Allocation],
    page_policy: PagePolicy,
) -> list[MappingSegment]:
    segments: list[MappingSegment] = []
    next_pa = 0x8000_0000_0000
    for allocation in allocations:
        if page_policy == PagePolicy.BASE_4K:
            current = _uniform_segment(allocation, PAGE_4K, align_up(next_pa, PAGE_4K))
        elif page_policy == PagePolicy.HUGE_2M:
            current = _uniform_segment(allocation, PAGE_2M, align_up(next_pa, PAGE_2M))
        elif page_policy == PagePolicy.GIGA_1G:
            current = _uniform_segment(allocation, PAGE_1G, align_up(next_pa, PAGE_1G))
        elif page_policy == PagePolicy.MIXED:
            current = _mixed_segments(allocation, align_up(next_pa, PAGE_4K))
        else:
            raise ValueError(f"unsupported page policy: {page_policy}")
        segments.extend(current)
        next_pa = max(seg.pa_base + seg.length for seg in current) + PAGE_2M
    return segments


class PageTable:
    def __init__(self, segments: list[MappingSegment]) -> None:
        self.segments = segments
        entries: dict[tuple[int, int], PTE] = {}
        for seg in segments:
            if seg.length % seg.page_size:
                raise ValueError("mapping segment length must be page aligned")
            for offset in range(0, seg.length, seg.page_size):
                pte = PTE(
                    va_base=seg.va_base + offset,
                    pa_base=seg.pa_base + offset,
                    page_size=seg.page_size,
                    allocation=seg.allocation,
                )
                entries[pte.key] = pte
        self._entries = sorted(entries.values(), key=lambda item: item.va_base)
        self._starts = [item.va_base for item in self._entries]

    def translate(self, va: int) -> PTE:
        index = bisect_right(self._starts, va) - 1
        if index < 0:
            raise KeyError(f"unmapped virtual address {va:#x}")
        pte = self._entries[index]
        if va >= pte.va_end:
            raise KeyError(f"unmapped virtual address {va:#x}")
        return pte

    def cover(self, va: int, length: int) -> list[PTE]:
        if length <= 0:
            return []
        end = va + length
        cursor = va
        pages: list[PTE] = []
        seen: set[tuple[int, int]] = set()
        while cursor < end:
            pte = self.translate(cursor)
            if pte.key not in seen:
                pages.append(pte)
                seen.add(pte.key)
            cursor = min(end, pte.va_end)
        return pages


def x86_64_page_table_indices(va: int, page_size: int) -> dict[str, int | str | None]:
    """Decode canonical four-level radix indices for one virtual address.

    A 4 KiB translation terminates at PT, a 2 MiB translation at PD, and a
    1 GiB translation at PDP.  A 64-byte page-table cache line contains eight
    8-byte entries, so the terminal entry's line and slot are also reported.
    """

    indices = {
        "pml4": (va >> 39) & 0x1FF,
        "pdp": (va >> 30) & 0x1FF,
        "pd": (va >> 21) & 0x1FF,
        "pt": (va >> 12) & 0x1FF,
    }
    if page_size == PAGE_4K:
        terminal_level = "PT"
        terminal_index = indices["pt"]
    elif page_size == PAGE_2M:
        terminal_level = "PD"
        terminal_index = indices["pd"]
    elif page_size == PAGE_1G:
        terminal_level = "PDP"
        terminal_index = indices["pdp"]
    else:
        raise ValueError(f"unsupported x86-64 page size: {page_size}")
    return {
        **indices,
        "terminal_level": terminal_level,
        "terminal_index": terminal_index,
        "terminal_pte_line": terminal_index // 8,
        "terminal_pte_slot": terminal_index % 8,
    }


def page_interval_record(pte: PTE, va: int, length: int) -> dict:
    """Describe the byte intersection between an interval and one PTE."""

    start = max(va, pte.va_base)
    end = min(va + length, pte.va_end)
    if start >= end:
        raise ValueError("interval does not intersect PTE")
    return {
        "allocation": pte.allocation,
        "va_base": pte.va_base,
        "va_base_hex": hex(pte.va_base),
        "pa_base": pte.pa_base,
        "pa_base_hex": hex(pte.pa_base),
        "page_size": pte.page_size,
        "vpn": pte.va_base // pte.page_size,
        "vpn_4k": pte.va_base // PAGE_4K,
        "pfn": pte.pa_base // pte.page_size,
        "access_va": start,
        "access_va_hex": hex(start),
        "page_offset": start - pte.va_base,
        "bytes": end - start,
        "page_table": x86_64_page_table_indices(start, pte.page_size),
    }
