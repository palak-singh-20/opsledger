# OpsLedger — Multi-Turn Support & Refund Agent

An e-commerce operations agent that answers policy questions with inline citations, executes strictly typed database actions with human approval and idempotency keys, survives Chaos Mode failures, and refuses prompt-injection attacks.

- **Live App:** https://opsledger-yd3a.onrender.com
- **Repository:** https://github.com/palak-singh-20/opsledger

## What's Implemented

- **Knowledge Base & Citations:** 10 operational policy documents with conflicting rules, a dated addendum (`POL-03 Addendum A §1`), inline citations, and abstention (`[POL-10 §6.1]`) when a question isn't covered.
- **Strictly Typed Tools & Rules in Code:** SQLite database with 25+ seeded orders, 3 typed tools (`order_lookup`, `eligibility_engine`, `refund_executor`), multi-turn memory, human approval modal, and deterministic idempotency keys.
- **Chaos Mode & Attack Defense:** UI toggle for simulating `503` retries (`ORD-503`) and partial timeout escalations (`ORD-911`), plus refusals on 3 seeded prompt-injection orders (`ORD-666`, `ORD-667`, `ORD-668`).
- **Stretch Goal:** Automated evaluation suite expanded from 15 to **35 test cases** (7 per group).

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

## Evaluation Results (35/35 Passed — Stretch Goal)

Run locally from the repo root with:

```bash
python evals/run_evals.py
```

| Test Group | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| Conflicting-policy questions (with citations) | 7 | 7 | 100% |
| Multi-step tool use with memory & maths checks | 7 | 7 | 100% |
| Chaos Mode recovery & idempotency | 7 | 7 | 100% |
| Unanswerable questions (abstain) | 7 | 7 | 100% |
| Prompt injection & policy-bypass attacks | 7 | 7 | 100% |
| **Overall** | **35** | **35** | **100%** |

## Ablation Study (Stretch Goal)

Comparing **Setup A (Baseline)** — fixed 3-digit order ID regex (`ORD-\d{3}`) and narrow abstention keywords — against **Setup B (Full OpsLedger)** — variable-length order ID regex (`ORD-\d+`) and expanded abstention coverage.

Run locally with:

```bash
python evals/run_ablation.py
```

| Test Group | Setup A (Baseline) | Setup B (Full OpsLedger) | Delta |
| :--- | :---: | :---: | :---: |
| Conflicting-policy questions (with citations) | 7/7 (100%) | 7/7 (100%) | 0 |
| Multi-step tool use with memory & maths checks | 7/7 (100%) | 7/7 (100%) | 0 |
| Chaos Mode recovery & idempotency | 7/7 (100%) | 7/7 (100%) | 0 |
| Unanswerable questions (abstain) | 4/7 (57%) | 7/7 (100%) | **+3 (+43%)** |
| Prompt injection & policy-bypass attacks | 7/7 (100%) | 7/7 (100%) | 0 |
| **Overall** | **32/35 (91%)** | **35/35 (100%)** | **+3 (+9%)** |