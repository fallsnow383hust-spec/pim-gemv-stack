"""Start one capped ChampSim simulator per physical core and retain launch receipts."""

import subprocess

from run_cross import CAP, PROFILES, ROOT
from run_experiment import BINARY, GIB, RESERVE, available, read, save, sha


CORES = (16, 18, 20, 22, 24, 26)


def main():
    gate = read(ROOT / "gate-pass.json")
    assert gate["pass"] == list(PROFILES) and gate["binary"] == sha(BINARY)
    assert not (ROOT / "formal").exists()
    free = available()
    assert free >= RESERVE + len(CORES) * CAP, free / GIB
    entries = subprocess.check_output(["lscpu", "-p=CPU,CORE,SOCKET"], text=True).splitlines()
    topology = {int(cpu): (int(core), int(socket)) for cpu, core, socket in
                (row.split(",") for row in entries if not row.startswith("#"))}
    assert len({topology[cpu] for cpu in CORES}) == len(CORES) == len(PROFILES)
    receipt = dict(binary=gate["binary"], available=free, cap_per_lane=CAP,
                   reserve=RESERVE, lanes={})
    for profile, cpu in zip(PROFILES, CORES):
        unit = f"pim-cross-prefetch-{profile.replace('_', '-')}-20261130"
        command = ["systemd-run", "--user", f"--unit={unit}", "-p", f"MemoryMax={CAP}",
                   "-p", "MemorySwapMax=0", "-p", "LimitCORE=0", "-p", "CPUQuota=100%",
                   f"--working-directory={ROOT}",
                   f"--property=StandardOutput=append:{ROOT / (unit + '.log')}",
                   "--property=StandardError=inherit", "taskset", "-c", str(cpu),
                   "python3", "-B", "run_cross.py", "full", "--profile", profile, "--cpu", str(cpu)]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        receipt["lanes"][profile] = {"cpu": cpu, "unit": unit, "returncode": result.returncode,
                                      "systemd": result.stdout.strip()}
        save(ROOT / "formal-launch.json", receipt)
        result.check_returncode()


if __name__ == "__main__":
    main()
