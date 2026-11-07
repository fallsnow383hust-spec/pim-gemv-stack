  test("stage537_full_pages_row_column_coverage_and_reuse", [] {
    for (bool row : {false, true}) {
      auto op=pim(1); auto& a=*op.pim_record;
      a.matrix_row_major=row; a.matrix_row_stride=64; a.stride=64;
      a.expand("full_pages");
      check(a.ordering_addresses.size()==33 && a.addresses.size()==2,
            "full 2KiB tile did not reuse its page mapping");
      unsigned bytes=0;
      for (const auto& x:a.ordering_addresses) bytes+=x.bytes;
      check(bytes==2112, "lost matrix or vector bytes");
      for (unsigned i=0;i<32;++i)
        check(a.ordering_addresses[i].va==a.matrix+64*i && a.ordering_addresses[i].bytes==64,
              "wrong contiguous row/column footprint");
    }
  });
  test("stage537_full_pages_strides_and_tail_crossing", [] {
    auto op=pim(1,0,3); auto& a=*op.pim_record;
    a.matrix_row_major=true; a.matrix_row_stride=4096; a.matrix=0x201ffe; a.valid_m=7;
    a.vector=0x300ffe; a.expand("full_pages");
    check(a.ordering_addresses.size()==66, "lost cross-page/padded-reduction fragments");
    check(a.addresses.size()==35, "wrong distinct 4KiB footprint");
    for (unsigned i=0;i<32;++i) {
      check(a.ordering_addresses[2*i].va==a.matrix+i*4096 && a.ordering_addresses[2*i].bytes==2,
            "wrong leading page fragment");
      check(a.ordering_addresses[2*i+1].bytes==4, "wrong trailing page fragment");
    }
  });
  test("stage537_full_pages_timed_PA_propagation_and_finite_ingress", [] {
    auto w=base_workload(); auto op=pim(1); op.pim_record->stride=64;
    op.pim_record->vector=op.pim_record->matrix+2048; w.instructions={op};
    auto c=split_config(); c.ideal_translation=false; c.pim_address_mode="full_pages";
    auto r=simulate(std::move(w),c,{},{},small_hierarchy());
    const auto& p=*r.records[0];
    check(p.addresses.size()==1 && p.ordering_addresses.size()==33, "matrix/vector same-page reuse failed");
    check(p.addresses[0].completed>p.addresses[0].submitted, "translation bypassed real timing");
    for (const auto& x:p.ordering_addresses)
      check(x.returned && !x.fault && x.pa==x.va+0x600000 && x.completed==p.addresses[0].completed,
            "physical footprint did not derive from timed response");
    check(p.issued>=p.translations_done && p.completed>=p.bounded_ticket->merge_done,
          "PIM issued/completed before prerequisites");
  });
  test("stage537_full_pages_fault_in_nonbase_page", [] {
    Workload w; w.mappings.push_back({0,0x200000,0x800000,12});
    auto op=pim(1,0,2); op.pim_record->vector=0x200800; w.instructions={op};
    Config c; c.pim_address_mode="full_pages";
    auto r=simulate(std::move(w),c);
    check(r.records[0]->fault && r.records[0]->issued==NEVER,
          "nonbase matrix fault was silently bypassed");
  });
  test("stage537_full_pages_preserves_full_physical_ordering", [] {
    auto w=base_workload(); auto op=pim(1); op.pim_record->stride=64;
    w.instructions={op,cpu_memory(2,Kind::Store,0x200700,64)};
    auto c=split_config(); c.pim_address_mode="full_pages";
    auto r=simulate(std::move(w),c,{},{},small_hierarchy());
    check(r.records[1]->issued>=r.records[0]->completed,
          "store to nonrepresentative bytes bypassed PIM footprint");
  });
  test("stage537_full_pages_cross_instruction_walk_merge", [] {
    auto w=base_workload(); auto a=pim(1); auto b=pim(2,1);
    a.pim_record->stride=b.pim_record->stride=64;
    w.instructions={a,b}; Config c; c.pim_address_mode="full_pages";
    auto r=simulate(std::move(w),c);
    check(r.summary["retired"]==2, "merged work did not retire");
    check(r.summary["mmu"]["request_merges"].get<u64>()>0 &&
          r.summary["mmu"]["walks"].get<u64>()<r.summary["translation_bottleneck"]["pim"]["requests"].get<u64>(),
          "same-page requests did not reuse/coalesce walks");
  });
