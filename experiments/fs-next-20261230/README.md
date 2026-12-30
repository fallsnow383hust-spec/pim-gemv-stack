# Standalone Next Page with Leaf Handoff

From the repository root, run the read-only verification with Python 3.11 or newer.

```sh
python3 -B experiments/fs-next-20261230/verify.py evidence/20261230/fs-next
```

The verifier checks the scripts against the archived build and run manifests, the two numerical smoke checks, the original H8 ROI and both new full-layer measurements. It compares checkpoint, kernel, layout, guest output, PIM work, timing boundaries, memory traffic and queue statistics, and rebuilds all three tables in memory. Warmup uses one complete layer. Its simulated duration depends on the active policy.

## Mechanism

The patch is relative to [the previous DP+NPP build](../fs-sw-20261230/npp/). The existing PIM matrix translation submission callback observes user virtual addresses before DTLB lookup. Only the threshold changes between the new arms, from zero (next) to 3584 bytes (tail). Both propose exactly one virtual page ahead. The proposal register, normal duplicate checks, queue and one prefetch start per cycle are unchanged. A later address in the same page can try again if the proposal was lost. No future addresses or last-page identity are supplied to the predictor.

PIM_FS_PREDICTOR is empty and PIM_FS_DP and PIM_FS_SPP are zero. The shared queue, marked fills and transport counters retain the historical internal name spp. Neither DP nor SPP receives observations or advances a prediction path. The script rejects unexpected training, predicted VPNs, PTE warming or non-NPP enqueue events.

## Server provenance

The isolated run directory holds experiments/ with these scripts, plus build and output directories. build.py requires the pinned gem5 build tree, parent NPP objects and saved link plans. It applies measurement.patch to the parent copy, checks sources.json and relinks the Walker. dispatch.py gate runs the two key samples. dispatch.py batch verifies them before the two full-layer restores. run.py inherits the common launch template and checks every baseline parameter against moe-b-H8. The template's reference_elf is for the instrumentation lineage. All speedups use the H8 receipt in the archive.

verify_events.py joins matrix submission to Next Page proposal, enqueue, launch, response and first consumption using command ID, VPN, slot and generation. The archived result.json files include event counts and offsets. Large event streams, models and checkpoints are retained on the server. origin.csv separates proposals originating inside a column from those in its final page. lead_p50 counts core cycles between the successful proposal and timely first use. by-row.csv groups consumption by matrix height and row offset. Labels describing column bounds are for offline counting only.

line_check.py joins each first-row miss Q with its normal leaf issue L and return R, grouping by physical PTE line and event order within the ROI. A prefetch may still be in flight when the demand leaf issues. The first-row span runs from the first matrix command's address event to the fourth command's retirement. Remaining time runs to that stripe's last retirement. Other is the signed residual. This is a time partition for diagnosis, not a critical-path attribution. The server logged line-check.json after both runs. The verifier checks the aggregates and exports first-row.csv.
