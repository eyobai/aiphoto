/**
 * End-to-end run of brand kit, templates and batch mode in a real browser against a running backend
 * (mock AI providers are fine; templates must be seeded: `uv run python -m cli.seed_templates`).
 *
 *   node scripts/e2e-step5.cjs <photos-dir> <logo.png> <out-dir> [base-url]
 */
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const [photosDir, logo, outDir, base = 'http://localhost:5173'] = process.argv.slice(2);
if (!photosDir || !logo || !outDir) {
  console.error('usage: node scripts/e2e-step5.cjs <photos-dir> <logo.png> <out-dir> [base-url]');
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const photos = fs
  .readdirSync(photosDir)
  .filter((f) => /\.(jpe?g|png)$/i.test(f) && !f.startsWith('logo'))
  .map((f) => path.join(photosDir, f));
const step = (msg) => console.log(`- ${msg}`);

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    hasTouch: true,
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const shot = (name, fullPage = false) =>
    page.screenshot({ path: path.join(outDir, `${name}.png`), fullPage });
  const credits = async () =>
    Number(
      (
        await page
          .getByText(/✦ \d+ credit/)
          .first()
          .textContent()
      ).match(/\d+/)[0],
    );

  // Brand kit
  await page.goto(`${base}/brand`);
  await page.getByLabel('Shop name').fill('Abeba Shop');
  await page.getByLabel('Telegram channel or username').fill('abebashop');
  await page.getByLabel('Phone').fill('0911 234 567');
  await page.getByTestId('logo-input').setInputFiles(logo);
  await page.getByText('Logo added').waitFor();
  await page.getByRole('button', { name: 'Save brand kit' }).click();
  await page.getByRole('button', { name: /Saved/ }).waitFor();
  step('brand kit saved with logo');
  await shot('1-brand-kit', true);

  // Templates
  await page.goto(`${base}/templates`);
  await page.getByRole('button', { name: /Price tag in birr/ }).waitFor();
  const count = await page.locator('main .grid > button').count();
  await page.waitForTimeout(500); // previews draw after fonts load
  await shot('2-templates');
  await page.getByRole('button', { name: /Price tag in birr/ }).click();
  await page.getByLabel('Price (birr)').fill('2,500');
  await page.getByTestId('template-photo-input').setInputFiles(photos[0]);
  await page.getByText('Fix the edges').waitFor({ timeout: 60_000 });
  await page.getByRole('button', { name: 'Next' }).click();
  await page.getByTestId('editor-canvas').waitFor();
  await page.waitForTimeout(500);
  step(`${count} templates shown; "Price tag" applied with price, brand footer and logo`);
  await shot('3-editor-from-template');

  // Batch
  await page.goto(`${base}/batch`);
  const startCredits = await credits();
  await page.getByTestId('batch-input').setInputFiles(photos);
  await page.getByText(`${photos.length} photos chosen`).waitFor();
  await page.getByRole('button', { name: /Sale \/ discount/ }).click();
  await page.getByRole('button', { name: 'AI scene', exact: true }).click();
  await page.getByLabel('TikTok / Stories 9:16').check();
  await page.waitForTimeout(400);
  await shot('4-batch-setup', true);
  const t0 = Date.now();
  await page.getByRole('button', { name: /Make \d+ photos/ }).click();
  await page.getByRole('link', { name: 'Download all (zip)' }).waitFor({ timeout: 180_000 });
  const done = await page.getByText(/Done: \d+ of \d+ photos ready/).textContent();
  step(`batch of ${photos.length} photos x 3 sizes in ${((Date.now() - t0) / 1000).toFixed(1)} s: "${done}"`);
  await page.waitForFunction((n) => document.body.innerText.includes(`✦ ${n} credit`), startCredits - 2, {
    timeout: 10_000,
  });
  step(
    `credits ${startCredits} -> ${await credits()} (AI scene charged once per shape: 4:5/Telegram and 9:16)`,
  );
  const zipUrl = await page.getByRole('link', { name: 'Download all (zip)' }).getAttribute('href');
  const zip = await (await fetch(zipUrl)).arrayBuffer();
  fs.writeFileSync(path.join(outDir, 'batch.zip'), Buffer.from(zip));
  step(`zip downloaded: ${(zip.byteLength / 1024).toFixed(0)} KB`);
  await page.waitForTimeout(800);
  await shot('5-batch-done', true);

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
