"""Run the approved two-Qwen continuation with a combined Stage536 disk cap.

The existing 1.7B driver is immutable. Its validated completion is the prerequisite.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

BASE=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
DRIVER=BASE/'stage536-multimodel-v1-driver-source'
ROOT=BASE/'stage536-qwen-large-pilot-v1'
TASK_DIRECTORIES=(
    'stage536-multimodel-v1-driver-source','stage536-reference-gate-v1',
    'stage536-smollm17-pilot-v1','stage536-qwen-large-pilot-v1','stage536-night-chain-v1',
)
GIB=1024**3

def task_bytes(base=BASE):
    total=0
    for name in TASK_DIRECTORIES:
        root=base/name
        if root.is_symlink():
            raise RuntimeError('unexpected task-root symlink: '+name)
        if not root.exists():
            continue
        for directory,dirs,files in os.walk(root,followlinks=False):
            for name in files:
                p=Path(directory)/name
                try:
                    if p.is_file() and not p.is_symlink():
                        total+=p.stat().st_size
                except FileNotFoundError:
                    # The prerequisite controller atomically replaces small JSON files.
                    continue
    return total

def validate_limits(manifest):
    limits=manifest['budget']['limits']
    if manifest['budget']['approved'] is not True:
        raise RuntimeError('continuation is not approved')
    if set(manifest['models'])!={'qwen25-7b','qwen25-14b'}:
        raise RuntimeError('only the two approved Qwen models may follow')
    if manifest['prerequisite']!=str(BASE/'stage536-smollm17-pilot-v1'):
        raise RuntimeError('1.7B prerequisite must be retained')
    bounds={'new_storage_gib':44,'aggregate_rss_gib':40,'max_replay_concurrency':6,
            'cumulative_storage_gib':85,'native_file_gib':12,'mixed_file_gib':24,
            'per_case_hours':12,'capture_hours':3,'conversion_hours':6,'campaign_hours':72}
    if any(limits[k]>v for k,v in bounds.items()):
        raise RuntimeError('approved ceiling exceeded')
    if limits['disk_reserve_gib']<80 or limits['mem_available_reserve_gib']<16 or limits['process_swap_bytes']!=0:
        raise RuntimeError('approved reserve/swap restriction changed')

def main():
    if len(sys.argv)!=2 or Path(sys.argv[1]).resolve()!=ROOT:
        raise RuntimeError('unexpected continuation root')
    m=json.loads((ROOT/'manifest.json').read_text());validate_limits(m)
    frozen=json.loads((ROOT/'night-wrapper-sha256.json').read_text())
    for name,digest in frozen.items():
        p=Path(__file__).parent/name
        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise RuntimeError('night wrapper changed')
    sys.path.insert(0,str(DRIVER))
    import campaign
    class NightCampaign(campaign.Campaign):
        def guard(self,force=False):
            super().guard(force)
            if force or time.monotonic()-getattr(self,'last_combined_check',-100)>5:
                used=task_bytes()
                campaign.require(used<48*GIB,'48 GiB combined Stage536 storage cap')
                campaign.save(self.root/'combined-resources.json',dict(at=campaign.stamp(),
                    task_storage_bytes=used,task_storage_cap_bytes=48*GIB,
                    included_directories=list(TASK_DIRECTORIES)))
                self.last_combined_check=time.monotonic()
    NightCampaign(ROOT).run()

if __name__=='__main__':
    main()
