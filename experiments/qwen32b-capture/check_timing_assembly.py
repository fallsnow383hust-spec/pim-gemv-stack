"""Optional checkout-local check against the existing gemv.S interpreter."""
import hashlib
import json
import sys

from timing_input import ROOT, require, tile_at


def verify():
    source = ROOT / "reports/trace-method-audit-20261017/source/gemv.S"
    interpreter = ROOT / "examples/pim_gemv_contract_check/asm_model.py"
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    require(sha == "e324dfe37356d975601e3e5d33e991dc5452ebb2f8fd2b30e22467cde6299fb4", "different x86 kernel")
    sys.path.insert(0, str(interpreter.parent))
    from asm_model import Machine
    import numpy as np

    class AddressObserver(Machine):
        def marker(self, slot):
            self.events.append((slot,self.get("r8")-self.MATRIX,self.get("r9")-self.VECTOR))

        def read_tile(self, *args):
            raise AssertionError("timing observer must not read matrix/vector payload")

    cases = []
    for m,k in ((64,64),(96,160),(32,256)):
        machine = AddressObserver(source.read_text(),np.zeros((m,k)),np.zeros(m),pairs=4)
        require(machine.run()==0 and machine.written==set(range(k)), "x86 loop or output-store coverage")
        count = m//32 * (k//32)
        require(machine.events==[tile_at(m,k,i) for i in range(count)], "real assembly address order mismatch")
        cases.append(dict(m=m,k=k,markers=count,output_lanes_written=len(machine.written)))
    return dict(status="passed",scope="gemv.S interpreter; address callbacks only, no tile MACs or timing",
                assembly_sha256=sha,interpreter_sha256=hashlib.sha256(interpreter.read_bytes()).hexdigest(),cases=cases)


if __name__=="__main__":
    print(json.dumps(verify(),indent=2))
