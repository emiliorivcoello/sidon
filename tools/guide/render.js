// SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
// SPDX-License-Identifier: AGPL-3.0-only
// Pictures and PDFs for the guide. build_guide.py starts this file with one JSON job.
// It uses the Playwright that is already on the computer and asks no other site for anything.
const { chromium } = require('playwright');
const { pathToFileURL } = require('url');
const job = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const designs = ['light', 'dark'];
const url = (p) => pathToFileURL(p).href;

/** All pictures of the page in 1 design, `light` or `dark`. The device of the reader chooses 1 of them. */
async function pictures(browser, design) {
  const folder = `${job.pictures}/${design}`;
  const phone = { viewport: { width: job.phone[0], height: job.phone[1] }, deviceScaleFactor: 2, colorScheme: design, reducedMotion: 'reduce' };
  const shoot = (page, name) => page.screenshot({ path: `${folder}/${name}.png` });
  let page = await browser.newPage(phone);
  await page.goto(url(job.dashboard));
  for (const tab of ['overview', 'cash', 'spending', 'worth', 'portfolio', 'analysis']) {
    // The bar of a phone has no Analysis. The Overview opens it.
    if (tab === 'analysis') { await page.click('[data-pick-tab=overview]'); await page.click('[data-tab=overview] [data-month]:not([hidden]) .all'); } else await page.click(`[data-pick-tab=${tab}]`);
    await shoot(page, `phone-${tab}`);
  }
  await page.evaluate(() => { const head = document.querySelector('[data-tab=analysis] [data-month]:not([hidden]) .systems'); scrollTo(0, scrollY + head.getBoundingClientRect().top - 190); });
  await page.waitForTimeout(200);
  await shoot(page, 'phone-systems');
  await page.click('[data-pick-tab=overview]');
  await page.evaluate(() => scrollTo(0, 0));
  await page.click('#eye');
  await shoot(page, 'phone-hidden');
  await page.close();
  // The large picture needs fewer points, or the file is too heavy for a web page.
  page = await browser.newPage({ ...phone, viewport: { width: 1120, height: 800 }, deviceScaleFactor: 1.5 });
  await page.goto(url(job.dashboard));
  await shoot(page, 'dashboard');
  await page.close();
  // The locked page: the setup code, the keypad, the real test that it opens, and the question about Face ID.
  // Face ID works only on a web address, so this computer serves the page to itself for a moment.
  const text = require('fs').readFileSync(job.locked);
  const server = require('http').createServer((ask, give) => { give.writeHead(ask.url === '/' ? 200 : 404, { 'Content-Type': 'text/html' }); give.end(ask.url === '/' ? text : ''); });
  await new Promise((done) => server.listen(0, '127.0.0.1', done));
  const iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.0 Mobile/15E148 Safari/604.1';
  page = await browser.newPage({ ...phone, userAgent: iphone });
  const face = await page.context().newCDPSession(page);
  await face.send('WebAuthn.enable');
  await face.send('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasResidentKey: true, hasUserVerification: true, hasPrf: true, isUserVerified: true } });
  await page.goto(`http://localhost:${server.address().port}/`);
  await shoot(page, 'phone-new');
  await page.fill('#codebox', job.code.match(/.{6}/g).join('-'));
  await page.evaluate(() => document.activeElement.blur());
  await shoot(page, 'phone-code');
  await page.click('#codego');
  for (const digit of job.passcode.slice(0, 4)) await page.keyboard.press(digit);
  await shoot(page, 'phone-lock');
  for (const digit of job.passcode.slice(4)) await page.keyboard.press(digit);
  await page.waitForSelector('#offer:not([hidden])', { timeout: 60000 });
  await shoot(page, 'phone-face');
  await page.click('#offerno');
  await page.waitForSelector('text=Demo, fake data');
  await page.close();
  page = await browser.newPage({ ...phone, viewport: { width: 1000, height: 660 }, deviceScaleFactor: 1 });
  await page.goto(`http://localhost:${server.address().port}/#code=${job.code}`);
  await page.waitForFunction(() => !document.querySelector('#lock').className);
  await shoot(page, 'desk-lock');
  await page.close();
  await film(browser, { ...phone, deviceScaleFactor: 1, reducedMotion: 'no-preference' }, `http://localhost:${server.address().port}/`, folder);
  server.close();
}

/** The opening, 20 pictures for each second. The clock of the page stands still between 2 pictures, so a slow computer gives the same film. */
async function film(browser, phone, address, folder) {
  const page = await browser.newPage(phone), step = 50;
  let count = 0;
  await page.addInitScript(() => {
    window.move = (time) => document.getAnimations().forEach((a) => {
      if (a.place === undefined) { a.pause(); a.place = 0; } else a.place += time;
      if (a.place < a.effect.getComputedTiming().endTime) a.currentTime = a.place; else a.finish();
    });
  });
  const roll = async (time) => {
    for (let t = 0; t < time; t += step) {
      await page.evaluate((n) => window.move(n), step);
      await page.screenshot({ path: `${folder}/film-${String(count++).padStart(3, '0')}.png` });
      await page.clock.runFor(step);
    }
  };
  await page.clock.install();
  await page.goto(address + '#code=' + job.code);
  await roll(1400);
  for (const digit of job.passcode) { await page.keyboard.press(digit); await roll(step * 2); }
  while (!await page.evaluate(() => !document.querySelector('#lock') || document.querySelector('#lock').classList.contains('leave'))) await new Promise((done) => setTimeout(done, 50));
  await roll(2300);
  await page.close();
}

/** The first picture of the README: the computer and 2 phones on 1 background. */
async function poster(browser, design) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 680 }, deviceScaleFactor: 1.5, colorScheme: design });
  const shot = (name) => 'data:image/png;base64,' + require('fs').readFileSync(`${job.poster}/${design}/${name}.png`).toString('base64');
  const style = `${job.design}body{margin:0;width:1280px;height:680px;overflow:hidden;position:relative;background:var(--banner)}
    img{display:block;width:100%}.win{position:absolute;left:56px;top:54px;width:860px;border-radius:var(--r-large);overflow:hidden;box-shadow:var(--float);background:var(--card)}
    .bar{height:30px;background:var(--bg);display:flex;gap:8px;align-items:center;padding-left:16px}.bar i{width:11px;height:11px;border-radius:var(--r-full);background:var(--mark)}
    .phone{position:absolute;width:262px;border:9px solid var(--frame);border-radius:42px;overflow:hidden;box-shadow:var(--float);background:var(--card)}`;
  await page.setContent(`<style>${style}</style><div class="win"><div class="bar"><i></i><i></i><i></i></div><img src="${shot('dashboard')}"></div>
    <div class="phone" style="left:744px;top:112px"><img src="${shot('phone-spending')}"></div><div class="phone" style="left:980px;top:58px"><img src="${shot('phone-portfolio')}"></div>`);
  await page.evaluate(() => Promise.all([...document.images].map((i) => i.decode())));
  await page.screenshot({ path: `${job.poster}/${design}/poster.png` });
  await page.close();
}

async function papers(browser) {
  for (const { html, pdf, title } of job.papers) {
    const page = await browser.newPage();
    await page.emulateMedia({ media: 'print' }); // Before the page opens, so that it takes the pictures for paper.
    await page.goto(url(html));
    await page.evaluate(() => Promise.all([...document.images].map((i) => i.decode())));
    const style = 'width:100%;padding:0 13mm;font:8px Liberation Sans,Arial,sans-serif;color:${job.foot};display:flex;justify-content:space-between';
    await page.pdf({
      path: pdf, preferCSSPageSize: true, printBackground: true, tagged: true, outline: true, displayHeaderFooter: true, headerTemplate: '<span></span>',
      footerTemplate: `<div style="${style}"><span>${title}</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>`,
    });
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try { if (job.pictures) await Promise.all(designs.map((design) => pictures(browser, design))); if (job.poster) await Promise.all(designs.map((design) => poster(browser, design))); if (job.papers) await papers(browser); } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
