import puppeteer from 'puppeteer-core';
import fs from 'fs';
import path from 'path';
import https from 'https';

const NOVEL_ID = '30677';
const SERIES_DIR = '/mnt/nas_10tb/hermes/헤르메스 뉴토끼/히어로가 집착하는 악당이 되었다';
const EP_DIR = path.join(SERIES_DIR, '회차');
const EVIDENCE_DIR = path.join(SERIES_DIR, '.meta', 'evidence');
const RETRY_LIST = path.join(SERIES_DIR, '.meta', 'retry_episodes.json');
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

function fetchHtml(url) {
  return new Promise((resolve, reject) => {
    https.get(url, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ko-KR,ko;q=0.9' }, timeout: 30000 }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
    }).on('error', reject);
  });
}

(async () => {
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
  const listed = JSON.parse(fs.readFileSync(RETRY_LIST, 'utf-8'));
  console.log('retry candidates:', listed.length);

  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/chromium-browser',
    headless: true,
    userDataDir: '/tmp/sbxh9-retry-30677',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
    protocolTimeout: 120000,
  });

  let success = 0, failed = 0;
  const failedList = [];

  for (const ep of listed) {
    const filename = `${String(ep.episodeNumber).padStart(3,'0')}화_${ep.episodeId}_${ep.title}.txt`;
    const outPath = path.join(EP_DIR, filename);
    if (fs.existsSync(outPath) && fs.statSync(outPath).size > 50) { continue; }

    const page = await browser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
    await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });
    console.log(`[${ep.episodeNumber}/${listed.length}] ${filename} ...`);
    try {
      await page.goto(`https://newtoki1.org/novel/${NOVEL_ID}/${ep.episodeId}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await sleep(4000);
      let text = null;
      for (let i = 0; i < 40; i++) {
        text = await page.evaluate(() => { try { return typeof window.__novelTTSText !== 'undefined' ? String(window.__novelTTSText) : null; } catch (e) { return null; } });
        if (text && text.length > 100) break;
        await sleep(1500);
      }
      if (text && text.length > 100) {
        fs.writeFileSync(outPath, text, 'utf-8');
        console.log(` OK (${text.length})`);
        success++;
      } else {
        fs.writeFileSync(path.join(EVIDENCE_DIR, `${NOVEL_ID}_${ep.episodeId}.json`), JSON.stringify({ novelId: NOVEL_ID, episodeId: ep.episodeId, episodeNumber: ep.episodeNumber, title: ep.title, error: 'no_text', ts: Date.now() }, null, 2));
        failedList.push({ episodeNumber: ep.episodeNumber, episodeId: ep.episodeId, title: ep.title, reason: 'no_text' });
        console.log(' FAIL: no_text');
        failed++;
      }
    } catch (e) {
      const reason = String(e.message || e);
      fs.writeFileSync(path.join(EVIDENCE_DIR, `${NOVEL_ID}_${ep.episodeId}.json`), JSON.stringify({ novelId: NOVEL_ID, episodeId: ep.episodeId, episodeNumber: ep.episodeNumber, title: ep.title, error: reason, ts: Date.now() }, null, 2));
      failedList.push({ episodeNumber: ep.episodeNumber, episodeId: ep.episodeId, title: ep.title, reason });
      console.log(` FAIL: ${reason}`);
      failed++;
    } finally {
      await page.close().catch(() => {});
    }
  }

  await browser.close();
  console.log('retry collected:', success, 'retry failed:', failed);
  if (failedList.length) fs.writeFileSync(path.join(EP_DIR, '..', 'failed_episodes.json'), JSON.stringify(failedList, null, 2), 'utf-8');
  console.log('RETRY_DONE');
})();
