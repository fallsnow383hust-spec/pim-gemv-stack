"""Pair deterministic input contracts; retain per-stream hashes as provenance.

The emitted header contains producer_result, an output pathname that differs
between cases. Its SHA therefore identifies the whole emitted stream, not the
semantic instruction input. This contract is not a retrospective body hash.
"""
import hashlib
import json
from stream_native import make_header

TRANSPORT_SHA256 = '963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493'


def packed(value):
    return json.dumps(value, separators=(',', ':')).encode() + b'\n'


def fingerprint(settings, producer):
    if producer['status'] != 'passed':
        raise ValueError('producer did not pass')
    if producer['source_identity'] != settings['source_identity']:
        raise ValueError('producer source identity changed')
    header = make_header(settings, producer['job'])
    header_bytes = len(packed(header))
    header['sampling_unit'] = dict(header['sampling_unit'])
    # Only this non-simulated output path is omitted. ROI and all other fields stay.
    del header['sampling_unit']['producer_result']
    body_bytes = producer['plain_bytes'] - header_bytes - len(packed(settings['vm_map']))
    if body_bytes < 0:
        raise ValueError('negative instruction body size')
    contract = dict(
        schema='stage541-semantic-input-contract-v1',
        transport_source_sha256=TRANSPORT_SHA256,
        source_identity=producer['source_identity'],
        header=header,
        vm_map=settings['vm_map'],
        instruction_body_bytes=body_bytes,
        emitted=producer['emitted'],
        counts=producer['counts'],
    )
    canonical = json.dumps(contract, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(canonical).hexdigest(), body_bytes
