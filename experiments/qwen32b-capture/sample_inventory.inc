// Included after position_fields and existing fail()/register helpers.
// All counters and inventories observe the FULL execution, before output selection.
KNOB<UINT32> KnobSampleLayers(KNOB_MODE_WRITEONCE,"pintool","sample_layers","0","0=all output; otherwise frozen edge+three-strata policy");
KNOB<std::string> KnobInventory(KNOB_MODE_WRITEONCE,"pintool","inventory_output","inventory.json","full execution address/register inventory");
KNOB<std::string> KnobValidationFull(KNOB_MODE_WRITEONCE,"pintool","validation_full_output","","small gate only: identical execution full-output mirror");
std::map<UINT64,UINT64> sample_code, sample_cpu, sample_matrix, sample_vector;
std::set<UINT32> sample_registers;
std::set<UINT64> sample_pcs;
UINT64 sample_cpu_count=0,sample_pim_count=0,sample_kept=0,sample_lookaheads=0;
UINT64 sample_segment=0,sample_gemv=0,sample_decode=0;
bool sample_keep=false,sample_extra=false;

void sample_range(std::map<UINT64,UINT64>& ranges, UINT64 va, UINT64 bytes) {
  if(!bytes || va>std::numeric_limits<UINT64>::max()-bytes)fail("inventory range overflow");
  UINT64 a=va/4096,b=(va+bytes-1)/4096+1;
  auto it=ranges.upper_bound(a);
  if(it!=ranges.begin()){auto p=it;--p;if(p->second>=a){a=p->first;b=std::max(b,p->second);it=ranges.erase(p);}}
  while(it!=ranges.end() && it->first<=b){b=std::max(b,it->second);it=ranges.erase(it);}
  ranges.emplace(a,b);
  if(ranges.size()>1000000)fail("inventory interval count cap");
}
bool sample_layer_selected(UINT64 layer,UINT64 total) {
  if(layer==0 || layer==total-1)return true;
  for(UINT64 j=0;j<3;++j){UINT64 a=1+j*(total-2)/3,b=1+(j+1)*(total-2)/3;
    if(layer==(a+b-1)/2)return true;}
  return false;
}
bool sample_interval_kept(UINT64 decode,UINT64 segment) {
  const UINT64 n=KnobSampleLayers.Value();
  if(!n)return true;
  if(n<5 || decode>1 || segment>n+1)fail("unsupported sample plan dimensions");
  // segment0 is entry; 1..n are Q-to-next-Q; n+1 is head/tail.
  if(decode==0)return segment>=n-3; // prior last four layers plus head/tail
  if(segment==0 || segment==n+1)return true;
  const UINT64 layer=segment-1;
  if(layer>=n-4)return true; // head/tail warmup
  for(UINT64 selected=0;selected<n;++selected)
    if(sample_layer_selected(selected,n) && layer<=selected && selected-layer<=4)return true;
  return false;
}
void sample_switch(UINT64 decode,UINT64 segment) {
  const bool next=sample_interval_kept(decode,segment);
  sample_extra=sample_keep && !next;sample_keep=next;
  sample_decode=decode;sample_segment=segment;
  cpu_output.keep(true);
  cpu_output << "{\"event\":\"SAMPLE_SEGMENT\"," << position_fields(traced_instructions.load())
    << ",\"decode_index\":" << decode << ",\"segment\":" << segment
    << ",\"keep\":" << (next?"true":"false") << "}\n";
}
void sample_decode_begin(UINT64 decode) {sample_gemv=0;sample_switch(decode,0);}
void sample_gemv_begin(const GemvDescriptor& d) {
  if(d.m!=d.ldm_elements || d.m%32 || d.k%32)fail("dense inventory requires exact unpadded matrix shape");
  sample_range(sample_matrix,d.matrix_va,UINT64(d.m)*d.k*2);
  sample_range(sample_vector,d.vector_va,UINT64(d.m)*2);
  const UINT64 n=KnobSampleLayers.Value();
  if(n && sample_gemv>7*n)fail("unexpected extra GEMV in sample decode");
  if(sample_gemv%7==0)sample_switch(active_decode,sample_gemv/7+1);
  ++sample_gemv;
}
bool sample_record(UINT64 pc) {
  sample_pcs.insert(pc);sample_range(sample_code,pc,1);
  const bool selected=KnobSampleLayers.Value()==0 || sample_keep || sample_extra;
  if(selected){++sample_kept;if(sample_extra)++sample_lookaheads;}
  sample_extra=false;cpu_output.keep(selected);
  return selected || cpu_output.has_validation();
}
bool sample_observe_cpu() {
  ++sample_cpu_count;
  for(const auto& access:current.memory)sample_range(sample_cpu,access.va,access.bytes);
  for(const auto r:current.info->source)sample_registers.insert(r);
  for(const auto r:current.info->destination)sample_registers.insert(r);
  for(const auto r:current.info->address_source)sample_registers.insert(r);
  return sample_record(current.pc);
}
bool sample_observe_pim(UINT64 pc,const std::vector<UINT32>& data,const std::vector<UINT32>& addr) {
  ++sample_pim_count;
  for(const auto r:data)sample_registers.insert(r);
  for(const auto r:addr)sample_registers.insert(r);
  return sample_record(pc);
}
void sample_write_ranges(std::ostream& out,const std::map<UINT64,UINT64>& ranges) {
  out << '[';bool first=true;for(const auto& r:ranges){if(!first)out<<',';first=false;out<<'['<<r.first<<','<<r.second<<']';}out<<']';
}
void sample_finish() {
  std::ofstream out(KnobInventory.Value().c_str());
  out << "{\"schema\":\"full-execution-range-inventory-v1\",\"page_size\":4096,\"sample_layers\":" << KnobSampleLayers.Value()
      << ",\"cpu_instructions\":" << sample_cpu_count << ",\"pim_instructions\":" << sample_pim_count
      << ",\"kept_records\":" << sample_kept << ",\"lookahead_records\":" << sample_lookaheads
      << ",\"code_page_ranges\":";sample_write_ranges(out,sample_code);
  out << ",\"cpu_page_ranges\":";sample_write_ranges(out,sample_cpu);
  out << ",\"matrix_page_ranges\":";sample_write_ranges(out,sample_matrix);
  out << ",\"vector_page_ranges\":";sample_write_ranges(out,sample_vector);
  out << ",\"registers\":[";bool first=true;for(const auto r:sample_registers){if(!first)out<<',';first=false;out<<r;}
  out << "],\"pcs\":[";first=true;for(const auto pc:sample_pcs){if(!first)out<<',';first=false;out<<pc;}out<<"]}\n";
  out.close();if(!out)fail("full execution inventory write failed");
}
