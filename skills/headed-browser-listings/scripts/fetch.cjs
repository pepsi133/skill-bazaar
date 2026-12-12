// fetch.cjs - read pages with a visible, persistent Chromium (Playwright).
// Usage: node fetch.cjs <jobs.json> <outdir>   jobs = [{"id":"x","url":"https://...","wait":6}]
// Env: PROFILE_DIR (default ./profile next to this script), HOLD_MS (how long blocked tabs stay
// open for a human, default 600000), DISPLAY etc. for the window.
// Blocked pages (captcha / bot check) stay open in their own tab for the human. The script
// re-captures them once the block is gone, or closes them when HOLD_MS runs out or when the
// file <outdir>/.release appears (touch it when the results are no longer needed).
const { chromium } = require('playwright');
const fs = require('fs'); const path = require('path');
const [,, listFile, outDir] = process.argv;
if (!listFile || !outDir) { console.error('usage: node fetch.cjs <jobs.json> <outdir>'); process.exit(2); }
fs.mkdirSync(outDir, { recursive: true });
const jobs = JSON.parse(fs.readFileSync(listFile, 'utf8'));
const PROFILE = process.env.PROFILE_DIR || path.join(__dirname, 'profile');
const HOLD_MS = +(process.env.HOLD_MS || 600000);
const RELEASE = path.join(outDir, '.release');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const rnd = (a, b) => a + Math.random() * (b - a);
const BLOCK = /captcha|potwierd[zź],? że jesteś człowiekiem|jesteś robotem|verify you are (a )?human|are you a robot|access denied|zugriff verweigert|unusual traffic|press (and|&) hold|datadome|px-captcha|cf-chl|attention required/i;
async function human(page, secs) {
  const end = Date.now() + secs * 1000;
  while (Date.now() < end) {
    await page.mouse.move(rnd(100, 1300), rnd(100, 800), { steps: Math.round(rnd(8, 25)) });
    if (Math.random() < 0.5) await page.mouse.wheel(0, rnd(-200, 600));
    await sleep(rnd(250, 900));
  }
}
async function consent(page) {
  for (const sel of ['button:has-text("Zgadzam się")', 'button:has-text("Akceptuj")', 'button:has-text("Zaakceptuj")', 'button:has-text("Accept")', 'button:has-text("Alle akzeptieren")']) {
    const b = page.locator(sel).first();
    if (await b.isVisible().catch(() => false)) { await b.click().catch(() => {}); await sleep(800); return; }
  }
}
async function isBlocked(page) {
  const t = await page.evaluate(() => (document.title + ' ' + document.body.innerText.slice(0, 4000) + ' ' + document.documentElement.innerHTML.slice(0, 20000))).catch(() => '');
  return BLOCK.test(t) && t.length < 60000;
}
async function save(page, id) {
  const txt = await page.evaluate(() => document.body.innerText.slice(0, 300000));
  const links = await page.evaluate(() => [...document.querySelectorAll('a[href]')].map(a => a.href).filter((h, i, s) => s.indexOf(h) === i).slice(0, 2000));
  fs.writeFileSync(path.join(outDir, id + '.txt'), page.url() + '\n' + (await page.title()) + '\n\n' + txt);
  fs.writeFileSync(path.join(outDir, id + '.links.json'), JSON.stringify(links));
  await page.screenshot({ path: path.join(outDir, id + '.png') });
  return txt.length;
}
(async () => {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false, viewport: { width: 1400, height: 900 }, locale: 'pl-PL',
    args: ['--disable-blink-features=AutomationControlled'] });
  let page = ctx.pages()[0] || await ctx.newPage();
  const held = [];
  for (const j of jobs) {
    try {
      await page.goto(j.url, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await human(page, j.wait || 6); await consent(page); await human(page, 2);
      if (await isBlocked(page)) {
        await page.screenshot({ path: path.join(outDir, j.id + '.blocked.png') });
        console.log('BLOCKED', j.id, '- tab left open for the human');
        held.push({ page, id: j.id }); page = await ctx.newPage(); continue;
      }
      console.log('OK', j.id, await save(page, j.id));
    } catch (e) { console.log('FAIL', j.id, String(e).slice(0, 200)); }
  }
  if (held.length) {
    console.log('WAITING up to', HOLD_MS / 1000, 's for', held.length, 'blocked tab(s); touch', RELEASE, 'to stop early');
    const end = Date.now() + HOLD_MS;
    while (held.length && Date.now() < end && !fs.existsSync(RELEASE)) {
      for (let i = held.length - 1; i >= 0; i--) {
        const h = held[i];
        if (h.page.isClosed()) { console.log('CLOSED-BY-HUMAN', h.id); held.splice(i, 1); continue; }
        if (!(await isBlocked(h.page))) { await sleep(3000); console.log('UNBLOCKED', h.id, await save(h.page, h.id).catch(() => 0)); await h.page.close().catch(() => {}); held.splice(i, 1); }
      }
      await sleep(5000);
    }
    for (const h of held) console.log('GAVE-UP', h.id);
  }
  if (!process.env.KEEP) await ctx.close();
})();
