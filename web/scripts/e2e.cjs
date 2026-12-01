/**
 * End-to-end run of the whole flow in a real browser, against a running backend (mock AI providers are fine):
 * photo -> server cut-out -> touch-up -> editor (gradient, Amharic text, AI scene) -> export (downloads).
 *
 *   node scripts/e2e.cjs <photo.jpg> <out-dir> [base-url]
 *
 * Needs the API on :8000, its Celery worker, storage, and the web app (npm run dev) on :5173.
 */
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const [photo, outDir, base = 'http://localhost:5173'] = process.argv.slice(2);
if (!photo || !outDir) {
  console.error('usage: node scripts/e2e.cjs <photo.jpg> <out-dir> [base-url]');
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

const step = (msg) => console.log(`- ${msg}`);

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    hasTouch: true,
    acceptDownloads: true,
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const shot = (name) => page.screenshot({ path: path.join(outDir, `${name}.png`) });
  const credits = async () => Number((await page.getByText(/✦ \d+ credit/).textContent()).match(/\d+/)[0]);

  await page.goto(base);
  await page.getByText(/✦ \d+ credit/).waitFor();
  const startCredits = await credits();
  step(`home page, ${startCredits} credits`);
  await shot('1-home');

  await page.getByTestId('gallery-input').setInputFiles(photo);
  const t0 = Date.now();
  await page.getByText('Fix the edges').waitFor({ timeout: 60_000 });
  step(`cut-out ready in ${((Date.now() - t0) / 1000).toFixed(1)} s (compress + upload + server cut-out)`);

  // One erase stroke across a corner, to exercise the brush.
  const brush = await page.getByTestId('brush').boundingBox();
  await page.mouse.move(brush.x + 10, brush.y + 10);
  await page.mouse.down();
  await page.mouse.move(brush.x + 60, brush.y + 40, { steps: 8 });
  await page.mouse.up();
  await page.getByRole('button', { name: 'Undo' }).waitFor({ state: 'visible' });
  step('touch-up brush stroke applied (undo enabled)');
  await shot('2-touch-up');

  await page.getByRole('button', { name: 'Next' }).click();
  await page.getByTestId('editor-canvas').waitFor();
  step('editor open with the product placed');

  await page.getByRole('button', { name: 'Background' }).click();
  await page.getByRole('tab', { name: 'Gradients' }).click();
  await page.locator('section[aria-label="Background"] .grid button').first().click();
  step('gradient background');

  await page.getByRole('button', { name: 'Text' }).click();
  await page.getByRole('textbox', { name: 'Text' }).fill('ቅናሽ 20% — 1,500 ብር');
  await page.getByLabel('Label', { exact: true }).check();
  await page.locator('section[aria-label="Text"]').getByRole('button', { name: 'Close' }).click();
  step('Amharic price label added');
  await shot('3-editor-gradient-text');

  await page.getByRole('button', { name: 'Background' }).click();
  await page.getByRole('tab', { name: 'AI scene' }).click();
  await page.getByRole('button', { name: 'Wooden table' }).click();
  const t1 = Date.now();
  await page.getByRole('button', { name: /Create scene/ }).click();
  await page.getByText(/Creating your scene/).waitFor();
  await page.getByRole('button', { name: /Create scene/ }).waitFor({ timeout: 90_000 });
  const alert = await page.getByRole('alert').count();
  if (alert) throw new Error(`AI scene failed: ${await page.getByRole('alert').textContent()}`);
  await page.waitForFunction((n) => document.body.innerText.includes(`✦ ${n} credit`), startCredits - 1);
  step(
    `AI scene (mock provider) in ${((Date.now() - t1) / 1000).toFixed(1)} s, credits ${startCredits} -> ${await credits()}`,
  );
  await page.locator('section[aria-label="Background"]').getByRole('button', { name: 'Close' }).click();
  await shot('4-editor-ai-scene');

  await page.getByRole('link', { name: 'Save' }).click();
  await page.getByLabel('White background (marketplace)').check();
  const downloads = [];
  page.on('download', (d) => downloads.push(d));
  await page.getByRole('button', { name: 'Download' }).click();
  await page.getByText(/4 photos ready/).waitFor({ timeout: 60_000 });
  await page.waitForTimeout(500);
  for (const d of downloads) await d.saveAs(path.join(outDir, d.suggestedFilename()));
  step(
    `exported and downloaded: ${downloads.map((d) => d.suggestedFilename().replace(/-\d+\.jpg$/, '')).join(', ')}`,
  );
  await shot('5-export');

  await page.getByRole('button', { name: 'Language' }).click();
  await page.goto(base);
  await page.getByText('ፎቶ አንሳ').waitFor();
  await shot('6-home-amharic');
  step('Amharic UI');

  await browser.close();
  if (errors.length) {
    console.error('browser errors:\n' + errors.join('\n'));
    process.exit(1);
  }
  console.log('OK');
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
