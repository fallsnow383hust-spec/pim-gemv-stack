# W16 Ideal and Lossless Issue

The incremental patch starts from the verified fs-pt-bypass-20261228-v2 source overlay. It changes the x86 Walker only. The build manifest records before and after hashes. The L2 ideal access handler, extra SoftPF endpoint, guest images, DP training and STLB query are unchanged. The historical branch contains the parent patch and its reproduction instructions.

## Modes

All runs use PIM_FS_PREDICTOR=dp. The legacy DP flag stays zero. PIM_FS_BP_SIZE=8, BP_W=16 and BP_FIFO=4 (all options have the PIM_FS_ prefix). Existing filters run first. When STLB tracking is full or the 16-entry candidate queue is full, a hit in the 8-entry PT table with a valid physical line consumes that proposal. Other proposals follow normal DP policy. Neither mode creates completed translations or extra training events.

- BP_IDEAL=4, BP_LOSSLESS=0 grants the next eligible normal leaf read to the same epoch, context, CR3, NX and VPN. No sibling sharing. The unbounded simulator set coalesces duplicate live grants. A failed Walker send leaves the grant in place. Successful leaf issue, terminal cleanup and invalidation remove grants. The existing L2 model returns coherent bytes with L2 hit timing under normal admission and interconnect constraints. No speculative SoftPF traffic or artificial L2 tag allocation.
- BP_IDEAL=0, BP_LOSSLESS=1 checks the previous four accepted lines and coalesces unsent physical lines in an unbounded FIFO. One attempt per edge follows ordinary Walker issue. On rejection the same address remains at the head until recvReqRetry reopens the endpoint. The next attempt creates a new SoftPFReq. MMU invalidation cancels pending entries. An accepted hint can still be too late, redundant, or evicted. There is no change to actual L2 capacity or service.
- Both zero is restricted to the key replay of the prior real W16.

## Evidence

On the original server the experiments folder under a fresh run root contains the exact eight files in scripts.json. Run build.py on CPU 24 from that root, then dispatch.py on CPU 16 under the service limits. The scheduler issues three key checks, Qwen and Mixtral ideal, then Qwen and Mixtral lossless. Each simulation has a single CPU, 10 GiB, no swap and 7,100 s. A 32 GiB RAM and disk reserve is enforced. Building or restoring requires the prior private server tree and sealed checkpoints.

From either repository run the following offline with Python 3.11 or newer.

```sh
python3 -B experiments/fs-w16-20261229/review.py evidence/20261229/fs-w16
```

This verifies the published CSV from the three archived stats bundles on Dec 27, 28 and 29. It checks the first dump against measurement ticks and retirement counts, DMA, training, model parameters, checkpoint, numeric receipt and single-source build differences. The key tests compare 327,680 committed FP32 values with the old control on the server. The bundles contain the hashes and measured maximum errors. The full layers compare the guest PASS transcript with the verified reference. The binary payloads are excluded.

A statistics reset does not clear grants or queued lines. Report queue_roi_delta as the net change over this window. bp_sent_after_leaf counts accepted hints with at least one successful ordinary leaf issue to that physical line while queued, including speculative walks and same-edge issues before the hint. bp_sent_after_demand restricts the observation to walks with demand at issue time. These events say nothing about potential benefits to later readers. bp_retry_attempts counts refusals, potentially many per line. Cycle savings are positive for a faster run. The CSV reports throughput and cycle reductions against H8+DP and a separate comparison against the old W16 for each workload.
