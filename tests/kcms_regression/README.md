# KCMS Batch 17 | Offline Regression Guard

**Scope:** Adds four files under `tests/kcms_regression`. No application source, `.env`, SQL migrations, or database records are modified.

## Run (PowerShell, project root)

```powershell
.\.venv\Scripts\python.exe tests\kcms_regression\run_checks.py
cd dashboard
npm run build
```

The offline suite verifies: all 120 route method/path contracts present in the submitted Batch 17 sources, 52 public TypeScript API helper names, Python syntax, selected tenant-scoping checks, hunt decimal/math behavior, tournament multiplier winner selection and tie handling, and lifecycle add-lock safeguards.

## Limitations

- These are **regression guardrails**, not full integration tests. They do not connect to PostgreSQL, Kick, or Discord, run React interactions, or prove permission enforcement.
- Some checks are static source assertions; they can pass while a runtime behavior is broken. Review changes as well as test results.
- The contract baseline is from the uploaded source snapshot, not from a full production specification. If you intentionally change a route, review and update this baseline in a separate change.
- Do not regenerate the baseline blindly after a failing test.
- Keep prior working backup and Git checkpoints. This installer will refuse to overwrite preexisting different test files.

## Safe usage

Run tests before and after each subsequent batch and compare failures. Run the dashboard build as a separate check. For each affected feature, do live authenticated tests against the **development streamer only**. Do not run this suite as a database reset tool.
