# Installation, Bootstrap & Recovery Guide

**Current Scope:** Milestone 1 (Backend Core, Security Engine, SQLite WAL DB & CLI)

---

## 1. Prerequisites
- **Android / Termux:** Install Termux from **F-Droid** or official **GitHub Releases** (do not use legacy Play Store builds).
- **Linux / Host dev:** Python `3.12+` and `git`.

---

## 2. Bootstrap & Setup

```bash
git clone https://github.com/khirendra03/Termux-acc.git
cd Termux-acc
bash termux/setup/bootstrap.sh
```

What `bootstrap.sh` does:
1. On Termux, installs `python`, `git`, `openssh`, `libffi`, `openssl`, and `python-cryptography` via `pkg` to avoid heavy on-device Rust compilation.
2. Creates `backend/.venv` (with `--system-site-packages` on Termux to reuse `python-cryptography` and TUR wheel index `https://termux-user-repository.github.io/pypi/` for binary `pydantic-core` wheels).
3. Creates private directories (`0700`): `~/.config/termux-cc`, `~/.local/share/termux-cc/backups`, and `~/projects`.
4. Copies `.env.example` to `~/.config/termux-cc/.env` (`0600`) if missing.
5. Runs SQLite migrations and `PRAGMA integrity_check`.

---

## 3. Running & Pairing

Start the loopback-only backend (`127.0.0.1:8765`, single worker):
```bash
bash termux/scripts/start-server.sh
```

In a second shell session, generate a short-lived one-time pairing code (`TTL=120s`, max 5 attempts):
```bash
bash termux/scripts/pair.sh
```

Health check:
```bash
curl -s http://127.0.0.1:8765/api/v1/health
```

---

## 4. Database Checks, Backups & Rollback

Create a hot backup snapshot (uses SQLite online backup API):
```bash
PYTHONPATH=backend backend/.venv/bin/python backend/cli.py backup-db
```

Check migrations and integrity:
```bash
PYTHONPATH=backend backend/.venv/bin/python backend/cli.py check-db
```

### Rollback Procedure
1. Stop the running backend (`Ctrl+C`).
2. Restore the desired snapshot from `~/.local/share/termux-cc/backups/` (pre-migration backups are named `pre_mig_vNNNN_<timestamp>.db`):
   ```bash
   cp ~/.local/share/termux-cc/backups/<snapshot>.db ~/.local/share/termux-cc/command_center.db
   chmod 600 ~/.local/share/termux-cc/command_center.db
   rm -f ~/.local/share/termux-cc/command_center.db-wal ~/.local/share/termux-cc/command_center.db-shm
   ```
3. Check out the previous Git commit/tag and restart `bash termux/scripts/start-server.sh`.

---

## 5. Android 17 / Termux Stability Tips (Optional On-Device)
- Set Termux battery usage to **Unrestricted** in Android settings so Doze mode does not suspend active jobs.
- If Android kills background child processes with signal 9 (`SIGKILL`), enable **Developer options → Disable child process restrictions**.
- Keep `~/.config/termux-cc/.env` and `~/.local/share/termux-cc/` private (`0600`/`0700`). Never commit tokens or `.db` files.
