#!/usr/bin/env python3
"""Analyze PC+matrix-role base streams and hypothetical tile expansion.

This is a trace-only semantic analysis: it does not issue prefetches or model
timing.  The VPN predictor exactly matches Stage 5.6 training.  A full-byte
base predictor is evaluated alongside it to expose page-offset information
that a future layout-aware tile expander would need.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Callable


PAGE = 4096
TRANSFER = 64
DISTANCES = (1, 2, 4, 8)


@dataclass(frozen=True)
class Event:
    matrix: int
    vector: int
    stride: int
    outputs: int
    invocation: int
    kb: int
    mb: int

    @property
    def vpn(self) -> int:
        return self.matrix // PAGE

    @property
    def offset(self) -> int:
        return self.matrix % PAGE


def operand_pages(base: int, stride: int, count: int) -> set[int]:
    pages: set[int] = set()
    for index in range(count):
        address = base + index * stride
        pages.add(address // PAGE)
        pages.add((address + TRANSFER - 1) // PAGE)
    return pages


def vector_pages(event: Event) -> set[int]:
    return {event.vector // PAGE, (event.vector + TRANSFER - 1) // PAGE}


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_streams(path: Path) -> tuple[dict[tuple[int, int], list[Event]], dict]:
    streams: dict[tuple[int, int], list[Event]] = defaultdict(list)
    configs = Counter()
    offsets = Counter()
    layouts = Counter()
    with path.open("r", encoding="utf-8") as stream:
        header = json.loads(stream.readline())
        mapping = json.loads(stream.readline())
        if header.get("schema") != "pim-mixed-trace-v9" or mapping.get("event") != "VM_MAP":
            raise ValueError("expected a v9 mixed trace with immediate VM_MAP")
        for line in stream:
            if '"event": "PIM_OP"' not in line and '"event":"PIM_OP"' not in line:
                continue
            record = json.loads(line)
            event = Event(
                matrix=int(record["matrix_va"]),
                vector=int(record["vector_va"]),
                stride=int(record["matrix_column_stride_bytes"]),
                outputs=int(record["valid_outputs"]),
                invocation=int(record.get("invocation_id", -1)),
                kb=int(record.get("kb", -1)),
                mb=int(record.get("mb", -1)),
            )
            streams[(int(record.get("asid", 0)), int(record["pc"]))].append(event)
            configs[(event.stride, event.outputs)] += 1
            offsets[event.offset] += 1
            layouts[record.get("matrix_layout", "unknown")] += 1
    metadata = {
        "header": header,
        "mapped_segments": len(mapping.get("segments", [])),
        "configurations": [{"stride": key[0], "outputs": key[1], "events": value}
                           for key, value in configs.most_common()],
        "page_offsets": [{"offset": key, "events": value} for key, value in offsets.most_common()],
        "layouts": dict(layouts),
    }
    return streams, metadata


def analyze_policy(events: list[Event], distance: int, value: Callable[[Event], int],
                   mode: str) -> dict:
    stats = Counter()
    deltas = Counter()
    previous = None
    prior_delta = 0
    confidence = 0
    for index, event in enumerate(events):
        current = value(event)
        stats["observations"] += 1
        if previous is None:
            previous = current
            continue
        delta = current - previous
        confidence = min(3, confidence + 1) if delta == prior_delta else 1
        prior_delta = delta
        previous = current
        if confidence < 2:
            continue
        predicted_value = current + delta * distance
        stats["raw_predictions"] += 1
        deltas[delta] += 1
        if mode == "vpn":
            predicted_vpn = predicted_value
            predicted_matrix = predicted_vpn * PAGE + event.offset
        else:
            predicted_matrix = predicted_value
            predicted_vpn = predicted_matrix // PAGE

        current_matrix_pages = operand_pages(event.matrix, event.stride, event.outputs)
        current_known = current_matrix_pages | vector_pages(event)
        if predicted_vpn in current_known:
            stats["base_page_in_current_known"] += 1
        if predicted_vpn in current_matrix_pages:
            stats["base_page_in_current_matrix"] += 1
        if predicted_vpn in vector_pages(event):
            stats["base_page_in_current_vector"] += 1
        if predicted_vpn == event.vpn:
            stats["base_page_is_current_base"] += 1

        target_index = index + distance
        if target_index >= len(events):
            stats["unresolved"] += 1
            continue
        target = events[target_index]
        stats["evaluated"] += 1
        page_correct = predicted_vpn == target.vpn
        byte_correct = predicted_matrix == target.matrix
        same_invocation = event.invocation == target.invocation
        same_kb = event.kb == target.kb
        same_mb = event.mb == target.mb
        stats["base_page_correct"] += page_correct
        stats["base_byte_correct"] += byte_correct
        stats["offset_correct"] += event.offset == target.offset
        stats["config_correct"] += ((event.stride, event.outputs) ==
                                    (target.stride, target.outputs))
        for label, condition in (("same_invocation", same_invocation),
                                 ("same_kb", same_kb), ("same_mb", same_mb)):
            bucket = label if condition else label.replace("same_", "cross_")
            stats[f"{bucket}_evaluated"] += 1
            stats[f"{bucket}_page_correct"] += page_correct
            stats[f"{bucket}_byte_correct"] += byte_correct

        predicted_pages = operand_pages(predicted_matrix, event.stride, event.outputs)
        actual_pages = operand_pages(target.matrix, target.stride, target.outputs)
        intersection = predicted_pages & actual_pages
        stats["predicted_tile_pages"] += len(predicted_pages)
        stats["actual_tile_pages"] += len(actual_pages)
        stats["tile_true_positive_pages"] += len(intersection)
        stats["tile_false_positive_pages"] += len(predicted_pages - actual_pages)

        novel_predicted = predicted_pages - current_known
        novel_actual = actual_pages - current_known
        novel_intersection = novel_predicted & novel_actual
        stats["novel_predicted_pages"] += len(novel_predicted)
        stats["novel_actual_pages"] += len(novel_actual)
        stats["novel_true_positive_pages"] += len(novel_intersection)
        stats["novel_false_positive_pages"] += len(novel_predicted - actual_pages)
        stats["events_with_novel_prediction"] += bool(novel_predicted)
        stats["events_with_novel_true_positive"] += bool(novel_intersection)
        stats["future_pages_already_current"] += len(actual_pages & current_known)
        if byte_correct:
            stats["byte_correct_predicted_pages"] += len(predicted_pages)
            stats["byte_correct_actual_pages"] += len(actual_pages)
            stats["byte_correct_tile_true_positive_pages"] += len(intersection)
            stats["byte_correct_novel_predicted_pages"] += len(novel_predicted)
            stats["byte_correct_novel_actual_pages"] += len(novel_actual)
            stats["byte_correct_novel_true_positive_pages"] += len(novel_intersection)

    result = dict(stats)
    result.update({
        "raw_coverage": ratio(stats["raw_predictions"], stats["observations"]),
        "base_page_accuracy": ratio(stats["base_page_correct"], stats["evaluated"]),
        "base_byte_accuracy": ratio(stats["base_byte_correct"], stats["evaluated"]),
        "offset_stability": ratio(stats["offset_correct"], stats["evaluated"]),
        "configuration_stability": ratio(stats["config_correct"], stats["evaluated"]),
        "base_sibling_rate": ratio(stats["base_page_in_current_known"], stats["raw_predictions"]),
        "tile_page_precision": ratio(stats["tile_true_positive_pages"], stats["predicted_tile_pages"]),
        "tile_page_recall": ratio(stats["tile_true_positive_pages"], stats["actual_tile_pages"]),
        "novel_page_precision": ratio(stats["novel_true_positive_pages"], stats["novel_predicted_pages"]),
        "novel_page_recall": ratio(stats["novel_true_positive_pages"], stats["novel_actual_pages"]),
        "novel_prediction_event_coverage": ratio(stats["events_with_novel_prediction"], stats["evaluated"]),
        "novel_true_positive_event_coverage": ratio(stats["events_with_novel_true_positive"], stats["evaluated"]),
        "same_invocation_page_accuracy": ratio(stats["same_invocation_page_correct"],
                                                stats["same_invocation_evaluated"]),
        "same_invocation_byte_accuracy": ratio(stats["same_invocation_byte_correct"],
                                                stats["same_invocation_evaluated"]),
        "cross_invocation_page_accuracy": ratio(stats["cross_invocation_page_correct"],
                                                 stats["cross_invocation_evaluated"]),
        "cross_invocation_byte_accuracy": ratio(stats["cross_invocation_byte_correct"],
                                                 stats["cross_invocation_evaluated"]),
        "byte_correct_tile_precision": ratio(stats["byte_correct_tile_true_positive_pages"],
                                             stats["byte_correct_predicted_pages"]),
        "byte_correct_tile_recall": ratio(stats["byte_correct_tile_true_positive_pages"],
                                          stats["byte_correct_actual_pages"]),
        "byte_correct_novel_precision": ratio(stats["byte_correct_novel_true_positive_pages"],
                                              stats["byte_correct_novel_predicted_pages"]),
        "byte_correct_novel_recall": ratio(stats["byte_correct_novel_true_positive_pages"],
                                           stats["byte_correct_novel_actual_pages"]),
        "top_training_deltas": [{"delta": key, "predictions": count}
                                for key, count in deltas.most_common(16)],
    })
    return result


def merge(parts: list[dict]) -> dict:
    additive = Counter()
    delta_counts = Counter()
    for part in parts:
        for key, value in part.items():
            if isinstance(value, int):
                additive[key] += value
        for item in part["top_training_deltas"]:
            delta_counts[item["delta"]] += item["predictions"]
    result = dict(additive)
    result.update({
        "raw_coverage": ratio(additive["raw_predictions"], additive["observations"]),
        "base_page_accuracy": ratio(additive["base_page_correct"], additive["evaluated"]),
        "base_byte_accuracy": ratio(additive["base_byte_correct"], additive["evaluated"]),
        "offset_stability": ratio(additive["offset_correct"], additive["evaluated"]),
        "configuration_stability": ratio(additive["config_correct"], additive["evaluated"]),
        "base_sibling_rate": ratio(additive["base_page_in_current_known"], additive["raw_predictions"]),
        "tile_page_precision": ratio(additive["tile_true_positive_pages"], additive["predicted_tile_pages"]),
        "tile_page_recall": ratio(additive["tile_true_positive_pages"], additive["actual_tile_pages"]),
        "novel_page_precision": ratio(additive["novel_true_positive_pages"], additive["novel_predicted_pages"]),
        "novel_page_recall": ratio(additive["novel_true_positive_pages"], additive["novel_actual_pages"]),
        "novel_prediction_event_coverage": ratio(additive["events_with_novel_prediction"], additive["evaluated"]),
        "novel_true_positive_event_coverage": ratio(additive["events_with_novel_true_positive"], additive["evaluated"]),
        "same_invocation_page_accuracy": ratio(additive["same_invocation_page_correct"],
                                                additive["same_invocation_evaluated"]),
        "same_invocation_byte_accuracy": ratio(additive["same_invocation_byte_correct"],
                                                additive["same_invocation_evaluated"]),
        "cross_invocation_page_accuracy": ratio(additive["cross_invocation_page_correct"],
                                                 additive["cross_invocation_evaluated"]),
        "cross_invocation_byte_accuracy": ratio(additive["cross_invocation_byte_correct"],
                                                 additive["cross_invocation_evaluated"]),
        "byte_correct_tile_precision": ratio(additive["byte_correct_tile_true_positive_pages"],
                                             additive["byte_correct_predicted_pages"]),
        "byte_correct_tile_recall": ratio(additive["byte_correct_tile_true_positive_pages"],
                                          additive["byte_correct_actual_pages"]),
        "byte_correct_novel_precision": ratio(additive["byte_correct_novel_true_positive_pages"],
                                              additive["byte_correct_novel_predicted_pages"]),
        "byte_correct_novel_recall": ratio(additive["byte_correct_novel_true_positive_pages"],
                                           additive["byte_correct_novel_actual_pages"]),
        "top_training_deltas": [{"delta": key, "predictions": count}
                                for key, count in delta_counts.most_common(16)],
    })
    return result


def analyze(trace: Path) -> dict:
    streams, metadata = load_streams(trace)
    if not streams:
        raise ValueError("trace contains no PIM_OP records")
    result = {
        "schema": "pim-stage56-matrix-stream-analysis-v1",
        "trace": {"path": str(trace), "bytes": trace.stat().st_size, "sha256": sha256(trace)},
        "pim_events": sum(map(len, streams.values())),
        "pc_role_streams": len(streams),
        **metadata,
        "distances": {},
    }
    per_pc = []
    for (asid, pc), events in sorted(streams.items()):
        d1 = analyze_policy(events, 1, lambda event: event.vpn, "vpn")
        per_pc.append({
            "asid": asid, "pc": pc, "pc_hex": hex(pc), "events": len(events),
            "distinct_base_pages": len({event.vpn for event in events}),
            "distinct_page_offsets": len({event.offset for event in events}),
            "vpn_d1_raw": d1["raw_predictions"],
            "vpn_d1_accuracy": d1["base_page_accuracy"],
            "vpn_d1_sibling_rate": d1["base_sibling_rate"],
            "vpn_d1_top_deltas": d1["top_training_deltas"][:8],
        })
    result["per_pc"] = per_pc
    for distance in DISTANCES:
        vpn_parts = [analyze_policy(events, distance, lambda event: event.vpn, "vpn")
                     for events in streams.values()]
        byte_parts = [analyze_policy(events, distance, lambda event: event.matrix, "byte")
                      for events in streams.values()]
        result["distances"][str(distance)] = {
            "vpn_stride": merge(vpn_parts),
            "byte_stride": merge(byte_parts),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = analyze(args.trace.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "pim_events": result["pim_events"],
        "pc_role_streams": result["pc_role_streams"],
        "output": str(args.output),
    }))


if __name__ == "__main__":
    main()
