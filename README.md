# AI Photo

AI product photos for small sellers in Ethiopia (Telegram, TikTok, Instagram, Facebook). The product's own
pixels are never changed by AI: the product is cut out, only the background is generated, and the original
cut-out is composited on top.

| Folder                | What                                                                       |
| --------------------- | -------------------------------------------------------------------------- |
| `backend/`            | Python FastAPI API + Celery workers                                        |
| `backend/ai_gateway/` | The only module that calls external AI providers (step 2)                  |
| `web/`                | Web app: React, TypeScript, Vite, Tailwind (the MVP front end)             |
| `mobile/`             | Flutter app for Android, paused (analyzer-clean, not yet run on a device)  |

## Status

| Step | What                                            | State |
| ---- | ----------------------------------------------- | ----- |
| 1    | Backend skeleton, docker-compose, DB models     | done  |
| 2    | AI gateway (mocks, then real providers)         | done (live calls wait on provider billing) |
| 3    | Compositing pipeline + CLI                      | done  |
| 4    | Web app: photo → cut-out → touch-up → background → text → export | done |
| 5    | Templates, batch mode, brand kit                | done  |
| -    | Video ads (Tier 1, product-safe)                | done  |
| -    | Deployment (Droplet + R2 + cPanel), CI          | done (not yet run on a real server) |
| 6    | Buying credits: Chapa (Telebirr direct stub), prices in ETB | done (tested against a fake Chapa; needs a Chapa test key) |

Not in the MVP for now: phone sign-in (each install gets an anonymous device account). `users.phone` is
nullable so it can be added later without migrating existing data.

## Deploying

Production setup (DigitalOcean Droplet + Cloudflare R2 + cPanel, like LeyuBid), CI and daily jobs:
[deploy/README.md](deploy/README.md).

## Run locally

Needs Docker and [uv](https://docs.astral.sh/uv/) (Python 3.12+).

```bash
cp .env.example .env
cp .env.example backend/.env
docker compose up -d postgres redis minio minio-init
cd backend
uv sync
uv run alembic upgrade head
uv run python -m cli.seed_templates      # the 10 starter templates (safe to re-run)
uv run uvicorn app.main:app --reload
```

- API docs: http://localhost:8000/docs
- Health: `GET /health` (process up), `GET /health/ready` (database, Redis, storage)
- MinIO console: http://localhost:9001 (minioadmin / minioadmin)

Everything in Docker: `docker compose --profile app up -d --build`.

When testing on a real phone, set `S3_PUBLIC_ENDPOINT_URL` to your computer's LAN address
(e.g. `http://192.168.1.20:9000`) so presigned URLs work from the phone.

> MinIO no longer publishes community images to Docker Hub; the compose file uses the last
> `quay.io/minio/minio` release. Any S3-compatible store works (set `S3_ENDPOINT_URL`).

## Tests

```bash
cd backend
uv run pytest          # needs Postgres, Redis and S3 from docker compose
uv run ruff check . && uv run ruff format --check .
```

Tests build their own database (`aiphoto_test`, override with `TEST_DATABASE_URL`) from the Alembic
migrations, so the migrations are tested too. Redis tests use database 15.

## API (so far)

All under `/api/v1`. Authenticated calls send `Authorization: Bearer <device token>`.

| Method | Path                       | Purpose                                                                 |
| ------ | -------------------------- | ----------------------------------------------------------------------- |
| POST   | `/devices`                 | New install → anonymous account, token (shown once), starter credits    |
| GET    | `/me`                      | Plan, locale, credit balance                                            |
| GET    | `/credits`                 | Balance + ledger, newest first (`before_id` cursor)                     |
| GET    | `/credit-packages`         | Packages (price in santim, ETB × 100) and which payment providers work   |
| POST   | `/payments/checkout`       | Open a payment (`Idempotency-Key` required) → Chapa checkout URL        |
| GET    | `/payments/{tx_ref}`       | A payment; a pending one is checked with Chapa (the return page polls)   |
| POST   | `/payments/chapa/webhook`  | Chapa webhook (signature checked; only triggers a verify)               |
| POST   | `/uploads`                 | Asset id + presigned PUT URL (max 8 MB, JPEG/PNG/WebP)                  |
| POST   | `/uploads/{id}/url`        | Fresh PUT URL if the old one expired mid-retry                          |
| POST   | `/uploads/{id}/complete`   | Server checks the bytes are a real image, records size/hash, marks ready |
| GET    | `/assets/{id}`             | Asset metadata + presigned GET URL                                      |

## Web app (`web/`)

React 19, TypeScript, Vite, Tailwind, TanStack Query; the API client is typed from the backend's OpenAPI
document. Built for phone browsers on slow connections: about 110 KB of JavaScript (gzip), fonts loaded only when
used, photos compressed in the browser to at most 1600 px (~200–400 KB) before upload.

```bash
cd backend && uv run uvicorn app.main:app --reload                          # API on :8000
cd backend && uv run celery -A app.workers.celery_app worker -Q default,batch   # AI jobs
cd web && cp .env.example .env && npm install && npm run dev                # http://localhost:5173
```

Flow: take or pick a photo → the server cuts the product out (BiRefNet; the browser has no free on-device
segmenter) → touch-up brush (erase/restore, undo) → editor (1:1, 4:5, 9:16; colours, gradients, AI scenes for
credits; Amharic/Latin text with labels; logo; drag, pinch and twist to move, resize and rotate; shadow) → export
at every preset size, rendered in the browser with the same painter as the editor, then download or share
(Web Share API: Telegram, TikTok… on Android). Free plan exports carry a small watermark.

There is no sign-in yet: the first visit creates an anonymous account and keeps its token in local storage.

| Command                  | What                                                                  |
| ------------------------ | --------------------------------------------------------------------- |
| `npm run check`          | Typecheck, lint, format, translation check, tests, build              |
| `npm run api:types`      | Regenerate `src/api/schema.d.ts` (after `uv run python -m cli.export_openapi ../web/api/openapi.json`) |
| `npm run i18n:check`     | Every English sentence has Amharic (`src/i18n/am.ts`; needs a native-speaker review) |
| `node scripts/e2e.cjs photo.jpg out/` | Whole flow in a real browser against a running backend, with screenshots |

Storage must allow the web origin (CORS) for presigned uploads and downloads. MinIO allows all origins by default;
on AWS S3 or R2 add a bucket CORS rule for `GET` and `PUT` from your site. The API's allowed origins are
`CORS_ORIGINS`.

## Templates, brand kit, batch mode

**Templates** are layer-JSON documents (`backend/templates/seed/*.json`, 10 starters: new stock ×2, sale ×2,
price tag in birr ×2, Meskel, Genna, Fasika, Enkutatash). They are served by `GET /api/v1/templates`; the web app
caches them and asks only for what changed (`?since_revision=N`), so new templates appear without an app release.
A template can use:

| In the JSON | Filled with |
| ----------- | ----------- |
| `{"placeholder": "product"}` image on a product layer | the seller's cut-out, placed by the standard rule (fit 72%×62%, stand on the line at 86% height) |
| `{"brand": "logo"}` image on a logo layer | the brand-kit logo (layer dropped if there is none) |
| text tokens `{{shop_name}}` `{{telegram}}` `{{phone}}` `{{price}}` | brand kit / the price the seller types; a text layer whose tokens are all empty is dropped, separators `·` are tidied |
| colours `@primary` / `@secondary` | brand colours, else the template's `defaults`, else green/gold |
| `suggested_scene` | the AI scene preset offered with it (generated only if the seller asks) |

Add or change a template without an app update:

```bash
uv run python -m cli.preview_templates /tmp/preview.jpg --dir my-templates/   # check how it renders first
curl -X PUT http://localhost:8000/api/v1/admin/templates/my-slug \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" -d @my-templates/my-slug.json
curl -X DELETE http://localhost:8000/api/v1/admin/templates/my-slug -H "X-Admin-Token: $ADMIN_TOKEN"   # retire
```

The Amharic greetings in the holiday templates need review by a native speaker.

**Brand kit** (`GET/PUT /api/v1/brand-kit`): shop name, Telegram handle, phone, two colours, logo, and
"auto-apply", which adds the logo and contact line to every new design started without a template.

**Batch mode** (`POST /api/v1/batches`, `GET /api/v1/batches/{id}`): one template (with its own background,
white, or an AI scene) on up to 20 photos, at up to 5 sizes. Runs on the `batch` Celery queue: server cut-out per
photo (free, cached), the same layout rules as the web editor (`backend/app/rendering/`), free-plan watermark,
one zip at the end. An AI scene is generated and charged **once per output shape** (4:5 and Telegram share one; the
marketplace format is always white), checked before the job starts; if a scene fails, the job's scene credits are
refunded. One photo failing does not stop the others.

Server text rendering picks a font per character (Noto Sans Ethiopic has no digits or `%`; Latin fonts have no
Ge'ez), and text over an AI scene gets a soft contrasting halo, in both the server and the browser renderer.

`node web/scripts/e2e-step5.cjs <photos-dir> <logo.png> <out-dir>` runs brand kit → template → batch in a browser.

## Video ads (`backend/app/video/`, web page `/video`)

Short product video ads (5, 8 or 10 s; 9:16, 16:9, 1:1, 4:5) made from 1–6 product photos. **The product is never
generated:** every frame shows the seller's real cut-out (same compositing as photos) with programmed camera
motion, so labels, logos and colours stay exact.

1. **AI director** (`gemini-3.5-flash-lite`, free for the seller, rate limited, cached): the seller answers a few
   questions (product, audience, vibe, offer, price, language, shape, length) and gets three storyboards
   (showcase, offer, story): shots with motion and Amharic/English text, plus a voice-over script. Everything the
   model returns is validated and repaired; if it fails, built-in rules write the three angles instead.
2. **Seller edits** each shot (photo, motion, text, position), the script, voice (female/male), music and end card.
3. **Render** on the `video` Celery queue: optional AI scene background (1 credit) and AI voice-over
   (`gemini-3.8-flash-lite-tts`, Amharic and English, 1 credit), then frames composited on the server (slow
   background zoom, product motion with a moving contact shadow, animated text that never covers the product, a
   brand end card with logo, shop name, price, call to action and contacts, free-plan watermark) and encoded with
   FFmpeg to H.264/AAC MP4 at 720p (about 300–400 KB for 8–10 s; ~8 s to render). Credits are kept only if the
   video is delivered.

Music is original and procedural (upbeat, calm, festive), generated in code, so there is nothing to license. To
use licensed tracks instead, put `upbeat.wav`, `calm.wav`, `festive.wav` (44.1 kHz) in `VIDEO_MUSIC_DIR`.

```bash
uv run python -m cli.preview_video /tmp/vid photo1.jpg photo2.jpg     # offline sample videos + frame strip
node web/scripts/e2e-video.cjs photo1.jpg photo2.jpg /tmp/out           # whole flow in a browser
```

Checked live (Dec 2026): the director writes good Amharic plans and spells numbers out for the voice; Amharic
text-to-speech works (24 kHz WAV) but should be reviewed by a native speaker; prices are best written in words.
Gemini clients use the `v1beta` API (the SDK v3 default `v1` rejects speech settings). The per-call USD prices for
the text and speech models in `ai_gateway/pricing.py` are estimates: Google's pricing page was not reachable.

## Compositing (`backend/app/compositing/`)

Deterministic, no AI: product cut-out + background → export.

1. **Trim** the cut-out to the product (transparent padding ignored).
2. **Place**: scale to fit the preset's product box (aspect kept), then either stand it on the
   "floor" line (AI scenes are prompted to leave an empty surface there) or centre it. The app can
   add scale and offset (pinch / drag).
3. **Resize** with premultiplied alpha (no dark fringes).
4. **Edge cleanup**: semi-transparent edge pixels get the colour of nearby opaque product pixels,
   removing the old backdrop's tint (e.g. a green halo from grass). Opaque pixels are not touched.
5. **Shadow** (changes only the background, keeping its hue): `contact` (soft ellipse where the
   product meets the surface) or `soft` (offset blurred silhouette for studio backdrops).
6. **Light wrap**: a little blurred background colour on a thin outer rim so the product sits in the
   scene. The interior is bit-exact (tested).
7. **Export** as progressive JPEG without metadata, lowering quality if the file is over the preset's limit.

| Preset               | Size        | Placement | Notes |
| -------------------- | ----------- | --------- | ----- |
| `instagram_square`   | 1080×1080   | floor     | Instagram / Facebook 1:1 |
| `instagram_portrait` | 1080×1350   | floor     | Instagram / Facebook 4:5 |
| `story`              | 1080×1920   | floor     | TikTok / Stories; product kept above the bottom ~20% covered by captions and buttons |
| `telegram`           | 1024×1280   | floor     | Telegram re-compresses to 1280 px on the long side; exporting at that size avoids a second resample |
| `marketplace_white`  | 2000×2000   | centre    | Pure #FFFFFF, product 85% of the frame, no shadow |

Try it on a folder of photos:

```bash
cd backend
uv run python -m cli.make_samples /tmp/samples           # synthetic test photos, if you have none
uv run python -m cli.composite /tmp/samples /tmp/out \
    -b white -b "gradient:#fdfbfb,#e2d1c3" -b "#1f6f5c" -b scene:wood-table \
    --cutout auto --scene-provider mock
# --cutout replicate and --scene-provider gemini|fal call the real (paid) providers
```

It writes one JPEG per photo × background × preset, plus `contact_sheet.jpg`. `--cutout corner` is
an offline stand-in for photos on a plain backdrop: it keeps enclosed holes (inside a mug handle)
filled, which the real segmenters don't.

Live provider check (calls each real API once, ~$0.10): `uv run python -m cli.smoke_providers --out /tmp/smoke`.

## Data model

| Table           | Notes                                                                                          |
| --------------- | ---------------------------------------------------------------------------------------------- |
| `users`         | Anonymous for now; `plan` free/pro (pro = no watermark)                                        |
| `device_tokens` | Only the SHA-256 of each token is stored                                                       |
| `brand_kits`    | Shop name, logo, colours, Telegram handle, phone, auto-apply                                   |
| `assets`        | Every stored file (original, cutout, mask, background, logo, export, thumbnail); originals expire after 30 days |
| `projects`      | Saved editor documents (layer JSON)                                                            |
| `templates`     | Layer JSON, names in en/am, `revision` from a sequence so the app can sync "changed since N"   |
| `jobs`, `batch_items` | Queued work with progress; idempotency key per user                                     |
| `ai_calls`      | One row per provider attempt: provider, model, latency, cost in USD, user                      |
| `batch_items.outputs` | One entry per export size of a batch photo                                              |
| `ai_cache`      | Result cache by hash of (operation, input image, prompt, settings, model)                       |
| `credit_ledger` | Append-only. See below                                                                         |
| `credit_packages` | What can be bought: credits, Pro days, price in santim (ETB × 100)                           |
| `payments`      | One purchase: amount and credits copied from the package at checkout; pending/paid/failed/review/expired |
| `payment_events` | Every webhook as received, signature valid or not                                            |

### Credit ledger

Every grant, spend, refund and adjustment is a row; nothing is updated or deleted. Each write locks the
user's row first, so `balance_after` is an exact running total and the balance is the latest row.
The database itself enforces `balance_after >= 0`, `delta <> 0` and that the sign matches the kind.
Every write has an idempotency key (unique per user), so a retried request never charges twice.
An AI scene will spend credits *before* the paid call and get an automatic refund row if every provider fails.

Bought credits are a `topup` row with the idempotency key `payment:<tx_ref>`, written only after Chapa's verify
answer matches the payment exactly (status, reference, amount, currency, test/live). A Pro package also extends
`plan_expires_at` (stacking on top of time left). Webhooks, the return page and a 5-minute sweep all only trigger
that verify, so a payment is credited once however many of them arrive. See `deploy/README.md` → Payments.

## Cost per operation

Filled in properly in step 2 once checked against live API calls. Current list prices (Dec 2026):

| Operation                         | Provider                     | Est. cost (USD) | Credits |
| --------------------------------- | ---------------------------- | --------------- | ------- |
| Cut-out on phone                  | ML Kit / Apple Vision        | 0               | free    |
| Cut-out on server (fallback)      | Replicate BiRefNet           | ~0.001–0.003    | free    |
| AI scene, 1K                      | Gemini `gemini-nano-banana-2.1` | ~0.034–0.045 | 1       |
| AI scene, fallback                | fal FLUX.1 Kontext Pro       | 0.04            | 1       |
| Composite, text, export, batch render | own server               | ~0              | free    |
| Video director (storyboards)      | Gemini `gemini-3.5-flash-lite` | ~0.0005 (estimate) | free |
| Video voice-over                  | Gemini `gemini-3.8-flash-lite-tts` | ~0.002 (estimate) | 1 |
| Video AI background               | same as an AI scene          | ~0.034–0.045    | 1       |
| Video render (FFmpeg, ~8 s CPU)   | own server                   | ~0              | free    |

### Credit prices (placeholders: set your own)

| Package     | Credits | Extra             | Price   | Per credit |
| ----------- | ------- | ----------------- | ------- | ---------- |
| Starter     | 10      |                   | 150 ETB | 15 ETB     |
| Shop        | 30      |                   | 400 ETB | ~13.3 ETB  |
| Pro month   | 60      | 30 days, no watermark | 900 ETB | 15 ETB |

The most a credit can cost us is one AI scene (~US$0.045 at list price). Before going live, check the margin
at the day's exchange rate after Chapa's fee (see your Chapa agreement), then set real prices with
`PUT /api/v1/admin/credit-packages/{code}` (see `deploy/README.md` → Payments).
