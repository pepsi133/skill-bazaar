// android-cdp-read.mjs - read pages in Chrome on an Android phone over adb (fallback when a site
// blocks the desktop browser). Needs: adb device attached, Chrome on the phone, and
//   adb forward tcp:9333 localabstract:chrome_devtools_remote
// Usage: node android-cdp-read.mjs <jobs.json> <outdir> [port]   jobs = [{"id":"x","url":"https://..."}]
// Writes <outdir>/<id>.txt (URL, title, page text). Uses the first open Chrome tab.
import fs from 'fs'; import path from 'path';
const [,, listFile, outDir, port = '9333'] = process.argv;
if (!listFile || !outDir) { console.error('usage: node android-cdp-read.mjs <jobs.json> <outdir> [port]'); process.exit(2); }
fs.mkdirSync(outDir, { recursive: true });
const jobs = JSON.parse(fs.readFileSync(listFile, 'utf8'));
const tabs = await (await fetch('http://127.0.0.1:' + port + '/json')).json();
const tab = tabs.find(t => t.type === 'page');
if (!tab) { console.error('no Chrome tab: open one on the phone first (adb shell am start -a android.intent.action.VIEW -d <url> com.android.chrome)'); process.exit(1); }
const ws = new WebSocket(tab.webSocketDebuggerUrl); let id = 0; const pend = new Map();
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); } };
const send = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ev = async x => (await send('Runtime.evaluate', { expression: x, returnByValue: true })).result?.result?.value;
await new Promise(r => (ws.onopen = r));
for (const j of jobs) {
  await send('Page.navigate', { url: j.url }); await sleep(8000 + Math.random() * 4000);
  await ev("(()=>{const b=[...document.querySelectorAll('button')].find(x=>/Zgadzam si|Akceptuj|Accept/.test(x.textContent));if(b)b.click()})()"); await sleep(1500);
  await ev('window.scrollBy(0,600)'); await sleep(1500);
  const t = await ev("location.href+'\\n'+document.title+'\\n\\n'+document.body.innerText.slice(0,200000)") || '';
  fs.writeFileSync(path.join(outDir, j.id + '.txt'), t);
  console.log((/zablokowany|captcha|robot/i.test(t.slice(0, 3000)) ? 'BLOCKED ' : 'OK ') + j.id, t.length);
}
ws.close();
