// Dataset source capture: render the original remote pages without replacing content.
const fs = require('fs');
const path = require('path');
const runtime = process.env.EYES_NODE_MODULES;
if (!runtime) throw new Error('Set EYES_NODE_MODULES to the bundled node_modules directory.');
const { chromium } = require(path.join(runtime, 'playwright'));
const root = path.resolve(__dirname, '..');
const candidates = JSON.parse(fs.readFileSync(path.join(root, 'data/manifests/product_source_candidates.json'), 'utf8'));
(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1200 }, deviceScaleFactor: 1 });
  const out = path.join(root, 'data/raw/official_pages'); fs.mkdirSync(out, { recursive: true });
  const records = [];
  for (const [i, candidate] of candidates.entries()) {
    const id = `S${String(i + 1).padStart(3, '0')}`;
    try {
      await page.goto(candidate.source_url, { waitUntil: 'networkidle', timeout: 45000 });
      await page.evaluate(() => document.fonts.ready);
      const target = page.locator('.brand-detail').first();
      await target.waitFor({ state: 'visible' });
      await target.screenshot({ path: path.join(out, `${id}.png`) });
      const thumb = target.locator('.thumb');
      await thumb.screenshot({ path: path.join(out, `${id}_thumb_browser.png`) });
      const metadata = await target.evaluate(el => ({
        visible_text: el.innerText,
        source_element: '.brand-detail:first-of-type',
        bounds: (() => { const b = el.getBoundingClientRect(); return { x:b.x + scrollX, y:b.y + scrollY, width:b.width, height:b.height }; })(),
        partial_bounds: (() => { const b=el.querySelector('.thumb').getBoundingClientRect();return { x:b.x + scrollX,y:b.y + scrollY,width:b.width,height:b.height }; })(),
        image_sources: Array.from(el.querySelectorAll('img')).map(x=>x.currentSrc)
      }));
      const htmlFile = path.join(out, `${id}.html`);
      fs.writeFileSync(htmlFile, await page.content(), 'utf8');
      records.push({ id, ...candidate, ...metadata, final_url: page.url(), retrieved_at: new Date().toISOString(), image_path: `data/raw/official_pages/${id}.png`, partial_image_path: `data/raw/official_pages/${id}_partial.png`, browser_thumbnail_path: `data/raw/official_pages/${id}_thumb_browser.png`, html_path:`data/raw/official_pages/${id}.html` });
      fs.writeFileSync(path.join(root, 'data/manifests/page_capture_probe.json'), JSON.stringify(records,null,2)+'\n');
      process.stdout.write(`${id}: captured ${candidate.product_family}\n`);
    } catch(e) { process.stderr.write(`${id}: ${String(e)}\n`); throw e; }
  }
  await browser.close();
})();
