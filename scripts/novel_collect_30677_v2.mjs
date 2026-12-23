import puppeteer from 'puppeteer-core';
import fs from 'fs';
import path from 'path';
import https from 'https';

const NOVEL_ID = '30677';
const SERIES_DIR = '/mnt/nas_10tb/hermes/헤르메스 뉴토끼/히어로가 집착하는 악당이 되었다';
const EP_DIR = path.join(SERIES_DIR, '회차');
const EVIDENCE_DIR = path.join(SERIES_DIR, '.meta', 'evidence');
const LISTING_HTML = '/tmp/newtoki1_30677.html';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

function fetchHtml(url) {
  return new Promise((resolve, reject) => {
    https.get(url, {
      headers: { 'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ko-KR,ko;q=0.9' },
      timeout: 30000,
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
    }).on('error', reject);
  });
}

function parseListing(html) {
  const matches = html.match(/<li class="list-item"[^>]*>\s*<a href="\/novel\/30677\/(\d+)"[^>]*>([^<]+)<\/a>/g);
  if (!matches) return [];
  const episodes = [];
  for (const m of matches) {
    const idMatch = m.match(/\/novel\/\d+\/(\d+)/);
    const titleMatch = m.match(/>([^<]+)<\/a>/);
    if (idMatch && titleMatch) {
      episodes.push({ episodeId: idMatch[1], title: titleMatch[1].trim() });
    }
  }
  return episodes;
}

(async () => {
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
  fs.mkdirSync(EP_DIR, { recursive: true });

  // Load listing
  let listing;
  if (fs.existsSync(LISTING_HTML)) {
    const html = fs.readFileSync(LISTING_HTML, 'utf-8');
    listing = parseListing(html);
  } else {
    const html = await fetchHtml(`https://newtoki1.org/novel/${NOVEL_ID}`);
    fs.writeFileSync(LISTING_HTML, html, 'utf-8');
    listing = parseListing(html);
  }
  console.log('listing count:', listing.length);
  if (listing.length === 0) {
    console.log('NO_LISTING');
    process.exit(1);
  }

  // Episode number mapping: actual = 451 - listingOrder
  const episodeMap = new Map();
  listing.forEach((ep, idx) => {
    episodeMap.set(ep.episodeId, { ...ep, episodeNumber: 451 - (idx + 1) });
  });

  // Launch browser once
  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/chromium-browser',
    headless: true,
    userDataDir: '/tmp/sbxh9-collect-30677-v2',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
    protocolTimeout: 120000,
  });

  let success = 0, failed = 0, skipped = 0;
  const failedList = [];

  for (const [episodeId, ep] of episodeMap) {
    const filename = `${String(ep.episodeNumber).padStart(3,'0')}화_${episodeId}_${ep.title}.txt`;
    const outPath = path.join(EP_DIR, filename);

    // Skip if already exists
    if (fs.existsSync(outPath) && fs.statSync(outPath).size > 50) {
      skipped++;
      continue;
    }

    const page = await browser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
    await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });

    try {
      await page.goto(`https://newtoki1.org/novel/${NOVEL_ID}/${episodeId}`, {
        waitUntil: 'domcontentloaded',
        timeout: 60000,
      });
      await sleep(2000);

      let text = null;
      for (let i = 0; i < 20; i++) {
        text = await page.evaluate(() => {
          try {
            return typeof window.__novelTTSText !== 'undefined' ? String(window.__novelTTSText) : null;
          } catch (e) {
            return null;
          }
        });
        if (text && text.length > 100) break;
        await sleep(1000);
      }

      if (text && text.length > 100) {
        fs.writeFileSync(outPath, text, 'utf-8');
        success++;
      } else {
        fs.writeFileSync(path.join(EVIDENCE_DIR, `COLLECT_${NOVEL_ID}_${episodeId}.json`), JSON.stringify({
          novelId: NOVEL_ID, episodeId, episodeNumber: ep.episodeNumber, title: ep.title,
          error: 'no_text', ts: Date.now()
        }, null, 2));
        failedList.push({ episodeNumber: ep.episodeNumber, episodeId, title: ep.title, reason: 'no_text' });
        failed++;
      }
    } catch (e) {
      const reason = String(e.message || e);
      fs.writeFileSync(path.join(EVIDENCE_DIR, `COLLECT_${NOVEL_ID}_${episodeId}.json`), JSON.stringify({
        novelId: NOVEL_ID, episodeId, episodeNumber: ep.episodeNumber, title: ep.title,
        error: reason, ts: Date.now()
      }, null, 2));
      failedList.push({ episodeNumber: ep.episodeNumber, episodeId, title: ep.title, reason });
      failed++;
    } finally {
      await page.close().catch(() => {});
    }
  }

  await browser.close();
  console.log('collected:', success, 'skipped:', skipped, 'failed:', failed);
  if (failedList.length) {
    fs.writeFileSync(path.join(EP_DIR, '..', 'failed_episodes.json'), JSON.stringify(failedList, null, 2), 'utf-8');
  }
  console.log('COLLECT_DONE');
})();
