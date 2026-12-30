"""PWQ-4/16 file-backed workloads in native x86 Linux FS."""

import argparse
import json
import os
import sys
from pathlib import Path

import m5
from m5.objects import PimEngine, X86PagetableWalker
from gem5.components.boards.x86_board import X86Board
from gem5.components.memory.single_channel import SingleChannelDDR4_2400
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_switchable_processor import (
    SimpleSwitchableProcessor,
)
from gem5.isas import ISA
from gem5.resources.resource import DiskImageResource, KernelResource
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fs_leaf_handoff_probe import LeafCacheHierarchy, PROFILES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--disk", required=True)
    parser.add_argument("--payload", required=True)
    parser.add_argument("--profile", choices=("B0", "C0", "P0", "X0", "O0"), required=True)
    parser.add_argument("--workload", choices=("gemv", "layer"), default="gemv")
    parser.add_argument("--operand-model", choices=("timed", "local"), default="timed")
    parser.add_argument("--checkpoint-dir", type=Path, required=True)
    parser.add_argument("--save-input", action="store_true")
    args = parser.parse_args()
    restoring = not args.save_input
    os.environ.setdefault("PIM_FS_EARLY_TRANSLATE", "1")
    assert os.environ["PIM_FS_EARLY_TRANSLATE"] in ("0", "1")
    os.environ["PIM_FS_MATRIX_L1_ORACLE"] = "1" if args.profile == "O0" else "0"
    os.environ["PIM_FS_L1_COMPRESSION"] = "1" if args.profile in ("C0", "X0") else "0"
    full_layer = args.workload == "layer"
    if full_layer and (args.operand_model != "local" or args.profile == "O0"):
        parser.error("The native layer uses local operands and the four paired profiles")
    out = Path(m5.options.outdir)
    dtlb, stlb, pwq = PROFILES[0]
    dtlb = int(os.environ["PIM_FS_DTLB_MSHRS"])
    stlb = int(os.environ["PIM_FS_STLB_MSHRS"])
    pwq = int(os.environ["PIM_FS_PWQ"])
    thp = os.environ["PIM_FS_THP"]
    assert thp == "1" and full_layer and (dtlb,stlb)==(8,16)
    dp = os.environ.get("PIM_FS_PREDICTOR", "")
    spp = int(os.environ["PIM_FS_SPP"])
    oracle = int(os.environ["PIM_FS_STLB_ORACLE"])
    assert (args.profile, pwq, dp, spp, oracle) in (
        ("P0",4,"",0,0), ("P0",4,"dp",0,0), ("P0",4,"",1,0),
        ("B0",16,"dp",0,0), ("B0",4,"",0,0), ("B0",4,"",0,1))
    assert all(os.environ["PIM_FS_"+k]=="0" for k in (
        "PLT","DP","DP_LATE_ORACLE","L1_COMPRESSION","SBFP","MATRIX_L1_ORACLE"))

    processor = SimpleSwitchableProcessor(
        starting_core_type=CPUTypes.ATOMIC, switch_core_type=CPUTypes.O3,
        num_cores=1, isa=ISA.X86, clk_freq="3.5GHz",
    )
    timing_core = next(
        core for core in processor._all_cores() if core.get_type() == CPUTypes.O3
    )
    cpu = timing_core.get_simobject()
    cpu.numPhysFloatRegs = 512
    cpu.numROBEntries = 192
    mmu = cpu.mmu
    walker = X86PagetableWalker(
        pwq_entries=pwq, stlb_entries=1536, stlb_ways=12,
        stlb_mshrs=stlb, stlb_latency=8, pwc_entries=[4, 8, 32],
        pwc_latency=2, walk_issue_width=1, pte_issue_width=1,
        pte_decode_width=1, pte_response_entries=2,
        enable_leaf_handoff=(args.profile in ("P0", "X0")),
    )
    mmu.research_walker = walker
    for tlb, misses in ((mmu.itb, 8), (mmu.dtb, dtlb)):
        tlb.size = 64
        tlb.ways = 4
        tlb.research_mshrs = misses
        tlb.research_walker = walker

    cache = LeafCacheHierarchy(timing_core, False)
    board = X86Board(
        clk_freq="3.5GHz", processor=processor,
        memory=SingleChannelDDR4_2400(size="8GiB"),
        cache_hierarchy=cache,
    )
    board.pim_engine = PimEngine(
        native_fs=True, queue_entries=64, translation_slots=32, translation_width=2,
        data_mshrs=0 if args.operand_model == "local" else 4,
        data_width=0 if args.operand_model == "local" else 1,
        engines=4, compute_latency=96,
        initiation_interval=96, audit_records=128,
        result_file=str(out / "pim-engine.json"),
    )
    cpu.pim_engine = board.pim_engine
    board.pim_engine.data_port = cache.membus.cpu_side_ports
    board.set_kernel_disk_workload(
        kernel=KernelResource(local_path=args.kernel),
        disk_image=DiskImageResource(local_path=args.disk, root_partition=""),
        readfile=args.payload,
        checkpoint=args.checkpoint_dir if restoring else None,
        kernel_args=[
            "earlyprintk=ttyS0", "console=ttyS0,115200", "root=/dev/hda", "ro",
            "init=/init", "lpj=7999923", "nokaslr", "nopcid", "maxcpus=1",
            "loglevel=6", "panic=-1",
            "transparent_hugepage=always",
        ],
    )

    events = []

    def record(phase):
        events.append(dict(name=phase, tick=m5.curTick()))
        (out / "fs-events.json").write_text(json.dumps(events, indent=2) + "\n")

    def snapshot(phase):
        board.pim_engine.dump()
        (out / f"pim-{phase}.json").write_bytes((out / "pim-engine.json").read_bytes())

    def handler():
        if not restoring:
            record("input_ready")
            yield True
            return
        record("warmup_complete")
        snapshot("warmup")
        m5.stats.reset()
        yield False

        record("measurement_complete")
        m5.stats.dump()
        snapshot("roi")
        yield False

        record("numeric_check_complete")
        yield True

    simulator = Simulator(board=board, on_exit_event={ExitEvent.EXIT: handler()})
    if restoring:
        # The saved m5_exit is already consumed. Switch exactly once here.
        simulator._instantiate()
        meta = json.loads((args.checkpoint_dir / "input.json").read_text())
        assert m5.curTick() == meta["tick"]
        record("input_ready")
        # Run gem5's startup hooks while O3 is still switched out. Switching
        # before startup enters Fetch::startupStage twice on the restored CPU.
        boundary = m5.simulate(0)
        assert "limit reached" in boundary.getCause(), boundary.getCause()
        assert m5.curTick() == meta["tick"]
        processor.switch()
        assert processor.get_cores()[0].get_type() == CPUTypes.O3
        record("o3_started")
    simulator.run(max_ticks=120_000_000_000_000)
    if not restoring:
        assert simulator.get_last_exit_event_code() == 0 and len(events) == 1
        simulator.save_checkpoint(args.checkpoint_dir)
        assert (args.checkpoint_dir / "m5.cpt").is_file()
        (args.checkpoint_dir / "input.json").write_text(json.dumps(
            dict(tick=m5.curTick(), input_exit_tick=events[0]["tick"])))
        return
    code = simulator.get_last_exit_event_code()
    assert board.is_fullsystem() and code == 0 and len(events) == 5, (
        code, events, simulator.get_last_exit_event_cause()
    )
    m5.drain()
    (out / "fs-exit.json").write_text(json.dumps(dict(
        profile=args.profile, operand_model=args.operand_model, workload=args.workload,
        full_system=True, drained=True, walker=walker.path(),
        events=events, exit_code=code,
    ), indent=2) + "\n")


if __name__ == "__m5_main__":
    main()
