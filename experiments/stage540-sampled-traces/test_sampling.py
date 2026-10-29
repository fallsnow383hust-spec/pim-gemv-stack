"""Small negative and boundary tests for trace preservation and comparisons."""
from copy import deepcopy
import unittest

from normalize_samples import normalize_record,register_mapping
from run_sample import make_config
from validate_samples import byte_range,validate_pim


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.names=dict(r8=11,r9=12,r10=13,rax=10,rcx=9,rsp=6,rflags=41,rip=42,zmm0=219,zmm1=220)
        self.d=dict(m=16,k=2,ldm_elements=32,accumulator_pairs=4,matrix_va=0x100FFE,vector_va=0x200FFE)
        self.r=dict(event='PIM_OP',operation='PIM_VMM_ACC',config_source='native_gpr_operands',
                    pim_capture='native-instruction',slot=0,source_registers=[219,220],destination_registers=[219,220],
                    address_source_registers=[11,12,13,10,9],matrix_va=self.d['matrix_va'],vector_va=self.d['vector_va'],
                    matrix_column_stride_bytes=64,valid_m=16,valid_outputs=2,
                    address_inputs=dict(r8=self.d['matrix_va'],r9=self.d['vector_va'],r10=64,rax=16,rcx=2))

    def test_pim_tail_and_cross_page_ranges(self):
        index,ranges=validate_pim(self.r,self.d,self.names)
        self.assertEqual(index,0)
        self.assertEqual(ranges,[(0x100FFE,64),(0x10103E,64),(0x200FFE,64)])
        pages={v for va,size in ranges for v in range(va//4096,(va+size-1)//4096+1)}
        self.assertEqual(pages,{0x100,0x101,0x200,0x201})

    def test_reject_matrix_rebase(self):
        self.r['matrix_va']+=64
        with self.assertRaises(ValueError):validate_pim(self.r,self.d,self.names)

    def test_reject_wrong_accumulator(self):
        self.r['destination_registers']=[221,222]
        with self.assertRaises(ValueError):validate_pim(self.r,self.d,self.names)

    def test_reject_lost_configuration_dependency(self):
        self.r['address_source_registers'].pop()
        with self.assertRaises(ValueError):validate_pim(self.r,self.d,self.names)

    def test_reject_mislabelled_layout(self):
        self.r['matrix_layout']='row-major'
        with self.assertRaises(ValueError):validate_pim(self.r,self.d,self.names)

    def test_reject_u64_overflow(self):
        with self.assertRaises(ValueError):byte_range(2**64-32,64)

    def test_register_remap_keeps_branch_identities(self):
        mapping=register_mapping(set(self.names.values())|{267},self.names)
        self.assertEqual([mapping[self.names[n]] for n in ('rsp','rflags','rip')],[6,25,26])
        self.assertEqual(len(set(mapping.values())),len(mapping))
        self.assertLessEqual(max(mapping.values()),255)

    def test_cpu_mask_width_pc_and_dependency_set_preserved(self):
        r=dict(event='CPU_INSTR',seq=104,cpu_instruction_index=85,pc=0x123450,
               cpu_opcode='VMOVDQU16',source_registers=[11,219],destination_registers=[220],
               address_source_registers=[11],memory_accesses=[dict(va=0xFFE,bytes=2,write=False),
                                                              dict(va=0x1004,bytes=4,write=False)],
               is_branch=False,branch_taken=False)
        saved=deepcopy(r)
        mapping=register_mapping(set(self.names.values()),self.names)
        n=normalize_record(r,mapping,100,2,0)
        self.assertEqual(r,saved)
        self.assertEqual(n['event_seq'],4)
        self.assertEqual(n['memory_accesses'],r['memory_accesses'])
        self.assertEqual(n['pc'],r['pc'])
        self.assertEqual(n['source_registers'],[mapping[219]])
        self.assertEqual(n['address_source_registers'],[mapping[11]])

    def test_oracles_only_change_pim_target(self):
        b=make_config('smollm17','baseline')
        for case,key in [('pim_l1','pim_perfect_l1'),('pim_stlb','pim_perfect_stlb')]:
            c=make_config('smollm17',case)
            c['pim'][key]=False
            c['pim']['tlb_oracle_normal_lookup']=False
            self.assertEqual(c,b)

    def test_prefetch_only_changes_declared_policy_parameters(self):
        b=make_config('smollm17','baseline');p=make_config('smollm17','pc_role_stride')
        self.assertEqual(p['translation_prefetch']['scope'],'pim')
        p['translation_prefetch']['policy']=b['translation_prefetch']['policy']
        p['translation_prefetch']['distance']=b['translation_prefetch']['distance']
        self.assertEqual(p,b)


if __name__=='__main__':unittest.main(verbosity=2)
