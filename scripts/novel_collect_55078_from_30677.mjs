import puppeteer from 'puppeteer-core';
import fs from 'fs';
import path from 'path';

const NOVEL_ID = '55078';
const SERIES_DIR = '/mnt/nas_10tb/hermes/헤르메스 뉴토끼/novel_55078';
const EP_DIR = path.join(SERIES_DIR, '회차');
const EVIDENCE_DIR = path.join('/mnt/nas_10tb/hermes/헤르메스 뉴토끼', '.meta', 'evidence');
const LISTING_HTML = '/tmp/sbxh9_55078.html';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

function parseListing(html) {
  // sbxh9 listing format: li.novel-ep-row > a.novel-ep-link
  const matches = html.match(/<li class="novel-ep-row"[^>]*>[\s\S]*?<a href="\/novel\/55078\/(\d+)"[^>]*>([^<]+)<\/a>[\s\S]*?<\/li>/g);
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

  let listing;
  if (fs.existsSync(LISTING_HTML)) {
    const html = fs.readFileSync(LISTING_HTML, 'utf-8');
    listing = parseListing(html);
  } else {
    // Use browser to load full listing with pagination
    const browser = await puppeteer.launch({
      executablePath: '/usr/bin/chromium-browser',
      headless: true,
      userDataDir: '/tmp/sbxh9-collect-55078',
      args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
      protocolTimeout: 120000,
    });
    const page = await browser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
    await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });
    await page.goto('https://sbxh9.com/novel/55078', { waitUntil: 'domcontentloaded', timeout: 60000 });
    await sleep(2500);

    for (let i = 0; i < 120; i++) {
      const more = await page.evaluate(() => {
        const btns = Array.from(document.querySelectorAll('button'));
        return btns.find(b => /이전\s*회차\s*더\s*보기/.test(b.textContent || '')) || null;
      });
      if (!more) break;
      await more.click();
      await sleep(2500);
    }

    const html = await page.content();
    fs.writeFileSync(LISTING_HTML, html, 'utf-8');
    listing = parseListing(html);
    await browser.close();
  }

  console.log('listing count:', listing.length);
  if (listing.length === 0) {
    console.log('NO_LISTING');
    process.exit(1);
  }

  // Episode number mapping: visible episode number from listing order
  // On 30677 it was 451 - listingOrder; derive 55078 formula from actual data
  const episodeMap = new Map();
  listing.forEach((ep, idx) => {
    episodeMap.set(ep.episodeId, { ...ep, episodeNumber: idx + 1 });
  });

  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/chromium-browser',
    headless: true,
    userDataDir: '/tmp/sbxh9-collect-55078',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage','--disable-site-isolation-trials','--disable-features=IsolateOrigins,site-per-process'],
    protocolTimeout: 120000,
  });

  let success = 0, failed = 0, skipped = 0;
  const failedList = [];

  for (const [episodeId, ep] of episodeMap) {
    const filename = `${String(ep.episodeNumber).padStart(3,'0')}화_${episodeId}_${ep.title.replace(/[<>:"/\\|?*]/g, '_').substring(0, 80)}.txt`;
    const outPath = path.join(EP_DIR, filename);

    if (fs.existsSync(outPath) && fs.statSync(outPath).size > 50) {
      skipped++;
      continue;
    }

    const page = await browser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
    await page.setExtraHTTPHeaders({ 'Accept-Language': 'ko-KR,ko;q=0.9' });

    try {
      await page.goto(`https://sbxh9.com/novel/${NOVEL_ID}/${episodeId}`, {
        waitUntil: 'domcontentloaded',
        timeout: 60000,
      });
      await sleep(3000);

      let text = null;
      for (let i = 0; i < 40; i++) {
        text = await page.evaluate(() => {
          try {
            return typeof window.__novelTTSText !== 'undefined' ? String(window.__novelTTSText) : null;
          } catch (e) {
            return null;
          }
        });
        if (text && text.length > 100) break;
        await sleep(1500);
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
