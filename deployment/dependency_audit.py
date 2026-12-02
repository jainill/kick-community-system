"""Read-only dependency checks; no installation, upgrades or secret output."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def run(args, cwd):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180)

def report_json(result, kind):
    try:
        data = json.loads(result.stdout)
        if kind == "npm":
            counts = data["metadata"]["vulnerabilities"]
            total = counts["total"]
            if not isinstance(total, int) or total < 0:
                raise ValueError("Invalid total")
            if result.returncode not in (0, 1) or (result.returncode and total == 0):
                raise ValueError("Unexpected audit exit")
            print("npm audit: " + ", ".join(f"{k}={counts[k]}" for k in
                  ("low", "moderate", "high", "critical", "total") if k in counts))
        else:
            deps = data["dependencies"] if isinstance(data, dict) else data
            if not isinstance(deps, list):
                raise ValueError("Invalid dependency list")
            skipped = sum(bool(d.get("skip_reason")) for d in deps)
            total = sum(len(d.get("vulns", [])) for d in deps)
            if result.returncode not in (0, 1) or (result.returncode and total == 0):
                raise ValueError("Unexpected audit exit")
            print(f"pip-audit: vulnerabilities={total}, skipped={skipped}")
            if skipped:
                return False
        return total == 0 and result.returncode == 0
    except (ValueError, KeyError, TypeError, AttributeError):
        print(f"{kind} audit: INCOMPLETE (unavailable or invalid response)")
        return False

def main():
    ok = True
    try:
        check = run([sys.executable, "-m", "pip", "check"], ROOT)
        print("Python dependency consistency: " + ("PASS" if check.returncode == 0 else "FAIL"))
        ok &= check.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        print("Python dependency consistency: INCOMPLETE")
        ok = False
    if "--online" not in sys.argv:
        print("Vulnerability checks not run. Use --online to query public advisories.")
        return 2 if ok else 1
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    for kind, args, cwd in [("pip", [sys.executable, "-m", "pip_audit", "--format", "json", "--progress-spinner", "off"], ROOT),
                            ("npm", [npm, "audit", "--json"] if npm else None, ROOT / "dashboard")]:
        try:
            if args is None:
                raise OSError("Tool missing")
            ok &= report_json(run(args, cwd), kind)
        except (OSError, subprocess.TimeoutExpired):
            print(f"{kind} audit: INCOMPLETE (tool unavailable or timeout)")
            ok = False
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
