"""Seal available run outputs while the temporary directory still exists."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent
ledger = {p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest()
          for p in sorted((root/'runs').glob('*/output.json'))}
(root/'ledger.json').write_text(json.dumps(ledger, indent=2) + '\n')
