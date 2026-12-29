from build import invoke, OUT, HERE,headroom
import sys
assert headroom()
invoke([sys.executable,'-Bu',str(HERE/'diagnose2.py')], OUT/'offline2.log')
print('Offline diagnostics complete')
