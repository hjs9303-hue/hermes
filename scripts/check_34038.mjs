import puppeteer from 'puppeteer-core';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  const execPath = ['/usr/bin/chromium-browser', '/usr/bin/chromium', '/snap/bin/chromium'].find(p => {
    try { return require('fs').existsSync(p); } catch { return false; }
  }) || '/usr/bin/chromium-browser';
  const browser = await puppeteer.launch({
    executablePath: execPath, headless: true, userDataDir: '/tmp/nt_check_34038',
    args: ['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage']
  });
  const page = await browser.newPage();
  await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36');
  await page.goto('https://newtoki1.org/novel/34038', { waitUntil: 'domcontentloaded', timeout: 45000 });
  await sleep(3000);
  const info = await page.evaluate(() => ({
    title: document.title,
    h1: (document.querySelector('.view-title, h1, .page-title') || {}).innerText || '',
    items: document.querySelectorAll('li.list-item').length,
    bodyHead: (document.body.innerText || '').slice(0, 200)
  }));
  console.log(JSON.stringify(info));
  await browser.close();
})();