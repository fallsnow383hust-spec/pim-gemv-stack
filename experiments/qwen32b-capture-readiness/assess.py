"""Offline 32B capture admission arithmetic. Never reads weights or traces.

Only bounded JSON metadata is read. This is not a capture/launch controller.
Run from any directory; output is reports/qwen32b-capture-readiness-20261102/budget.json.
"""
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO / 'reports/qwen32b-capture-readiness-20261102'
GIB = 2**30


def read_small(path):
    assert path.stat().st_size <= 256 * 1024, 'metadata size cap'
    return json.loads(path.read_text(encoding='utf-8'))


def assess():
    source = read_small(REPORT / 'official-metadata.json')
    host = read_small(REPORT / 'host-inventory.json')
    historic = read_small(REPORT / 'historical-capture.json')
    cfg = source['sources']['config']['config']
    h, f, layers, vocab = (cfg[k] for k in
                          ('hidden_size', 'intermediate_size', 'num_hidden_layers', 'vocab_size'))
    kv = h // cfg['num_attention_heads'] * cfg['num_key_value_heads']
    assert h % cfg['num_attention_heads'] == 0
    assert (h, f, layers, kv, vocab) == (5120, 27648, 64, 1024, 152064)
    assert cfg['torch_dtype'] == 'bfloat16' and not cfg['tie_word_embeddings']
    projection_elements = layers * (2*h*h + 2*h*kv + 3*h*f) + h*vocab
    projection_bytes = 2 * projection_elements
    embedding_bytes = 2*h*vocab
    tensor_bytes = source['sources']['index']['metadata']['total_size']
    tree = source['sources']['tree']['files']
    shards = [x for x in tree if x['path'].endswith('.safetensors')]
    assert len(shards) == 17
    assert sorted(x['path'] for x in shards) == source['sources']['index']['shards']
    assert all(x['size'] == x['lfs']['size'] and len(x['lfs']['oid']) == 64 for x in shards)
    shard_bytes = sum(x['size'] for x in shards)
    assert shard_bytes > tensor_bytes > projection_bytes + embedding_bytes
    # Independent cross-check against the previously frozen functional shape contract.
    old = read_small(REPO / 'reports/stage539-full-model/evidence/qwen32b-contract.json')
    assert old['active_projection_bytes'] == projection_bytes
    tiles = projection_elements // 1024
    assert tiles == old['pim_instructions_per_token']
    assert 7*layers+1 == old['gemv_calls_per_token']
    ratio = tiles / historic['qwen7b']['pim_tiles_per_token']
    trace_estimate = historic['qwen7b']['native_gzip_bytes'] * ratio
    seconds_estimate = historic['qwen7b']['capture_wall_seconds'] * ratio
    kv_bytes = 2 * layers * 256 * kv * 4
    # Existing AMX code: 55 prompt tokens padded to 64; one 16-output panel.
    amx_scratch = f * 64 * 2 + f * 16 * 2 + 16 * 16 * 4
    limits = dict(process_tree_rss_plus_ram_gib=8, address_space_gib=12,
                  mem_available_reserve_gib=32, task_swap_bytes=0,
                  ram_workspace_mib=512, new_single_trace_cache_mib=384,
                  local_new_trace_gib=8, server_new_persistent_bytes=0,
                  server_disk_reserve_gib=115)
    headroom = max(0, host['mem']['MemAvailable'] - 32*GIB)
    result = {
        'schema': 'qwen32b-capture-admission-v1',
        'status': 'NOT_ADMITTED_CURRENT_CAPTURE_ROUTE',
        'scope': 'source and resource feasibility only; no model execution or new performance result',
        'limits_basis': 'Conservative carry-forward of latest Stage541 boundaries; NOT a new capture authorization. Stage536 approvals were model-specific.',
        'limits': limits,
        'model_revision': source['revision'],
        'arithmetic': dict(official_tensor_bytes=tensor_bytes, official_tensor_gib=tensor_bytes/GIB,
            official_shard_file_bytes=shard_bytes, official_shard_file_gib=shard_bytes/GIB,
            active_projection_bytes=projection_bytes, active_projection_gib=projection_bytes/GIB,
            embedding_bytes=embedding_bytes, embedding_gib=embedding_bytes/GIB,
            other_tensor_bytes=tensor_bytes-projection_bytes-embedding_bytes,
            gemv_calls_per_token=7*layers+1, pim_tiles_per_token=tiles,
            pim_tiles_for_1_plus_1=2*tiles, kv_f32_context256_bytes=kv_bytes,
            largest_amx_panel_and_activation_scratch_bytes=amx_scratch,
            full_resident_payload_plus_kv_and_reserve_lower_bound_gib=(tensor_bytes+kv_bytes+32*GIB)/GIB,
            conventional_keep_safetensors_and_bf16_gguf_lower_bound_gib=(shard_bytes+projection_bytes+embedding_bytes)/GIB),
        'host': dict(snapshot_utc=host['utc'], total_memory_gib=host['mem']['MemTotal']/GIB,
            mem_available_gib=host['mem']['MemAvailable']/GIB,
            memory_headroom_above_reserve_gib=headroom/GIB, free_disk_gib=host['disk']['free']/GIB,
            scope='point-in-time observation, not reservation; unrelated host swap is not task swap'),
        'capture_estimates_NOT_MEASURED': dict(method='7B same 1+1 native capture scaled only by PIM tile count; excludes model acquisition and conversion',
            tile_ratio_32b_to_7b=ratio, native_gzip_bytes=trace_estimate,
            native_gzip_gib=trace_estimate/GIB, capture_seconds=seconds_estimate,
            capture_hours=seconds_estimate/3600,
            limitations='No confidence bound. CPU work, paging, compression and Pin overhead can change. Selected-window sizes and runtime are unverified.'),
        'admission': {
            'official_pinned_metadata': 'PASS',
            'historical_capture_tool_identity': historic['tool_identity_result'],
            'compatible_32b_trace_available': 'NOT_FOUND_IN_PROJECT_EVIDENCE',
            '32b_weights_in_registered_server_model_root': 'NOT_FOUND_BOUNDED_INVENTORY',
            'address_space_existing_full_mapping': 'FAIL: model mapping alone exceeds 12 GiB, independent of RSS',
            'memory_existing_prefetch_full_run': 'NOT_CERTIFIED: no bounded-residency implementation; full-resident working set exceeds cap/headroom',
            'server_storage_acquisition': 'FAIL: model absent, new persistent allocation is zero; free disk already below inherited reserve',
            'whole_capture_local_trace': 'NOT_ADMITTED: estimate exceeds 8 GiB; actual 32B size not measured',
            'streaming_selected_capture': 'UNIMPLEMENTED_UNVALIDATED: cannot infer savings in model execution memory',
            'strict_32b_numeric_equivalence': 'NOT_RUN',
            '32b_sampling_representativeness': 'NOT_RUN',
            'decision': 'DO_NOT_LAUNCH'},
        'metadata_checks': dict(official_shard_count=17, public_lfs_oids_present=True,
            shape_contract_crosscheck=True, model_payload_read=False, old_trace_read=False),
        'estimator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    return result


if __name__ == '__main__':
    result = assess()
    (REPORT / 'budget.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8', newline='\n')
    print(json.dumps(result, indent=2))
