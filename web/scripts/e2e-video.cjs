/**
 * Video ad flow in a real browser against a running backend (mock AI providers are fine):
 * photos -> AI director questions -> 3 ideas -> edit -> render -> play the MP4.
 *
 *   node scripts/e2e-video.cjs <photo1> <photo2> <out-dir> [base-url]
 */
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const [p1, p2, outDir, base = 'http://localhost:5173'] = process.argv.slice(2);
if (!p1 || !p2 || !outDir) {
  console.error('usage: node scripts/e2e-video.cjs <photo1> <photo2> <out-dir> [base-url]');
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const step = (m) => console.log(`- ${m}`);

(async () => {
  const browser = await chromium.launch();
  const page = await (
    await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  ).newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const shot = (n) => page.screenshot({ path: path.join(outDir, `${n}.png`), fullPage: true });

  await page.goto(`${base}/video`);
  const credits = async () =>
    Number(
      (
        await page
          .getByText(/✦ \d+ credit/)
          .first()
          .textContent()
      ).match(/\d+/)[0],
    );
  await page
    .getByText(/✦ \d+ credit/)
    .first()
    .waitFor();
  const start = await credits();
  await page.getByTestId('video-photos').setInputFiles([p1, p2]);
  // A unique product name per run: identical voice-over scripts are (correctly) served from the cache for free.
  await page.getByLabel('What is the product?').fill(`የወይራ ዘይት ${Date.now() % 100000}`);
  await page.getByLabel('Who is it for?').fill('የቤት እመቤቶች');
  await page.getByRole('button', { name: 'Festive' }).click();
  await page.getByLabel('Offer (optional)').fill(`${10 + (Date.now() % 40)}% ቅናሽ`); // unique, see above
  await page.getByLabel('Price (birr)').fill('1500');
  await page.getByRole('button', { name: 'Get 3 ideas' }).click();
  await page
    .getByRole('button', { name: /ቅናሽ|Offer/ })
    .first()
    .waitFor();
  const ideas = await page
    .locator('section')
    .filter({ hasText: 'Choose an idea' })
    .getByRole('button')
    .count();
  step(`AI director: ${ideas} ideas`);
  await page.locator('section').filter({ hasText: 'Choose an idea' }).getByRole('button').nth(1).click();
  await page.getByLabel('Headline').first().fill('የመስቀል ቅናሽ!');
  await page.getByRole('button', { name: /Make video · ✦ 2 credits/ }).waitFor({ timeout: 60_000 });
  await shot('1-plan');
  step('storyboard edited; cost shown as 2 credits (AI scene + voice-over)');
  const t0 = Date.now();
  await page.getByRole('button', { name: /Make video/ }).click();
  const video = page.getByTestId('result-video');
  await video.waitFor({ timeout: 120_000 });
  const info = await video.evaluate(
    (v) =>
      new Promise((resolve) => {
        const done = () => resolve({ duration: v.duration, w: v.videoWidth, h: v.videoHeight });
        if (v.readyState >= 1) done();
        else v.addEventListener('loadedmetadata', done, { once: true });
      }),
  );
  step(
    `video ready in ${((Date.now() - t0) / 1000).toFixed(1)} s and playable in the browser: ${info.w}x${info.h}, ${info.duration.toFixed(1)} s`,
  );
  await page.waitForFunction((n) => document.body.innerText.includes(`✦ ${n} credit`), start - 2, {
    timeout: 10_000,
  });
  step(`credits ${start} -> ${await credits()}`);
  const url = await page.getByRole('link', { name: 'Download video' }).getAttribute('href');
  fs.writeFileSync(path.join(outDir, 'video.mp4'), Buffer.from(await (await fetch(url)).arrayBuffer()));
  await page.waitForTimeout(1500);
  await shot('2-result');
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
