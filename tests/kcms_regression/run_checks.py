"""Read-only KCMS regression runner. Usage: python tests/kcms_regression/run_checks.py"""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
tests = Path(__file__).with_name('test_regressions.py')
print('KCMS offline regression checks (no database or network required)', flush=True)
print('Project:', root, flush=True)
result = subprocess.run([sys.executable, str(tests)], cwd=root)
if result.returncode:
    print('\nFAIL: Regression protection flagged a change. Do not install the next feature batch without review.')
else:
    print('\nPASS: Offline regression baseline checks passed.')
    print('NOTE: These checks do not replace authenticated API, database or live chat tests.')
raise SystemExit(result.returncode)
