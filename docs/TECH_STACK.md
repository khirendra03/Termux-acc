# Termux AI Command Center — Technology Stack

**Status:** Phase 0 Draft (Pending Approval)  
**Verified Date:** 2026-12-24  

> **Honesty Note:** "Devbox Verified" reflects exact versions observed on this Linux x86_64 VM (`Python 3.12.16`, `Node v22.23.5`, `JDK 21.0.13`). Termux ARM64 (`aarch64`) package versions roll continuously and must be pinned against the target device during Milestone 1 setup.

---

## 1. Backend & Execution Host (Termux)

| Component | Selected Technology | Target Version / Constraint | Rationale & Termux Notes |
|---|---|---|---|
| Runtime | Python (Termux `python`) | `>=3.12` (Devbox: `3.12.16`; Termux rolling may be `3.13`/`3.14`) | Avoid hard-pinning patch ABI tags; keep wheels compatible with Termux repo & TUR |
| Web framework | FastAPI | `>=0.136,<0.170` (Devbox: `0.163.2`) | Native async, Pydantic v2 validation, OpenAPI generation |
| ASGI server | Uvicorn (pure-Python loop or single worker) | `>=0.34,<0.60` (Devbox: `0.54.0`) | Single worker (`--workers 1`) minimizes RAM on Android 17 |
| Starlette | Transitive via FastAPI | Devbox: `1.10.0` | Note: Starlette `1.10.0` `TestClient` requires `httpx2` (verify in M1 venv) |
| Validation | Pydantic v2 + `pydantic-core` | `>=2.10,<3.0` (Devbox: `2.14.3`) | **Risk:** `pydantic-core` requires Rust compilation unless installed from **TUR** (`termux-user-repository.github.io/pypi/`) or Termux pkg |
| WebSockets | `websockets` | `>=14.0` (to install in project venv) | Pure Python fallback available; low overhead |
| HTTP Client | `httpx` | `>=0.28` (to install in project venv) | Async GitHub REST & API Testing Lab client |
| Database | SQLite (stdlib `sqlite3`) | Devbox: `3.45.1` (WAL mode) | Zero extra native dependency, reliable ACID storage, tiny footprint |
| Crypto / Secrets | `cryptography` | `>=44` (Devbox: `50.0.2`) | **Risk:** Install via `pkg install python-cryptography` on Termux to avoid Rust build |
| Config | stdlib `tomllib` + `pydantic-settings` | Python 3.12+ builtin `tomllib` | Zero extra TOML parser dependency |
| AI SDK (initial) | `google-genai` | `>=1.0` (GA, defaults to API `v1`) | Official Google GenAI SDK (`from google import genai`); replaces deprecated legacy libs |
| PTY | stdlib `pty`, `termios`, `fcntl`, `select` | Built-in | Verified working on Linux; zero external C dependency |
| Optional Termux hooks | `termux-api` (`pkg`) | Rolling | Battery/notifications/toast/wake-lock; strictly optional with fallback |

---

## 2. Web Frontend (Responsive Mobile-First PWA)

| Component | Selected Technology | Target Version | Rationale |
|---|---|---|---|
| Library | React | `19.x` (stable) | Ecosystem stability, concurrent transitions |
| Build tool | Vite | `6.x` / `7.x` (verify in M1 `npm` install) | Fast builds, clean static `dist/` served by FastAPI |
| Language | TypeScript | `5.8+` | End-to-end typed OpenAPI contracts |
| Styling | Tailwind CSS v4 + `@tailwindcss/vite` | `4.x` (latest verified `@tailwindcss/vite` `4.3.5`) | Zero PostCSS boilerplate, CSS-first `@theme` tokens matching `design-tokens.json` |
| Icons | `lucide-react` | Latest stable | Crisp uniform stroke icons matching Compose vector icons |
| Terminal view | `@xterm/xterm` + `@xterm/addon-fit` | `5.x` | Lightweight, battle-tested PTY rendering in Web & WebView |
| PWA | `vite-plugin-pwa` (Workbox) | Latest stable | Offline app shell caching, installable on Android Chrome |
| State/Data | TanStack Query v5 + small Zustand store | Latest stable | Resilient polling/offline stale-while-revalidate caching |

---

## 3. Android Companion App

| Component | Selected Technology | Target Version / Compatibility | Rationale |
|---|---|---|---|
| Language | Kotlin | `2.2.x` (required for late-2026 Compose BOM) | Null safety, coroutines, Compose compiler plugin built into Kotlin 2.x |
| UI toolkit | Jetpack Compose + Material 3 | Compose BOM `2026.11.01` / `2026.12.00` | Declarative mobile UI with custom design token theme |
| Build system | AGP + Gradle Wrapper | **Devbox note:** Preinstalled SDK has `android-34/35/36` and Gradle `8.8` (JDK 21). AGP `8.7–8.11` works with Gradle `8.8–8.13`; AGP `9.5.0` requires newer Gradle + Android 36/37 SDK verification | Lock Gradle Wrapper in M1 to match verifiable SDK/AGP combo |
| Secure storage | Android Keystore (`AES/GCM/NoPadding`) + DataStore | AndroidX Security / direct Keystore API | Avoids deprecated `EncryptedSharedPreferences`; stores pairing token securely |
| Local cache | Room (SQLite) | `2.7.x` / `2.8.x` | Offline-first cache for dashboard, logs, projects, repo list |
| Networking | OkHttp + Retrofit (or Ktor Client) | OkHttp `4.12+` / `5.x` | First-class REST + WebSocket + custom `Host`/Auth interceptors |
| Notifications | AndroidX NotificationCompat | Core KTX | Separate channels: Task Complete, Failures, Security Alerts |
| File access | Android Storage Access Framework (SAF) | `ActivityResultContracts.OpenDocumentTree` | Scoped-storage compliant without `MANAGE_EXTERNAL_STORAGE` |
| Min/Target SDK | `minSdk = 26` (Android 8.0), `compileSdk = 36` (verify 37 if available) | Nothing A059 runs Android 17 | Broad compatibility + modern security defaults |

---

## 4. VCS, Security Scanning, Testing & Packaging

| Category | Tools | Mobile / Devbox Strategy |
|---|---|---|
| VCS | `git` (`2.56.1` devbox), GitHub REST API v3 | CLI via `subprocess` (`shell=False`); REST via `httpx` |
| Testing (Backend) | `pytest`, `pytest-asyncio`, `httpx` / `httpx2` | Unit, integration, contract, and security tests |
| Testing (Web E2E) | `playwright` (`1.65.2` preinstalled) | Mobile viewport (`390×844` Nothing A059-class) + desktop verification |
| Testing (Android) | JUnit 5/4, Compose UI Test, Instrumentation | Unit tests on JVM; instrumentation tests on emulator/physical device |
| Security (CI/Host) | `bandit`, `gitleaks`, `semgrep`, `pip-audit` | Run on dev/CI host; lightweight pure-Python secret regex + AST checks on Termux |
| Packaging | Gradle (`assembleDebug` / `bundleRelease`), Termux `bash` bootstrap script | Reproducible installs, SHA-256 checksums, rollback snapshot |

---

## 5. Termux Native Dependency Installation Strategy (Critical)

To avoid slow/failing Rust or C builds on ARM64 Android:
1. Install heavy native packages via official Termux `pkg` **first**:
   - `pkg install python git openssh clang libffi openssl python-cryptography`
   - Optional: `pkg install termux-api`
2. Inside the backend `venv`, use `--system-site-packages` (so `python-cryptography` is reused) **or** configure TUR binary wheel index:
   - `--extra-index-url https://termux-user-repository.github.io/pypi/`
   - Use `--only-binary=:all:` for `pydantic-core` where a matching Android `cp3XX` wheel exists.
3. Provide a **fallback pure-Python validation check** and clear error guidance in `termux/setup/bootstrap.sh` if Termux Python minor version rolls ahead of TUR wheel builds (e.g., `3.13 → 3.14` ABI mismatch).
4. **Never** run `pip install` upgrades blindly without re-checking ABI compatibility and pinning a tested `requirements.lock`.
