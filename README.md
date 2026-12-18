# Auto Flirt — Hosted Instagram DM Studio

An allowlist-only, Gemini-powered Hinglish Instagram DM assistant with a hostable web dashboard.

## Hosting (Render, Railway, Fly.io, or Docker VPS)

1. **Deploy with Docker** using the included [Dockerfile](file:///Users/raj/Desktop/auto flirt/Dockerfile) (Playwright + Chromium are pre-installed).
2. **Set Environment Variables** on your host:
   - `GEMINI_API_KEY`: Your Google AI Studio key
   - `DASHBOARD_PASSWORD`: Strong password to lock your hosted dashboard
   - `DATA_DIR=/data` (and mount a persistent volume at `/data` so `targets.json`, `state.json`, and `ig_session.json` survive redeploys)
3. **Export your Instagram session once locally** (recommended so you don't trigger a fresh login from a cloud datacenter IP):
   ```bash
   python3 main.py --login
   ```
   This saves `ig_session.json`.
4. **Open your hosted URL**, unlock with `DASHBOARD_PASSWORD`, and upload `ig_session.json` in the **Instagram Session** card.
5. Add your target usernames, then click **Generate Previews** (edit & send one-by-one) or **Auto-Send Active**.

> **Ban-Safety Note:** Uploading `ig_session.json` avoids fresh logins from a cloud server, but datacenter IPs still have higher checkpoint risk than a home IP. Keep `MAX_MESSAGES_PER_RUN` low and use cooldowns.

## Running Locally

```bash
cp .env.example .env
# Add GEMINI_API_KEY to .env
OPEN_BROWSER=true python3 gui.py
```
