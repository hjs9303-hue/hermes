const fs = require('fs');
const p = '/home/fred9303/.hermes/services/runtime/dashboard/news_src/modules/03-channel-digest.js';
const live = '/home/fred9303/.hermes/services/runtime/dashboard/news-feed.js';
const s = fs.readFileSync(p, 'utf8');
const L = fs.readFileSync(live, 'utf8');
const i = s.indexOf("['success'");
let fails = [];
if (i < 0) fails.push('success list not found');
const j = s.indexOf(']', i);
const raw = i >= 0 ? s.slice(i + 1, j) : '';
const vals = raw.split(',').map(x => x.trim().replace(/^['"]|['"]$/g, ''));
const norm = v => String(v == null ? '' : v).trim().toLowerCase();
for (const okv of ['success', 'ok', 'OK', ' ok ', '완료', '성공', 'Completed', 'DONE']) {
  if (!vals.includes(norm(okv))) fails.push('missing ok value ' + okv);
}
for (const badv of ['error', 'fail']) if (vals.includes(norm(badv))) fails.push('bad value accepted ' + badv);
function pass(status) { return vals.includes(norm(status)); }
const cases = [['ok', true], ['완료', true], ['성공', true], ['OK', true], [' success ', true], ['error', false], ['', false], [null, false]];
for (const [v, want] of cases) if (pass(v) !== want) fails.push('case ' + JSON.stringify(v) + ' got ' + pass(v));
if (L.indexOf("'완료'") === -1 || L.indexOf("'ok'") === -1) fails.push('live bundle lacks ok/완료');
if (L.indexOf('success') === -1) fails.push('live bundle lacks success');
console.log('list:', vals.join(','));
console.log('VERDICT', fails.length ? 'FAIL: ' + fails.join('; ') : 'OK');
process.exit(fails.length ? 1 : 0);
