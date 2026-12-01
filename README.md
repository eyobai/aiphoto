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

Not in the MVP for now: phone sign-in (each install gets an anonymous device account) and payments
(credits are granted, not bought). The schema already allows both to be added without migrations of
existing data: `users.phone` is nullable and the credit ledger has a `topup` kind.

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

### Credit ledger

Every grant, spend, refund and adjustment is a row; nothing is updated or deleted. Each write locks the
user's row first, so `balance_after` is an exact running total and the balance is the latest row.
The database itself enforces `balance_after >= 0`, `delta <> 0` and that the sign matches the kind.
Every write has an idempotency key (unique per user), so a retried request never charges twice.
An AI scene will spend credits *before* the paid call and get an automatic refund row if every provider fails.

## Cost per operation

Filled in properly in step 2 once checked against live API calls. Current list prices (Dec 2026):

| Operation                         | Provider                     | Est. cost (USD) | Credits |
| --------------------------------- | ---------------------------- | --------------- | ------- |
| Cut-out on phone                  | ML Kit / Apple Vision        | 0               | free    |
| Cut-out on server (fallback)      | Replicate BiRefNet           | ~0.001–0.003    | free    |
| AI scene, 1K                      | Gemini `gemini-nano-banana-2.1` | ~0.034–0.045 | 1       |
| AI scene, fallback                | fal FLUX.1 Kontext Pro       | 0.04            | 1       |
| Composite, text, export, batch render | own server               | ~0              | free    |
