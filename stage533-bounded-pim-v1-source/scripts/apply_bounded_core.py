"""Apply the small Stage533 completion gate to a verified Stage532 ChampSim copy.

Never point this at a historical source directory. No simulation is launched.
"""
import argparse
from pathlib import Path

def apply(root):
    path = Path(root) / 'src/ooo_cpu.cc'
    text = path.read_text(encoding='utf-8')
    old = '''    if (rob_it->executed && !rob_it->completed && (rob_it->ready_time <= current_time) && rob_it->completed_mem_ops == rob_it->num_mem_ops()) {
      do_complete_execution(*rob_it);'''
    new = '''    if (rob_it->executed && !rob_it->completed && (rob_it->ready_time <= current_time) && rob_it->completed_mem_ops == rob_it->num_mem_ops()) {
#ifdef CHAMPSIM_PIM_STAGE3
      if (pim_backend && rob_it->pim_record && !pim_backend->can_complete(*rob_it->pim_record)) continue;
#endif
      do_complete_execution(*rob_it);'''
    if text.count(new) == 1:
        return
    if text.count(old) != 1:
        raise RuntimeError('unexpected CPU completion loop; refusing to patch')
    path.write_text(text.replace(old, new), encoding='utf-8', newline='\n')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('champsim_copy', type=Path)
    apply(parser.parse_args().champsim_copy)
