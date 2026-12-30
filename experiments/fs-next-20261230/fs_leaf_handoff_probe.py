"""Native Linux FS timing gate for the x86 shared walker and Leaf-Handoff."""

import argparse
import json
from pathlib import Path

import m5
from m5.objects import Bridge, Cache, L2XBar, X86PagetableWalker
from gem5.components.boards.x86_board import X86Board
from gem5.components.cachehierarchies.classic.caches.l1dcache import L1DCache
from gem5.components.cachehierarchies.classic.caches.l1icache import L1ICache
from gem5.components.cachehierarchies.classic.caches.l2cache import L2Cache
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (  # noqa: E501
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.components.memory.single_channel import SingleChannelDDR4_2400
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_switchable_processor import (
    SimpleSwitchableProcessor,
)
from gem5.isas import ISA
from gem5.resources.resource import DiskImageResource, KernelResource
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator


PROFILES = ((8, 16, 4), (8, 16, 8), (8, 16, 16), (16, 32, 8))


class LeafCacheHierarchy(PrivateL1PrivateL2CacheHierarchy):
    """Wires both CPU caches and the research walker through L2 and LLC."""

    def __init__(self, timing_core, pressure):
        super().__init__("32KiB", "32KiB", "256KiB")
        self._timing_core = timing_core
        self._pressure = pressure

    def incorporate_cache(self, board):
        board.connect_system_port(self.membus.cpu_side_ports)
        for _, port in board.get_mem_ports():
            self.membus.mem_side_ports = port

        [cpu] = board.get_processor().get_cores()
        self.l2buses = [L2XBar()]
        l2bus = self.l2buses[0]
        llc = self.add_root_child(
            "llc",
            Cache(
                size="2MiB", assoc=16, tag_latency=16, data_latency=16,
                response_latency=2, mshrs=32, tgts_per_mshr=16,
            ),
        )
        l2 = llc.add_child("l2", L2Cache(size=self._l2_size))
        l1i = l2.add_child("l1i", L1ICache(size=self._l1i_size))
        l1d = l2.add_child("l1d", L1DCache(size=self._l1d_size))
        l2bus.mem_side_ports = l2.cache.cpu_side
        l2.cache.mem_side = llc.cache.cpu_side
        llc.cache.mem_side = self.membus.cpu_side_ports
        l1i.cache.mem_side = l2bus.cpu_side_ports
        l1d.cache.mem_side = l2bus.cpu_side_ports
        cpu.connect_icache(l1i.cache.cpu_side)
        cpu.connect_dcache(l1d.cache.cpu_side)
        self._connect_table_walker(0, cpu)
        walker = self._timing_core.get_simobject().mmu.research_walker
        if self._pressure:
            self.ptw_bridge = Bridge(delay="8ns", req_size=1, resp_size=1)
            walker.port = self.ptw_bridge.cpu_side_port
            self.ptw_bridge.mem_side_port = l2bus.cpu_side_ports
        else:
            walker.port = l2bus.cpu_side_ports
        self.pt_base_pf = X86PagetableWalker(pwq_entries=0)
        self.pt_base_pf.port = l2bus.cpu_side_ports
        cpu.connect_interrupt(
            self.membus.mem_side_ports, self.membus.cpu_side_ports
        )
        if board.has_coherent_io():
            self._setup_io_cache(board)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--disk", required=True)
    parser.add_argument(
        "--profile", choices=[f"{m}{i}" for i in range(4) for m in "BP"],
        default="B1",
    )
    parser.add_argument("--pressure", action="store_true")
    parser.add_argument("--walk-log", action="store_true")
    parser.add_argument("--max-ticks", type=int, default=120_000_000_000_000)
    args = parser.parse_args()
    dtlb, stlb, pwq = PROFILES[int(args.profile[1])]
    handoff = args.profile[0] == "P"

    processor = SimpleSwitchableProcessor(
        starting_core_type=CPUTypes.ATOMIC, switch_core_type=CPUTypes.O3,
        num_cores=1, isa=ISA.X86, clk_freq="2GHz",
    )
    timing_core = next(
        core for core in processor._all_cores()
        if core.get_type() == CPUTypes.O3
    )
    cpu = timing_core.get_simobject()
    cpu.numPhysFloatRegs = 512
    cpu.numROBEntries = 192
    mmu = cpu.mmu
    walker = X86PagetableWalker(
        pwq_entries=pwq, stlb_entries=1536, stlb_ways=12,
        stlb_mshrs=stlb, stlb_latency=8,
        pwc_entries=[4, 8, 32], pwc_latency=2,
        walk_issue_width=1, pte_issue_width=1, pte_decode_width=1,
        pte_response_entries=2, enable_leaf_handoff=handoff,
    )
    mmu.research_walker = walker
    for tlb, misses in ((mmu.itb, 8), (mmu.dtb, dtlb)):
        tlb.size = 64
        tlb.ways = 4
        tlb.research_mshrs = misses
        tlb.research_walker = walker

    board = X86Board(
        clk_freq="2GHz", processor=processor,
        memory=SingleChannelDDR4_2400(size="512MiB"),
        cache_hierarchy=LeafCacheHierarchy(timing_core, args.pressure),
    )
    board.set_kernel_disk_workload(
        kernel=KernelResource(local_path=args.kernel),
        disk_image=DiskImageResource(local_path=args.disk, root_partition=""),
        kernel_args=[
            "earlyprintk=ttyS0", "console=ttyS0,115200", "root=/dev/hda", "rw",
            "init=/init", "lpj=7999923", "nokaslr", "nopcid", "maxcpus=1",
            "loglevel=6", "panic=-1",
        ],
    )
    out = Path(m5.options.outdir)
    events = []

    def handler():
        events.append(dict(name="boot_ready", tick=m5.curTick()))
        processor.switch()
        assert processor.get_cores()[0].get_type() == CPUTypes.O3
        if args.walk_log:
            m5.debug.flags["PageTableWalker"].enable()
        events.append(dict(name="o3_started", tick=m5.curTick()))
        yield False

        m5.stats.dump()
        events.append(dict(name="warmup_complete", tick=m5.curTick()))
        m5.stats.reset()
        yield False

        events.append(dict(name="measurement_complete", tick=m5.curTick()))
        m5.stats.dump()
        yield True

    simulator = Simulator(board=board, on_exit_event={ExitEvent.EXIT: handler()})
    simulator.run(max_ticks=args.max_ticks)
    result = {
        "profile": args.profile,
        "pressure_bridge": args.pressure,
        "full_system": board.is_fullsystem(),
        "walker": walker.path(),
        "events": events,
        "exit_cause": simulator.get_last_exit_event_cause(),
        "exit_code": simulator.get_last_exit_event_code(),
    }
    (out / "fs-exit.json").write_text(json.dumps(result, indent=2) + "\n")
    assert result["full_system"] and result["exit_code"] == 0, result
    assert len(events) == 4 and events[-1]["name"] == "measurement_complete"
    m5.drain()
    result["drained"] = True
    (out / "fs-exit.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__m5_main__":
    main()
