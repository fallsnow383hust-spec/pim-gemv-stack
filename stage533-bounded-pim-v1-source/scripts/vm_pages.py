"""VA-only record helper for converters. Does not assign any physical address.

Existing native_pim_trace writers can emit vm_pages(scan['vpns']) as the second
record, with physical_mapping_policy='simulator-champsim-virtualmemory'. Existing
large VM_MAP traces need no rewrite: the new reader ignores PA in native mode.
"""
def vm_pages(vpns,asid=1):
    if not isinstance(asid,int) or isinstance(asid,bool) or not 0<=asid<2**32:
        raise ValueError('invalid ASID')
    pages=sorted(set(vpns))
    if not pages or any(not isinstance(v,int) or isinstance(v,bool) or not 0<=v<2**35 for v in pages):
        raise ValueError('expected lower-canonical 4KiB VPNs')
    segments=[];start=previous=pages[0]
    for page in pages[1:]+[None]:
        if page!=previous+1:
            segments.append(dict(va_base=start*4096,length=(previous-start+1)*4096,page_size=4096))
            start=page
        previous=page
    return dict(event='VM_PAGES',asid=asid,page_policy='4k',segments=segments)
