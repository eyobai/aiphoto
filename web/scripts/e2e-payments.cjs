/**
 * Buying credits in a real browser: credits page → checkout → (test) Chapa page → return page → balance.
 * Needs the backend running with a Chapa TEST key (PAYMENT_PROVIDER=chapa, CHAPA_SECRET_KEY=CHASECK_TEST-…).
 * The checkout page's "pay" control differs between Chapa and a local fake; pass its selector if needed.
 *
 *   node scripts/e2e-payments.cjs <out-dir> [base-url] [pay-selector]
 */
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const [outDir, base = 'http://localhost:5173', paySelector = '#pay'] = process.argv.slice(2);
if (!outDir) {
  console.error('usage: node scripts/e2e-payments.cjs <out-dir> [base-url] [pay-selector]');
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const step = (msg) => console.log(`- ${msg}`);
const shot = (page, name) => page.screenshot({ path: path.join(outDir, name), fullPage: true });

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));

  await page.goto(`${base}/credits`);
  await page.getByText('Starter').waitFor();
  const before = Number((await page.getByTestId('balance').innerText()).replace(/\D/g, ''));
  step(`credits page: balance ${before}, packages shown`);
  await shot(page, 'credits.png');

  await page.locator('li', { hasText: 'Starter' }).getByRole('button').click();
  await page.waitForURL((u) => !u.href.startsWith(base));
  step(`sent to checkout: ${page.url()}`);
  await shot(page, 'checkout.png');
  await page.locator(paySelector).click();

  await page.waitForURL(/\/payments\/return\?tx_ref=/, { timeout: 60_000 });
  await page.getByText('Payment received').waitFor({ timeout: 60_000 });
  step('back on the site: payment received');
  await shot(page, 'return.png');

  await page.getByRole('link', { name: 'Credits' }).last().click();
  await page.getByText('Bought').first().waitFor();
  const after = Number((await page.getByTestId('balance').innerText()).replace(/\D/g, ''));
  step(`balance ${before} → ${after}`);
  if (after !== before + 10) throw new Error(`expected ${before + 10} credits, got ${after}`);

  // Amharic
  await page.getByRole('button', { name: 'Language' }).click();
  await page.getByText('ክሬዲት ይግዙ').waitFor();
  await shot(page, 'credits-am.png');
  step('Amharic credits page');

  if (errors.length) throw new Error(`page errors: ${errors.join('; ')}`);
  await browser.close();
  console.log('OK');
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
