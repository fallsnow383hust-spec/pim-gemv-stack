from build import invoke, OUT, HERE,headroom
import sys
assert headroom()
invoke([sys.executable,'-Bu',str(HERE/'diagnose.py')], OUT/'offline.log')
print('Offline diagnostics complete')
