import puppeteer from 'puppeteer-core';
import fs from 'fs';
import path from 'path';

const NOVEL_ID = '58532';
const SERIES_TITLE = '던전을 그리는 화가';
const SERIES_DIR = '/mnt/nas_10tb/hermes/헤르메스 뉴토끼/' + SERIES_TITLE;
const EP_DIR = path.join(SERIES_DIR, '회차');
const EVIDENCE_DIR = path.join('/mnt/nas_10tb/hermes/헤르메스 뉴토끼', '.meta', 'evidence');
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
  fs.mkdirSync(EP_DIR, { recursive: true });

  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/chromium-browser',
    headless: true,
    userDataDir: '/tmp/sbxh9-collect-58532',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
    protocolTimeout: 120000,
  });
  const page = await browser.newPage();
  await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
  await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });
  await page.goto(`https://newtoki1.org/novel/${NOVEL_ID}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await sleep(3000);

  const listing = await page.evaluate(() => {
    const out = [];
    document.querySelectorAll('li.list-item').forEach(li => {
      const a = li.querySelector('a');
      if (!a) return;
      const href = a.getAttribute('href') || '';
      const m = href.match(/\/novel\/\d+\/(\d+)/);
      const episodeId = m ? m[1] : '';
      const numText = a.textContent.trim();
      const num = numText.replace(/[^0-9]/g, '');
      const title = '';
      if (episodeId && num) out.push({ episodeId, num, title: numText });
    });
    return out;
  });

  console.log('listing count:', listing.length);
  if (listing.length === 0) { console.log('NO_LISTING'); process.exit(1); }

  const episodeMap = new Map();
  listing.forEach(ep => {
    const episodeNumber = parseInt(ep.num, 10);
    episodeMap.set(ep.episodeId, { ...ep, episodeNumber: Number.isFinite(episodeNumber) ? episodeNumber : 0 });
  });
  console.log('maxNum=' + Math.max(...listing.map(x => parseInt(x.num, 10))));

  await browser.close();

  const extractBrowser = await puppeteer.launch({
    executablePath: '/usr/bin/chromium-browser',
    headless: true,
    userDataDir: '/tmp/sbxh9-collect-58532',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
    protocolTimeout: 120000,
  });

  let success = 0, failed = 0, skipped = 0;
  const failedList = [];
  const items = Array.from(episodeMap.entries()).reverse();

  for (const [episodeId, ep] of items) {
    const filename = `${String(ep.episodeNumber).padStart(3,'0')}화_${episodeId}.txt`;
    const outPath = path.join(EP_DIR, filename);

    if (fs.existsSync(outPath) && fs.statSync(outPath).size > 50) { skipped++; continue; }

    const page = await extractBrowser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
    await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });

    try {
      await page.goto(`https://newtoki1.org/novel/${NOVEL_ID}/${episodeId}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await sleep(3000);

      let text = null;
      for (let i = 0; i < 40; i++) {
        text = await page.evaluate(() => {
          try { return typeof window.__novelTTSText !== 'undefined' ? String(window.__novelTTSText) : null; }
          catch (e) { return null; }
        });
        if (text && text.length > 100) break;
        await sleep(1500);
      }

      if (text && text.length > 100) {
        fs.writeFileSync(outPath, text, 'utf-8');
        success++;
      } else {
        fs.writeFileSync(path.join(EVIDENCE_DIR, `COLLECT_${NOVEL_ID}_${episodeId}.json`), JSON.stringify({ novelId: NOVEL_ID, episodeId, episodeNumber: ep.episodeNumber, error: 'no_text', ts: Date.now() }, null, 2));
        failedList.push({ episodeNumber: ep.episodeNumber, episodeId, reason: 'no_text' });
        failed++;
      }
    } catch (e) {
      const reason = String(e.message || e);
      fs.writeFileSync(path.join(EVIDENCE_DIR, `COLLECT_${NOVEL_ID}_${episodeId}.json`), JSON.stringify({ novelId: NOVEL_ID, episodeId, episodeNumber: ep.episodeNumber, error: reason, ts: Date.now() }, null, 2));
      failedList.push({ episodeNumber: ep.episodeNumber, episodeId, reason });
      failed++;
    } finally {
      await page.close().catch(() => {});
    }
  }

  await extractBrowser.close();
  console.log('collected:', success, 'skipped:', skipped, 'failed:', failed);
  if (failedList.length) fs.writeFileSync(path.join(EP_DIR, '..', 'failed_episodes.json'), JSON.stringify(failedList, null, 2), 'utf-8');
  console.log('COLLECT_DONE');
})();
