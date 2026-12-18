# Official Instagram API + n8n + Gemini Setup (Zero Ban Risk)

This workflow only replies **after she messages you back** (within Meta's official 24-hour messaging window), using Meta's official Instagram Messaging API. You manually send the first DM from your phone; if she replies, n8n + Gemini handles the Hinglish banter.

## 1. Switch Instagram to a Creator Account (Free)
1. In the Instagram app: **Settings and activity → Account type and tools → Switch to professional account → Creator**.
2. Keep it linked to a Facebook Page if prompted.

## 2. Host n8n (Free)
Run n8n with a public HTTPS URL (required by Meta Webhooks):
- **Option A (Cloud / VPS / Railway / Render):** Deploy `n8n/docker-compose.yml` (or the `n8nio/n8n:latest` Docker image) and set these environment variables:
  - `WEBHOOK_URL=https://your-n8n-domain.com/`
  - `GEMINI_API_KEY=your_gemini_api_key`
  - `IG_ACCESS_TOKEN=your_instagram_access_token` (from Step 3)
  - `IG_VERIFY_TOKEN=auto_flirt_verify_123`
  - `ALLOWED_IG_IDS=` *(optional: comma-separated Instagram-scoped user IDs to restrict who it replies to; leave empty to reply to any inbound DM)*
- **Option B (Local test with ngrok/Cloudflare Tunnel):**
  ```bash
  cd n8n
  docker compose up -d
  ```
  Then expose port `5678` via `ngrok http 5678` or `cloudflared tunnel --url http://localhost:5678` and set `WEBHOOK_URL` to that HTTPS URL.

## 3. Create the Meta Developer App (Free)
1. Go to [Meta for Developers](https://developers.facebook.com/) → **My Apps → Create App** → choose **Other → Business** (or **Engage with customers on Instagram**).
2. Add the **Instagram** product (Instagram API with Instagram Login).
3. Under **API setup with Instagram login**:
   - Click **Generate access tokens** and log in with your Instagram Creator account to get `IG_ACCESS_TOKEN`.
   - Under **Configure webhooks**:
     - **Callback URL:** `https://your-n8n-domain.com/webhook/instagram-dm`
     - **Verify token:** `auto_flirt_verify_123` (must match `IG_VERIFY_TOKEN`)
     - Click **Verify and save**, then subscribe to the **`messages`** webhook field.

## 4. Import & Activate the n8n Workflow
1. Open your n8n dashboard → **Workflows → Import from File** → select [instagram-auto-flirt-workflow.json](file:///Users/raj/Desktop/auto flirt/n8n/instagram-auto-flirt-workflow.json).
2. Toggle the workflow **Active** (top-right switch).
3. Test by having a test/secondary account DM you—n8n will wait 20–50 seconds, generate a flirty Hinglish reply via `gemini-3.5-flash-lite`, and send it through the official API.

> **Important:** While your Meta app is in **Development Mode**, webhooks only fire for accounts added as Testers/Developers in your Meta App Dashboard. Submit for Meta's free **App Review** (`instagram_basic`, `instagram_manage_messages`) when you want it to reply to anyone on Instagram.
