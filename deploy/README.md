# Deploying AI Photo

Same setup as LeyuBid:

| Part | Where | How it gets there |
| ---- | ----- | ----------------- |
| API, worker, PostgreSQL, Redis | One DigitalOcean Droplet, Docker Compose, Caddy for HTTPS | `git pull` + one command on the server |
| Photos, cut-outs, exports, videos | Cloudflare R2 (S3-compatible) | the browser uploads/downloads directly with short-lived links |
| Website | cPanel (Apache), static files | GitHub Actions builds, checks and uploads on every push to `main` |

This guide uses `api.example.com` for the API and `photo.example.com` for the website: use your own names.

## 1. Create the Droplet

1. DigitalOcean → Create → Droplets → **Ubuntu 24.04 LTS**.
2. Size: **2 vCPU / 4 GB RAM** (Basic, about $24/month). Video rendering is CPU work (~8 s of one core per
   video) and the worker renders two at a time. 2 GB works for photos only.
3. Region: **Frankfurt (FRA1)**, usually the closest to Ethiopia.
4. Authentication: **SSH key**, not a password. Turn on **weekly backups**.

## 2. DNS

Where the domain's DNS is managed (cPanel: _Domains → Zone Editor_, or Cloudflare):

| Type | Name    | Value                 |
| ---- | ------- | --------------------- |
| A    | `api`   | the Droplet's IPv4    |
| A    | `photo` | your cPanel server IP (or follow cPanel's "Create A New Domain") |

Wait until `ping api.example.com` answers with the Droplet's address.

## 3. Cloudflare R2 (file storage)

1. [dash.cloudflare.com](https://dash.cloudflare.com) → **R2 Object Storage** → activate (the free allowance covers
   10 GB and the egress is free, which matters for videos).
2. **Create bucket** `aiphoto`, location _Automatic_. Leave it **private**: the API hands out signed links.
3. **Manage API tokens → Create API token**: _Object Read & Write_, this bucket only. Copy the **Access Key ID**,
   **Secret Access Key** and the **Account ID**.
4. The endpoint is `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`.

The browser talks to R2 directly, so R2 must allow the website's address (CORS). Step 6 sets that with one
command; there is nothing to click in the dashboard.

## 4. Prepare the server

```bash
ssh root@<droplet-ip>
apt update && apt upgrade -y
curl -fsSL https://get.docker.com | sh
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw --force enable
git clone https://github.com/eyobai/aiphoto.git
cd aiphoto
cp deploy/.env.production.example deploy/.env.production
nano deploy/.env.production
```

Fill in every value: `API_DOMAIN`, `CORS_ORIGINS=https://photo.example.com`, `POSTGRES_PASSWORD` and
`ADMIN_TOKEN` (each `openssl rand -hex 24`), the four `S3_*` values from step 3, and the AI keys (`GEMINI_API_KEY`,
`FAL_KEY`, `REPLICATE_API_TOKEN`). `deploy/.env.production` never goes into git.

The API **refuses to start** with unsafe production settings and says why (mock AI, missing keys, a short admin
token, an `http://` storage or site address, the development database password). Fix what it lists and start again.

## 5. Start

```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production up -d --build
```

This builds the image, applies database migrations, loads the 10 starter templates (only the missing ones), then
starts the API (2 processes), the worker (AI jobs, batches, videos) and Caddy, which gets the HTTPS certificate.

## 6. Allow the website to use storage

```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production run --rm api python -m cli.setup_storage
```

It prints `browser access allowed from: https://photo.example.com`. Run it again whenever `CORS_ORIGINS` changes.
Without it, uploads fail in the browser with a CORS error.

## 7. Check

- `https://api.example.com/health/ready` → `{"database":"ok","redis":"ok","storage":"ok"}`
- Live AI check (costs about $0.10): `docker compose … run --rm api python -m cli.smoke_providers --out /tmp/smoke`
- Logs: `docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production logs -f --tail=100 api worker`

## 8. The website (GitHub Actions → cPanel)

1. cPanel → **Domains** → create `photo.example.com` with its own document root; **SSL/TLS Status → Run AutoSSL**.
2. cPanel → **FTP Accounts**: an account whose directory is that document root.
3. GitHub → the `aiphoto` repository → **Settings → Secrets and variables → Actions**:
   - Secrets: `FTP_SERVER` (e.g. `ftp.example.com`), `FTP_USERNAME`, `FTP_PASSWORD`
   - Variables: `VITE_API_BASE_URL` = `https://api.example.com`,
     `VITE_STORAGE_ORIGIN` = `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
4. Push to `main` (or run **Actions → Deploy web to cPanel → Run workflow**). The workflow runs every check and
   test, builds, makes sure the build points at your API and storage, and uploads over FTPS. Nothing is uploaded if
   anything fails.

The upload includes `.htaccess`: HTTPS redirect, page links that survive a reload, security headers, long caching
for hashed files and fonts. The page's Content-Security-Policy only allows your API and your storage, which is why
`VITE_STORAGE_ORIGIN` must be exact.

### Without GitHub Actions (manual upload)

If Actions cannot run (for example GitHub billing is not set up), build on your computer and upload by hand, as
for LeyuBid. In PowerShell, in the `web` folder:

```powershell
npm ci
$env:VITE_API_BASE_URL="https://api.example.com"
$env:VITE_STORAGE_ORIGIN="https://<ACCOUNT_ID>.r2.cloudflarestorage.com"
npm run check
```

`npm run check` ends with the production build in `web\dist`. Zip the **contents** of `dist` (including the hidden
`.htaccess`), upload the zip to the site's folder in cPanel's File Manager and extract it there, replacing the old
files (keep `.well-known`).

## 9. Daily jobs (crontab -e on the server)

```cron
# Database backup at 03:00, kept 14 days
0 3 * * * cd /root/aiphoto && docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production exec -T postgres pg_dump -U aiphoto aiphoto | gzip > /root/backups/aiphoto-$(date +\%F).sql.gz && find /root/backups -name 'aiphoto-*.sql.gz' -mtime +14 -delete
# Delete original photos older than 30 days (exports, videos, logos and templates are kept)
30 3 * * * cd /root/aiphoto && docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production run --rm -T api python -m cli.cleanup >> /root/backups/cleanup.log 2>&1
```

Also, every 5 minutes, confirm payments whose buyer closed the page before returning (and expire old unpaid ones):

```cron
*/5 * * * * cd /root/aiphoto && docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production run --rm -T api python -m cli.payments_sweep >> /root/backups/payments.log 2>&1
```

Create the folder first: `mkdir -p /root/backups`. Copy backups off the server now and then (or use DigitalOcean
backups as above). The credit ledger is in the database: it is the record of every credit given and spent.

## Updating to a new version

```bash
cd /root/aiphoto
git pull
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production up -d --build
```

Migrations run automatically before the new API starts. The website updates itself when `web/` changes on `main`.

## Templates without an app update

```bash
curl -X PUT https://api.example.com/api/v1/admin/templates/my-slug \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" -d @my-slug.json
```

Preview it first with `python -m cli.preview_templates`. Retire one with `DELETE` on the same address.

## Payments (Chapa)

1. In the Chapa dashboard, copy the **test** secret key (`CHASECK_TEST-…`) into `CHAPA_SECRET_KEY`, set
   `PAYMENT_PROVIDER=chapa`, `PUBLIC_API_URL=https://api.example.com` and `WEB_APP_URL=https://photo.example.com`.
2. Under Webhooks, set the URL to `https://api.example.com/api/v1/payments/chapa/webhook` and choose a secret
   hash; put the same value in `CHAPA_WEBHOOK_SECRET`.
3. Restart (`up -d`), open the website's **Credits** page and buy a package with Chapa's test payment details.
   The page shows "Test mode: no real money is taken" while a test key is in use.
4. When that works, swap in the live key (`CHASECK-…`) and restart.

How a payment is confirmed: the API asks Chapa's verify endpoint and adds credits only if the status, reference,
amount, currency and test/live mode all match what was opened. The webhook, the return page and the sweep only
trigger that check; the ledger's idempotency key means a payment is credited once however often it is checked.
Anything that does not match is set to `review` and never credited: look at those with

```bash
curl -H "X-Admin-Token: $ADMIN_TOKEN" "https://api.example.com/api/v1/admin/payments?status=review"
```

Set your own prices (amounts in santim, ETB × 100; payments already opened keep their price):

```bash
curl -X PUT https://api.example.com/api/v1/admin/credit-packages/starter -H "X-Admin-Token: $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": {"en": "Starter", "am": "መነሻ"}, "credits": 10, "price_minor": 15000, "sort_order": 1}'
```

Add `"is_active": false` to hide a package. Telebirr direct is a stub for now (Telebirr is available through Chapa).

## Watching costs

Every paid AI call is logged with its estimated cost. Spend per provider for the last 7 days:

```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production exec postgres \
  psql -U aiphoto -c "select provider, operation, count(*), round(sum(cost_usd)::numeric, 2) usd from ai_calls where created_at > now() - interval '7 days' group by 1, 2 order by usd desc"
```

## Settings worth knowing

| Variable | Default | Why change it |
| -------- | ------- | ------------- |
| `DEVICE_REGISTRATIONS_PER_IP_PER_HOUR` | 60 | New accounts per address. Many Ethiopian mobile users share one public address (carrier-grade NAT), so keep it generous; lower it if you see abuse |
| `STARTER_CREDITS` | 3 | Free credits for each new account |
| `AI_SCENE_RATE_LIMIT_PER_HOUR` / `AI_CUTOUT_RATE_LIMIT_PER_HOUR` | 30 / 60 | Per-account limits on paid AI calls |
| `ALLOW_MOCK_AI_IN_PRODUCTION` | false | `true` only on a staging server without AI keys |
