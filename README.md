# OpsLedger — Multi-Turn Support & Refund Agent

An e-commerce operations agent that answers policy questions with inline citations, executes strictly typed database actions with human approval and idempotency keys, survives Chaos Mode failures, and refuses prompt-injection attacks.

## How to Run Locally
```bash
python -m venv venv
# Windows PowerShell (or run venv\Scripts\python.exe directly)
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## Post-Mortem

### Failure 1: `pydantic-core` failed to build on Python 3.14
- **What broke:** Running `pip install -r requirements.txt` with pinned `pydantic==2.10.4` failed during wheel compilation with a `pyo3-ffi` error (`exit code: 101`).
- **Root cause:** The installed Python interpreter (3.14) was newer than the maximum version supported by `pyo3 v0.22.6` (3.13) inside `pydantic-core==2.27.2`, so `pip` fell back to compiling from source with Rust and aborted.
- **Fix:** Relaxed `requirements.txt` to unpinned package names so `pip` could pull pre-built `cp314` wheels (`fastapi==0.170.4`, `pydantic==2.14.4`, `pydantic-core==2.50.5`), then froze the working versions back into `requirements.txt` using `.\venv\Scripts\python.exe -m pip freeze > requirements.txt`.

### Failure 2: PowerShell execution policy blocked virtual environment activation
- **What broke:** Running `.\venv\Scripts\Activate.ps1` threw a `PSSecurityException` (`UnauthorizedAccess`) because script execution is disabled by default on Windows PowerShell.
- **Root cause:** Because the activation script never ran, the subsequent `pip install` targeted the system user site-packages directory instead of the isolated `venv`.
- **Fix:** Bypassed the PowerShell script block by invoking the virtual environment interpreter directly (`.\venv\Scripts\python.exe`) for installing packages, starting Uvicorn, and running `evals/run_evals.py`.
