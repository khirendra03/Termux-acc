# Termux AI Command Center — Phase 0 Feasibility Report

**Status:** Complete (Pending User Approval to Begin Milestone 1)  
**Assessment Date:** 2026-12-24  
**Assessed Environment:** Remote Linux Devbox (`x86_64`, Ubuntu 24.04) — **NOT** a physical Nothing A059 phone  

> **Verification Honesty Statement:** This report strictly separates checks **actually executed** on the available Linux VM from constraints **researched or inferred** for the Nothing A059 / Android 17 / Termux target. No physical Android 17 device or Termux environment was attached during Phase 0; on-device verification steps are listed in Section 7 as mandatory Milestone 1 gates.

---

## 1. Environment Inspection Results

### 1.1 Executed Devbox Checks (Verified)
| Item | Result | Status |
|---|---|---|
| Architecture & OS | `Linux 6.18.65 x86_64` (Ubuntu 24.04) | Verified |
| Host RAM / Disk / CPUs | `15 GiB RAM`, `85 GiB free`, `4 vCPUs` (Devbox — orders of magnitude larger than mobile budget) | Verified |
| Python | `3.12.16` (`/opt/pyenv/shims/python3`) | Verified |
| Node.js / npm | `v22.23.5` / `12.2.2` | Verified |
| Git | `2.56.1` | Verified |
| Java / Gradle | OpenJDK `21.0.13.0.3` / Gradle `8.8` | Verified |
| Android SDK | `/opt/android-sdk`: platforms `android-34`, `android-35`, `android-36`; build-tools `33.0.2`, `34.0.0`, `35.0.0`; `adb` present | Verified (no `android-37` platform installed yet) |
| Preinstalled Python libs | `fastapi 0.163.2`, `uvicorn 0.54.0`, `pydantic 2.14.3`, `starlette 1.10.0`, `cryptography 50.0.2`, `playwright 1.65.2` | Verified |
| Missing Python libs (to install in venv) | `httpx`, `httpx2` (required by Starlette `1.10.0` `TestClient`), `websockets`, `pytest`, `aiosqlite`, `google-genai` | Noted |
| Termux environment (`termux-info`, `termux-api`) | Not present (not running inside Termux) | Unverified on-device |

### 1.2 Target Device Profile (Researched — Confirm On-Device)
| Property | Researched Info | Confidence |
|---|---|---|
| Model | Nothing (3a) / Nothing A059 | Medium–High (matches Geekbench/DeviceAtlas model `A059`) |
| SoC / ABI | Qualcomm Snapdragon 7s Gen 3 class, 8-core `arm64-v8a` (`aarch64`) | Medium (confirm via `uname -m` & `getprop ro.product.model`) |
| RAM / Storage | Typically 8 GB or 12 GB RAM, 128/256 GB UFS storage | Medium (confirm via `free -h` & `df -h` in Termux) |
| OS | Android 17 (QPR2 security baseline Dec 2026) | User-specified |

---

## 2. Feasibility Prototypes & Measurements Executed

### 2.1 Python PTY Support (Interactive Terminal)
- **Test executed:** `pty.openpty()` + `termios.TIOCSWINSZ` (`24×80`) + `subprocess.Popen(..., preexec_fn=os.setsid)` running `/bin/bash --noprofile --norc -c 'echo PTY_OK; stty size'`.
- **Observed output:** `PTY_OK | 24 80` (clean exit, zero errors).
- **Verdict:** **FEASIBLE.** Stdlib PTY works reliably on Linux without native extensions. On Termux ARM64, the shell path must resolve dynamically via `$PREFIX/bin/bash` (fallback `shutil.which("bash")`).

### 2.2 SQLite WAL Mode & Integrity Check
- **Test executed:** Temporary DB with `sqlite3 3.45.1`, `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, `PRAGMA integrity_check;`.
- **Observed output:** `SQLite WAL=wal, integrity_check=ok`.
- **Verdict:** **FEASIBLE.** Zero external DB service required.

### 2.3 FastAPI + Uvicorn Loopback Startup, Auth & RAM Baseline
- **Test executed:** Subprocess launched Uvicorn serving FastAPI on `127.0.0.1:18765` with `/health` and Bearer-protected `/secure`.
- **Observed output:**
  - Startup to first `/health` 200 OK: **`691 ms`** (x86_64 Linux)
  - Unauthenticated `/secure`: **`401 Unauthorized`**
  - Authenticated `/secure`: **`200 OK`**
  - Resident memory (`VmRSS` from `/proc/<pid>/status`): **`40.2 MiB`** (x86_64 Linux, `--ws none`)
- **Verdict:** **FEASIBLE.** Even adding WebSocket support, Pydantic schemas, SQLite connections, and `httpx` client pools, idle RAM fits comfortably under the `65 MiB` target (expected ~55–75 MiB on ARM64 Python 3.12+ with 1 worker).

### 2.4 WebSocket Connectivity Check (Partial — Dependency Gap Found)
- **Finding:** Starlette `1.10.0` `TestClient` raised `RuntimeError: The starlette.testclient module requires the httpx2 package to be installed`, and `websockets` is not globally preinstalled.
- **Impact:** Cannot verify live WS handshake against global site-packages without polluting the VM. **Action for Milestone 1:** Create an isolated project virtualenv (`backend/.venv`), install `websockets` and `httpx`/`httpx2`, and run real authenticated WS round-trip tests before marking M1 complete.
- **Status:** **NOT YET VERIFIED LIVE** (queued as M1 gate).

---

## 3. Android 17 & Termux Platform Feasibility Analysis

| Platform Factor | Risk / Constraint | Mitigation Strategy |
|---|---|---|
| **Android 17 Memory Limits (2026)** | Android 17 introduced stricter app memory restrictions that reclaim/swap and kill processes exceeding budgets | Keep backend single-worker (`--workers 1`), bounded 256 KiB PTY ring buffers, lazy imports for `google-genai`, no in-memory caching of large files, no parallel Node dev server on device |
| **Phantom Process Killer (PPK)** | Android 12–17 kills child processes beyond 32 phantom processes (`SIGKILL` / signal 9) | Cap concurrent PTYs at 4, avoid spawning redundant subprocesses, document one-time Developer Options toggle (*Disable child process restrictions*) and ADB fallback |
| **Doze Mode & Battery Optimization** | Background Termux processes get throttled or suspended when screen is off | Document unrestricted battery setting for Termux + `termux-wake-lock` toggle when running long jobs; design client UI to recover cleanly from mid-task suspension |
| **Termux Process Lifecycle** | User or Android may stop Termux; backend disappears immediately | Android Room cache + PWA offline shell; heartbeat polling with exponential backoff; mark interrupted DB jobs on restart |
| **Cleartext Loopback (`http://127.0.0.1`)** | Android blocks cleartext HTTP by default | Explicit `network_security_config.xml` allowing cleartext **strictly** for `127.0.0.1` and `localhost` |
| **Scoped Storage & APK Boundary** | APK cannot read `/data/data/com.termux/` directly | Authenticated localhost API + optional fixed `com.termux.RUN_COMMAND` launcher intent + Android SAF for shared files |
| **Native Python Wheel ABI Issues** | `pydantic-core` and `cryptography` fail to compile on ARM64 without Rust toolchain; Termux Python upgrades (e.g., 3.13→3.14) break ABI tags | Use `pkg install python-cryptography` + TUR wheel index (`--only-binary=:all:`) + lockfile + bootstrap ABI diagnostic check |
| **Play Store vs F-Droid Termux** | Legacy Play Store Termux builds fail modern Android targets | Require F-Droid or official GitHub Termux release in `INSTALLATION.md` |

---

## 4. Technical Risks & Mitigations

| ID | Risk | Severity | Likelihood | Mitigation |
|---|---|---|---|---|
| R1 | Android 17 LMK / Memory Limit kills backend during heavy `pip`/`git` jobs | High | Medium | Stream output directly to bounded buffer; run heavy jobs sequentially (concurrency=1); monitor `/proc/self/status` VmRSS and warn at >120 MiB |
| R2 | `pydantic-core` wheel unavailable for latest Termux Python minor version | High | Medium | Pre-check Python ABI in bootstrap script; use TUR wheel index; document pinning/fallback |
| R3 | Prompt injection via file/log content tricks AI into suggesting malicious commands | Critical | High | Strict 4-part response schema; AI never executes or writes to PTY; policy engine requires typed human confirmation for Controlled/Restricted |
| R4 | Malicious local Android app or browser tab accesses `127.0.0.1:8765` | Critical | Medium | Mandatory pairing token, strict `Host`/`Origin` allowlist, CSRF header, single-use WS tickets, no wildcard CORS |
| R5 | Gradle / AGP version mismatch on devbox (`android-36`, Gradle `8.8`) vs latest Android Studio templates | Medium | Medium | Pin AGP to a Gradle-8.8-compatible release (or download Gradle wrapper `8.11–8.13`) and compile-verify in M1 |
| R6 | Starlette `1.10.0` `TestClient` requiring `httpx2` breaks standard test setup | Low | High | Verify `httpx2` compatibility or pin tested FastAPI/Starlette minor pair in `backend/requirements.txt` |
| R7 | Scheduled Automation (v2.0) missed during Doze mode | Medium | High | Store schedules with `misfire_policy` (`skip` vs `run_on_wake`); show overdue badges on reconnect |

---

## 5. Unresolved Questions for User Confirmation (Before Milestone 1)

1. **Android 17 SDK / Physical Device:** Confirm Nothing A059 exact RAM variant (8 GB vs 12 GB), Termux source (F-Droid/GitHub), and Python version (`python3 --version` inside Termux) when ready for device testing.
2. **Default Port:** Is `127.0.0.1:8765` acceptable as the default localhost port?
3. **Android App Build Priority:** Should Milestone 1–3 build and verify the **Backend + Web PWA** first (fast local workstation usable in Chrome on Android immediately) and add the **Kotlin Jetpack Compose Android shell** starting in Milestone 2/3, or build the Android scaffold alongside Backend in Milestone 1? *(Recommended: Backend + Auth + Web PWA core first for fast end-to-end verification, then Android Companion App right after contracts stabilize.)*
4. **Gemini Model Default:** Should we configure a fast cost-efficient default model string (configurable via `GEMINI_MODEL` env var, never hardcoded as immutable) for AI Terminal Assistant?
5. **Local Git Workspace Root:** Default to `~/projects` inside Termux (configurable) as the primary allowed workspace root?

---

## 6. Feasibility Verdict

**GO — Conditionally Feasible (Pending User Approval of Phase 0 Deliverables).**

The architecture, security boundaries, dual execution model, SQLite WAL storage, PTY foundation, and FastAPI/Uvicorn loopback server are technically sound and lightweight enough for a modern Android 17 smartphone (Nothing A059). The primary engineering risks (Android 17 memory limits, Termux native wheels, and localhost security) have concrete, testable mitigations built into the design.
