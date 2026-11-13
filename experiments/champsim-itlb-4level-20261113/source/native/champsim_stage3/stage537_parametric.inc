// Shape/stride pilot only. No whole-model sampling or omitted-history claim.
Run simulate_parametric(const std::string& path, Config config, mmu::Config mmu_config,
                       CoreConfig core, MemoryConfig memory, bool summary_only, u64 max_cycles) {
  std::ifstream input(path);const json d=json::parse(input);
  require(d.at("schema")=="pim-parametric-pilot-v1", "bad parametric schema");
  require(config.pim_address_mode=="full_pages" && memory.layout.policy=="champsim",
          "parametric pilot requires full pages and native layout");
  const u64 m=d.at("M"),n=d.at("N"),blocks=d.at("output_blocks"),first=d.at("first_output_block");
  require(m && n && m%32==0 && n%128==0 && m<=65536 && n<=65536 && blocks &&
          blocks<=n/128 && first<=n/128-blocks, "invalid bounded parametric dimensions");
  const std::string layout=d.at("layout");
  require(layout=="column" || layout=="row", "unknown parametric layout");
  const u64 matrix=d.at("matrix_base"),vector=d.at("vector_base");
  require(matrix%4096==0 && vector%4096==0 && matrix<=((1ULL<<47)-m*n*2) &&
          vector<=((1ULL<<47)-m*2), "invalid lower-canonical operand ranges");
  require(vector>=matrix+m*n*2 || matrix>=vector+m*2, "pilot matrix/vector overlap");
  const u64 group=4+4*(m/32),per_unit=group*blocks;
  require(per_unit<=1000000, "parametric pilot instruction limit");
  std::vector<mmu::Entry> mappings;append_mappings(mappings,d.at("vm_pages"),true);
  auto next=std::make_shared<u64>(0);
  auto source=[=]() -> std::optional<ooo_model_instr> {
    if(*next==per_unit*2)return std::nullopt;
    const u64 local=*next%per_unit,block=local/group,offset=local%group;
    json j={{"event_seq",*next},{"asid",1},{"address_source_registers",json::array()}};
    if(offset<4) {
      j["event"]="CPU_OP";j["operation"]="VXORPS";j["pc"]=0x400000+8*offset;
      j["source_registers"]=json::array();j["destination_registers"]={64+2*offset,65+2*offset};
    } else {
      const u64 tile=offset-4,i=32*(tile/4),slot=tile%4,o=128*(first+block)+32*slot;
      j["event"]="PIM_OP";j["operation"]="PIM_VMM_ACC";j["pc"]=0x401000+8*slot;
      j["source_registers"]={64+2*slot,65+2*slot};j["destination_registers"]=j["source_registers"];
      j["address_source_registers"]={128,129,130};j["valid_m"]=32;j["valid_outputs"]=32;
      j["vector_va"]=vector+2*i;j["matrix_layout"]=layout=="row"?"row-major":"column-major";
      j["matrix_va"]=matrix+2*(layout=="row"?i*n+o:o*m+i);
      j[layout=="row"?"matrix_row_stride_bytes":"matrix_column_stride_bytes"]=2*(layout=="row"?n:m);
    }
    auto result=trace_instruction(j,*next,true,true);++*next;return result;
  };
  const CodePages code=mmu_config.model_itlb ? CodePages{{1,0x400000},{1,0x401000}} : CodePages{};
  auto result=simulate_source(std::move(mappings),source,config,mmu_config,core,memory,
                              summary_only,max_cycles,per_unit,code);
  require(*next==per_unit*2, "parametric source ended early");
  result.summary["stage537_source"]={{"schema","pim-parametric-pilot-v1"},{"M",m},{"N",n},
    {"layout",layout},{"output_blocks",blocks},{"first_output_block",first},
    {"instructions_per_unit",per_unit},{"warmup_units",1},{"measured_units",1},
    {"scope","shape-derived output-block pilot; requested-page inventory only; no complete LLM or representative sampling claim"},
    {"mapping_reuse","one representative per distinct 4KiB region within each instruction, no cross-instruction mapping oracle"},
    {"ordering","all operand bytes use timed translation responses; row footprints are coalesced for translation"},
    {"legacy_column_histogram","representative segment labels only; row label zero is not a PU/column ownership histogram"}};
  return result;
}
