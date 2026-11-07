  test("configured_canonical_width_and_all_five_PTE_addresses",[]{
    ensure(mmu::PageTable::canonical((u64{1}<<(mmu::virtual_address_bits-1))-1),"lower canonical endpoint");
    ensure(!mmu::PageTable::canonical(u64{1}<<(mmu::virtual_address_bits-1)),"noncanonical gap accepted");
    ensure(mmu::PageTable::canonical(~((u64{1}<<(mmu::virtual_address_bits-1))-1)),"upper canonical endpoint");
    ensure(mmu::PageTable::canonical((u64{1}<<48)+4096)==(levels==5),"four/five-level VA distinction");
    if constexpr (levels==5) {
      SharedHierarchy h(small());
      auto p=pages();p.push_back({7,(u64{1}<<48)+4096,0,12});
      const auto layout=make_physical_layout(p,h.layout_memory(),native());
      ensure(layout.metadata["page_table_levels"]==5,"layout did not declare five levels");
      ensure(layout.rows.front().ptes[0]+8==layout.rows.back().ptes[0],"L5 index did not change");
      mmu::Model m({},&h);for(const auto& row:layout.rows)m.map_at(row.entry,row.ptes);
      auto a=translate(m,h,1,4096+37,false);
      ensure(!a.fault&&a.pa==layout.rows.front().entry.pa+37,"five-level CPU walk address");
      ensure(m.stats().pte_references==5,"cold CPU walk did not read five descriptors");
      auto b=translate(m,h,2,(u64{1}<<48)+4096+37);
      ensure(!b.fault&&b.pa==layout.rows.back().entry.pa+37,"different L5 branch was aliased");
      ensure(m.stats().pte_references==10,"PWC falsely reused a different L5 prefix");
      auto c=translate(m,h,3,8192+37);
      ensure(!c.fault&&c.pa==layout.rows[1].entry.pa+37,"PWC eviction changed physical mapping");
      ensure(m.stats().psc_all.level_hits.size()==4,"missing L5 PSC statistics");
    }
  });
  test("five_level_Oracle_preserves_CPU_walk_and_leaf_permissions",[]{
    if constexpr (levels==5) {
      for (unsigned kind=0;kind<7;++kind) {
        SharedHierarchy h(small());auto p=pages();p.back().readable=false;p.back().writable=false;
        const auto layout=make_physical_layout(p,h.layout_memory(),native());
        mmu::Config c;c.tlb_oracle_normal_lookup=true;
        c.pim_perfect_l1=kind==1;c.pim_perfect_stlb=kind==2;c.pim_perfect_pwc=kind==3;
        if(kind>=4)c.pim_pte_cache_hit=std::array<const char*,3>{"l1d","l2","llc"}[kind-4];
        mmu::Model cpu(c,&h);for(const auto& row:layout.rows)cpu.map_at(row.entry,row.ptes);
        ensure(!translate(cpu,h,1,4096,false).fault,"CPU walk failed");
        ensure(cpu.stats().pte_references==5&&h.stats().oracle_issued==0,"PIM-only Oracle modified CPU walk");
        ensure(translate(cpu,h,2,512*4096,true).fault,"Oracle bypassed leaf permissions");
      }
    }
  });
