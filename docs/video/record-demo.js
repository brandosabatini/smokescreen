// Records the Smokescreen demo against the local server (full dataset), with on-screen captions.
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:8765/';
const OUT = process.argv[3] || '/home/user/scratch/video';

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir: OUT, size: { width: 1920, height: 1080 } } });
  const p = await ctx.newPage();
  const t0 = Date.now();
  const log = [];
  const mark = (name) => { log.push([((Date.now() - t0) / 1000).toFixed(1), name]); console.log(log[log.length - 1].join(' ')); };
  const wait = (ms) => p.waitForTimeout(ms);
  const ready = () => p.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 120000 });

  async function overlay(html, kind = 'card') {
    await p.evaluate(([html, kind]) => {
      let el = document.getElementById('__ov');
      if (!el) { el = document.createElement('div'); el.id = '__ov'; document.body.append(el); }
      el.className = kind; el.innerHTML = html; el.style.opacity = '1'; el.style.pointerEvents = 'auto';
    }, [html, kind]);
  }
  async function hide() { await p.evaluate(() => { const el = document.getElementById('__ov'); if (el) { el.style.opacity = '0'; el.style.pointerEvents = 'none'; } }); }
  async function caption(text) {
    await p.evaluate((text) => {
      let el = document.getElementById('__cap');
      if (!el) { el = document.createElement('div'); el.id = '__cap'; document.body.append(el); }
      el.innerHTML = text; el.style.opacity = text ? '1' : '0';
    }, text);
  }
  async function style() {
    await p.addStyleTag({ content: `
      #__ov { position: fixed; inset: 0; z-index: 99; display: grid; place-items: center; text-align: center; transition: opacity .6s; background: radial-gradient(ellipse at 50% 40%, #13263a 0%, #0b0f14 70%); color: #e6edf3; font-family: system-ui, sans-serif; }
      #__ov h1 { font-size: 92px; margin: 0; letter-spacing: 1px; } #__ov h1 span { color: #27a8ff; }
      #__ov p { font-size: 34px; color: #8b98a5; margin: 18px 0 0; } #__ov .small { font-size: 24px; margin-top: 34px; }
      #__ov b { color: #e6edf3; } #__ov ul { list-style: none; padding: 0; font-size: 34px; line-height: 1.7; margin: 26px 0 0; } #__ov li::before { content: "◐  "; color: #27a8ff; }
      #__cap { position: fixed; left: 50%; bottom: 64px; transform: translateX(-50%); z-index: 98; max-width: 1500px; background: rgba(7,10,14,.9); color: #fff; border: 1px solid #27a8ff; border-radius: 12px; padding: 14px 26px; font: 600 28px/1.35 system-ui, sans-serif; text-align: center; transition: opacity .4s; box-shadow: 0 8px 40px rgba(0,0,0,.6); }
      #__cap small { display: block; font-weight: 400; font-size: 20px; color: #9fb1c1; margin-top: 4px; }
      #__cursor { position: fixed; z-index: 97; width: 26px; height: 26px; border-radius: 50%; border: 3px solid #ffb547; background: rgba(255,181,71,.25); pointer-events: none; transform: translate(-50%,-50%); transition: left .5s ease, top .5s ease; }
    ` });
    await p.evaluate(() => { const c = document.createElement('div'); c.id = '__cursor'; c.style.left = '960px'; c.style.top = '540px'; document.body.append(c); });
  }
  async function click(sel, opts = {}) {
    const el = typeof sel === 'string' ? p.locator(sel).first() : sel;
    const b = await el.boundingBox();
    if (b) { await p.evaluate(([x, y]) => { const c = document.getElementById('__cursor'); c.style.left = x + 'px'; c.style.top = y + 'px'; }, [b.x + b.width / 2, b.y + b.height / 2]); await wait(600); }
    await el.click(opts);
  }
  async function team(name) {
    await click('#team-search');
    await p.fill('#team-search', '');
    await p.type('#team-search', name, { delay: 45 });
    await p.evaluate(() => document.querySelector('#team-search').dispatchEvent(new Event('change')));
    await ready();
  }
  async function map(name) {
    await click('#map');
    const v = await p.evaluate((n) => [...document.querySelectorAll('#map option')].find((o) => o.textContent.toLowerCase().startsWith(n)).value, name);
    await p.selectOption('#map', v); await ready();
  }
  async function tab(name) { await click(`.tab[data-tab="${name}"]`); await ready(); await wait(300); }

  // warm the server cache so the recording does not sit on spinners
  for (const u of ['api/catalogue']) await (await fetch(BASE + u)).json();

  await p.goto(BASE + '#team=Sentinels&map=2&tab=utility');
  await ready(); await style();
  // ---------------------------------------------------------------- 0:00 title
  mark('title');
  await overlay(`<div><h1><span>◐</span> Smokescreen</h1><p>Pro VALORANT scouting for Cloud9 coaches</p>
    <p class="small">Utility · Operator · Site tells · What changed · Dossier<br>every number with its evidence</p></div>`);
  await wait(6500);
  await overlay(`<div><p style="color:#e6edf3;font-size:40px">Before every match a coach needs to know:</p><ul>
    <li>Where will their utility be?</li><li>Where does their Operator play?</li><li>How early can we call their site?</li><li>What have they changed lately?</li></ul>
    <p class="small">Today: hours of VODs per opponent, and no sample sizes.</p></div>`);
  await wait(9000);
  await hide(); await wait(700);

  // ---------------------------------------------------------------- utility
  mark('utility');
  await caption('Utility: Sentinels on Lotus, defense. Every hotspot is counted in rounds, not casts.<small>1.4M pro utility casts · 2,081 maps · GRID data + Cloud9 ability supplement</small>');
  await wait(5500);
  await click('#hotspots li:nth-child(1)'); await wait(900);
  await caption('Zellsis sets Razorvine at C Site in 58 of 157 defense rounds: 37%, with its 95% interval.<small>Placement is estimated from the caster\'s position and aim</small>');
  await wait(6000);
  await click('#category button[data-v="Smoke"]'); await ready(); await wait(700);
  await caption('Smokes: their Viper wall on B Main goes up in the buy phase of almost every round.<small>callouts named automatically from the map geometry</small>');
  await wait(5500);
  await click('#time button[data-v="0,20"]'); await ready(); await wait(600);
  await caption('Filter by round time, player, ability or patch to isolate a habit.');
  await wait(4500);
  await click('#time button[data-v=""]'); await ready();
  await click('#category button[data-v="Placeable"]'); await ready();

  // ---------------------------------------------------------------- operator
  mark('operator');
  await tab('operator');
  await team('MIBR (1)'); await map('icebox'); await wait(500);
  await caption('Operator profiler: MIBR on Icebox. aspas walks out with the Operator in 37 of 84 defense rounds.<small>read from each player\'s inventory when the round goes live</small>');
  await wait(6500);
  await click('#op-layer button[data-v="deaths"]'); await ready(); await wait(600);
  await caption('And where their Operator dies, and to what: the angle to contest.');
  await wait(5500);

  // ---------------------------------------------------------------- tells
  mark('tells');
  await team('Sentinels'); await map('lotus');
  await tab('tells');
  await caption('Site tells: how early does their utility give away the site?<small>trained on other teams + their own habits, scored only on maps the model never saw</small>');
  await wait(7000);
  await caption('Sentinels on Lotus: readable by 30s, 66% vs 48% for always guessing their favourite site.');
  await wait(6000);
  await p.mouse.move(1300, 500);
  await caption('Each tell with its evidence: Prowler from A Root before 9s → A site in 10 of 11 rounds.');
  await wait(6500);
  await p.evaluate(() => document.querySelector('#recent').scrollIntoView({ behavior: 'smooth', block: 'center' }));
  await caption('Replay: what the model said by 15 seconds in their latest attack rounds.');
  await wait(6000);

  // ---------------------------------------------------------------- drift
  mark('drift');
  await tab('drift');
  await caption('What changed: their last 4 maps against everything before, like an alerting rule.<small>alert when usage moves 20+ points and p &lt; 0.10</small>');
  await wait(6500);
  await caption('NEW: the Vyse wall at B Site, 14% of rounds before → 55% recently. A season average would miss it.');
  await wait(6500);

  // ---------------------------------------------------------------- dossier
  mark('dossier');
  await tab('dossier');
  await caption('The dossier: one printable page per opponent and map.');
  await wait(4500);
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.evaluate(() => document.querySelector('#dossier').scrollTo({ top: 900, behavior: 'smooth' }));
  await caption('Every pattern comes with a counter and which Cloud9 player can answer it, with the agent they actually play.');
  await wait(7500);
  await p.evaluate(() => document.querySelector('#dossier').scrollTo({ top: 0, behavior: 'smooth' }));

  // ---------------------------------------------------------------- self-scout
  mark('self');
  await click('#mirror'); await ready();
  await tab('tells');
  await caption('Self-scout: the same analysis on Cloud9. What would an opponent learn about us?');
  await wait(7500);

  // ---------------------------------------------------------------- end
  mark('end');
  await caption('');
  await overlay(`<div><h1><span>◐</span> Smokescreen</h1><p>Code decides. Every number shows its evidence.</p>
    <p class="small"><b>24 tests</b> on synthetic GRID-shaped data · licensed data never committed · MIT licence<br><br>
    github.com/brandosabatini/smokescreen<br>brandosabatini.github.io/smokescreen</p></div>`);
  await wait(7000);
  mark('done');
  await ctx.close(); await browser.close();
  require('fs').writeFileSync(OUT + '/marks.json', JSON.stringify(log));
})();
