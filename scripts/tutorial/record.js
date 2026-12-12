// Records the product tutorial against the real backend (http://localhost:8000).
// A wrapper page holds the app in an iframe (a phone for the engineer, the full
// screen for the manager) plus captions and a visible cursor.
const { chromium } = require('playwright');
const W = 1280, H = 800, BASE = 'http://localhost:8000';
const OUT = process.env.OUT || 'video';
const IMG = require('path').join(__dirname, 'unit.jpg');

const WRAP = `<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:"Geist";font-weight:400 600;src:url("/static/geist-latin.woff2") format("woff2")}
*{box-sizing:border-box}html,body{margin:0;height:100%;overflow:hidden;font-family:Geist,system-ui,sans-serif;color:#18181b;-webkit-font-smoothing:antialiased}
body{background:#f4f4f5}
#app{position:absolute;border:0;background:#fff;transition:none}
#side{position:absolute;left:96px;top:0;bottom:0;width:560px;display:flex;flex-direction:column;justify-content:center}
.ch{font-size:15px;font-weight:500;color:#66666e;margin-bottom:14px;display:flex;align-items:center;gap:10px}
.ch i{font-style:normal;font-size:13px;background:#fff;border:1px solid #e4e4e7;border-radius:4px;padding:1px 7px;color:#3f3f46}
.cap{font-size:34px;line-height:1.2;font-weight:600;letter-spacing:-.02em}
.sub{font-size:18px;line-height:1.5;color:#52525b;margin-top:14px;max-width:30em}
#frame{position:absolute;border-radius:40px;background:#18181b;box-shadow:0 24px 60px -20px #0004}
#bar{position:absolute;left:0;right:0;bottom:0;height:88px;background:#fff;border-top:1px solid #e4e4e7;display:flex;align-items:center;gap:24px;padding:0 32px}
#bar .ch{margin:0;min-width:150px}#bar .cap{font-size:21px;letter-spacing:-.01em}#bar .sub{font-size:15px;margin:2px 0 0}
#card{position:absolute;inset:0;background:#fff;display:flex;flex-direction:column;justify-content:center;padding:0 140px}
#card .logo{width:44px;height:44px;border-radius:11px;background:#18181b url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 22 22'%3E%3Cpath d='M5 9.5v3M8.25 7v8M11.5 8.5v5M14.75 6v10M18 9.5v3' fill='none' stroke='%23fb923c' stroke-width='1.8' stroke-linecap='round'/%3E%3C/svg%3E") center/44px no-repeat;margin-bottom:28px}
#card h1{font-size:52px;line-height:1.1;letter-spacing:-.03em;font-weight:600;margin:0}
#card p{font-size:21px;color:#52525b;margin:18px 0 0;max-width:34em;line-height:1.5}
#card ol{margin:30px 0 0;padding:0;list-style:none;display:flex;gap:12px;flex-wrap:wrap}
#card li{font-size:16px;border:1px solid #e4e4e7;border-radius:8px;padding:10px 14px;color:#3f3f46}
#card li b{font-weight:600;color:#18181b;margin-right:6px}
.hide{display:none!important}
#cur{position:absolute;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:#18181b55;border:2px solid #fff;box-shadow:0 1px 4px #0005;z-index:9;pointer-events:none;transition:transform .55s cubic-bezier(.3,.8,.3,1),opacity .2s}
#cur.down{background:#18181b99}
#fade{position:absolute;inset:0;background:#fff;opacity:0;pointer-events:none;transition:opacity .35s;z-index:8}
</style></head><body>
<div id="frame" class="hide"></div><iframe id="app" name="app" src="about:blank"></iframe>
<div id="side" class="hide"><div class="ch"></div><div class="cap"></div><div class="sub"></div></div>
<div id="bar" class="hide"><div class="ch"></div><div><div class="cap"></div><div class="sub"></div></div></div>
<div id="card" class="hide"></div><div id="fade"></div><div id="cur" style="opacity:0"></div>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: W, height: H }, recordVideo: { dir: OUT, size: { width: W, height: H } } });
  const page = await ctx.newPage(); page.setDefaultTimeout(15000);
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.route(BASE + '/__tour', r => r.fulfill({ contentType: 'text/html', body: WRAP }));
  await fetch(BASE + '/api/demo/reset', { method: 'POST' });
  await page.goto(BASE + '/__tour');
  const app = page.frame({ name: 'app' });
  const wait = ms => page.waitForTimeout(ms);
  let CX = W / 2, CY = H / 2;

  // ---- wrapper controls
  const layout = m => page.evaluate(m => {
    const f = document.getElementById('app'), fr = document.getElementById('frame');
    document.getElementById('side').classList.toggle('hide', m !== 'phone');
    document.getElementById('bar').classList.toggle('hide', m !== 'desk');
    fr.classList.toggle('hide', m !== 'phone');
    if (m === 'phone') { Object.assign(f.style, { left: '770px', top: '34px', width: '390px', height: '732px', borderRadius: '30px' }); Object.assign(fr.style, { left: '760px', top: '24px', width: '410px', height: '752px' }); }
    if (m === 'desk') Object.assign(f.style, { left: '0', top: '0', width: '1280px', height: '712px', borderRadius: '0' });
  }, m);
  const say = (ch, cap, sub = '') => (console.log('>', cap), page.evaluate(([ch, cap, sub]) => {
    for (const id of ['side', 'bar']) { const r = document.getElementById(id); r.querySelector('.ch').innerHTML = ch; r.querySelector('.cap').textContent = cap; r.querySelector('.sub').textContent = sub; }
  }, [ch, cap, sub]));
  const card = html => page.evaluate(h => { const c = document.getElementById('card'); c.innerHTML = h || ''; c.classList.toggle('hide', !h); }, html);
  const fade = on => page.evaluate(on => { document.getElementById('fade').style.opacity = on ? 1 : 0; if (on) document.getElementById('cur').style.opacity = 0; }, on);
  const cursor = (x, y, show = true) => page.evaluate(([x, y, s]) => { const c = document.getElementById('cur'); c.style.opacity = s ? 1 : 0; c.style.transform = `translate(${x}px,${y}px)`; }, [x, y, show]);
  async function point(loc) {
    await loc.scrollIntoViewIfNeeded(); const bx = await loc.boundingBox();
    CX = bx.x + bx.width / 2; CY = bx.y + bx.height / 2; await cursor(CX, CY); await wait(650);
  }
  async function tap(loc, after = 700) {
    await point(loc);
    await page.evaluate(() => document.getElementById('cur').classList.add('down')); await wait(120);
    await loc.click(); await page.evaluate(() => document.getElementById('cur').classList.remove('down')); await wait(after);
  }
  const L = s => app.locator(s);

  // ---- 1. title
  await card(`<div class="logo"></div><h1>Work orders</h1><p>Engineers describe the job. The app writes the invoice, asks about anything that usually gets forgotten, and the office approves it in one click.</p>
    <ol><li><b>1</b>Engineer: describe a job</li><li><b>2</b>Answer check questions</li><li><b>3</b>Manager: review and approve</li><li><b>4</b>Sites, billing and results</li></ol>`);
  await wait(6500);

  // ---- 2. engineer
  await fade(true); await wait(400); await card(''); await layout('phone');
  await app.goto(BASE + '/signin'); await app.waitForSelector('.who-b');
  await say('<i>Engineer</i> On the phone', 'Sign in', 'Each engineer picks their name once. The phone remembers them.');
  await fade(false); await wait(2600);
  await tap(L('.who-b >> text=Johan Lindqvist'), 900);
  await app.waitForSelector('#find');
  await say('<i>Engineer</i> Step 1', 'Choose the unit you worked on', 'Recent units are at the top. Search by site, unit or town for anything else.');
  await wait(3200);
  await tap(L('#find'), 300); await L('#find').pressSequentially('Arboga', { delay: 90 }); await wait(900);
  await tap(L('button.pick >> nth=0'), 1000);
  await app.waitForSelector('#text');
  await say('<i>Engineer</i> Step 2', 'Describe the job in your own words', 'Tap the mic and say it, or type it: what you did, what you used, how long it took.');
  await wait(2600);
  await tap(L('#text'), 300);
  await L('#text').pressSequentially('Low pressure on the freezer room, did a leak search. Found a leak on a Schrader valve and fixed it. Went over the fittings with leak spray. Pressure-tested with nitrogen. On site for three and a half hours.', { delay: 22 });
  await wait(700);
  await tap(L('#send'), 0);
  await app.waitForSelector('.b.card');
  await say('<i>Engineer</i> Step 3', 'A draft work order, priced from your price list', 'Labour, call-out and every part mentioned become invoice lines.');
  await point(L('.b.card')); await wait(3800);
  // check questions: yes to the first, no to the rest
  let first = true;
  for (let i = 0; i < 6; i++) {
    const btn = await app.waitForSelector('#quick .chip[data-a="0"], #quick .chip.fill:has-text("all")');
    await wait(300);
    if ((await btn.textContent()).includes('all')) break;
    if (first) {
      await say('<i>Engineer</i> Step 4', 'Answer a few yes-or-no questions', 'The app asks about items that similar jobs at this company usually bill, but this note didn\'t mention.');
      await wait(3600);
      await tap(L('#quick .chip[data-a="1"]'), 1400);
      await say('<i>Engineer</i> Step 4', 'Yes adds the line to the invoice', 'The total at the top updates. Tap Undo if it was a mistake.');
      await wait(3200); first = false;
    } else { await tap(L('#quick .chip[data-a="0"]'), 1100); }
  }
  await say('<i>Engineer</i> Step 5', 'Add anything the questions missed', 'Tap Yes, add more, then say or type it. It is priced and added to the invoice.');
  await wait(2400);
  await tap(L('#more-yes'), 600);
  await L('#text').pressSequentially('Also replaced the filter drier', { delay: 35 }); await wait(500);
  await tap(L('#send'), 300); await app.waitForSelector('.got-l >> text=Filter drier'); await wait(2600);
  await say('<i>Engineer</i> Step 5', 'Send it to the office', 'No, that\'s all sends the work order to your manager.');
  await wait(1800);
  await tap(L('#more-no'), 1400);
  await app.waitForSelector('#snap');
  await say('<i>Engineer</i> Step 6', 'Add a photo of the unit', 'The app reads the nameplate and where the unit is, so the next engineer finds it.');
  await wait(2600);
  await point(L('#snap'));
  const [chooser] = await Promise.all([app.page().waitForEvent('filechooser'), L('#snap').click()]);
  await chooser.setFiles(IMG);
  await app.waitForSelector('.facts'); await wait(1200); await point(L('.facts')); await wait(3200);
  await say('<i>Engineer</i> My jobs', 'Follow every job you\'ve sent', 'See what the office approved or changed.');
  await tap(L('header nav a[data-p=my]'), 900);
  await app.waitForSelector('details.job'); await tap(L('details.job >> nth=0 >> summary'), 600); await wait(3200);

  // ---- 3. manager
  await fade(true); await wait(400); await layout('desk');
  await tap(L('header .me a'), 300); await app.waitForSelector('.who-b');
  await say('<i>Manager</i> In the office', 'Sign in as the service manager', 'Same app, on a laptop.');
  await fade(false); await wait(2200);
  await tap(L('.who-b >> text=Service manager'), 900);
  await app.waitForSelector('#approve');
  await say('<i>Manager</i> Review', 'Every draft waits here for review', 'Orange shows what the check questions added, here the refrigerant the engineer forgot to mention.');
  await point(L('.ln.added')); await wait(4200);
  await say('<i>Manager</i> Review', 'Change any quantity, or add and remove lines', 'The total updates as you type.');
  const qty = L('.ln .qy input >> nth=0');
  await tap(qty, 300); await qty.fill(''); await qty.pressSequentially('4', { delay: 150 }); await wait(1400);
  await say('<i>Manager</i> Review', 'Approve, and it\'s ready to bill', 'The next job opens straight after.');
  await tap(L('#approve'), 1600); await app.waitForSelector('.okd'); await wait(1800);

  await say('<i>Manager</i> Sites', 'Every site and unit in one place', 'Where each unit is, its photos, its service history, and whether engineers may take photos there.');
  await tap(L('header nav a[data-p=sites]'), 900); await app.waitForSelector('#q');
  await tap(L('#q'), 200); await L('#q').pressSequentially('Arboga', { delay: 90 }); await wait(600);
  await tap(L('#sites [data-id] >> nth=0'), 900); await app.waitForSelector('[data-h]');
  await tap(L('[data-h] >> nth=0'), 600); await app.waitForSelector('.hist table'); await wait(3600);

  await say('<i>Manager</i> Billing', 'Export approved invoices to your invoicing system', 'Pick the invoices and download one CSV file, one row per invoice line.');
  await tap(L('header nav a[data-p=billing]'), 900); await app.waitForSelector('table.bill');
  await tap(L('#all'), 700); await tap(L('#exp'), 1200); await app.waitForSelector('.done'); await point(L('.done')); await wait(3000);

  await say('<i>Manager</i> Results', 'See what the check questions are worth', 'Money recovered per engineer each month, measured on test jobs where we know what was left out.');
  await tap(L('header nav a[data-p=catchrate]'), 900); await app.waitForSelector('.kpi'); await cursor(CX, CY, false); await wait(4600);

  // ---- 4. end
  await fade(true); await wait(400);
  await card(`<div class="logo"></div><h1>That's the whole loop</h1><p>The engineer describes the job and answers a few questions. The manager reviews, approves and exports. Nothing billable gets left in the van.</p>
    <ol><li><b>Engineer</b>New job · My jobs</li><li><b>Manager</b>Review · Sites · Billing · Results · Settings</li></ol>`);
  await fade(false); await wait(6000);
  const v = page.video(); await ctx.close(); await b.close();
  console.log('video', await v.path(), errs.length ? errs : 'no page errors');
})().catch(async e => { console.error('FAILED', e.message.split('\n')[0]); process.exit(1); });
