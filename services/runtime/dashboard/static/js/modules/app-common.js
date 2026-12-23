/* ===== app-common.js — 공통 헬퍼(경로/로그 사람말로·마크다운)
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

/* 261213-54: 내부 셸 명령어·경로를 쉬운 한글로. 원문은 '상세' 접기로만. */
function hzShortPath(s) {
  return String(s || "").replace(/\/[\w.\-]+(?:\/[\w.\-]+)*\/([\w.\-]+)/g, "$1");
}

/* 261213-65: 내부 기계 로그·경로·영어 에러명을 숨기고 쉬운 한글로 정리 */
function isInternalNoise(m) {
  if (!m) return true;
  var src = String(m.source || "").toLowerCase();
  var st = String(m.status || "").toLowerCase();
  var body = String(m.summary || m.task || "").trim();
  if (!body) return true;
  if (src === "queue_renotify" && st === "queued") return true;
  if (/^(?:py_compile|node --check|traceback \(most recent)/i.test(body)) return true;
  return false;
}
function plainChatText(s, maxLen) {
  if (s === null || s === undefined) return "";
  var t = String(s);
  /* 긴 파일 경로는 파일명만 남김 */
  t = t.replace(/\/(?:home|mnt|var|etc|usr|tmp)\/[\w가-힣.\-\/]+\/([\w가-힣.\-]+)/g, "$1");
  t = t.replace(/~\/[\w가-힣.\-\/]+\/([\w가-힣.\-]+)/g, "$1");
  /* 영어 에러명·HTTP 상태·기계 용어 쉬운 한글 치환 */
  t = t.replace(/\b(?:TypeError|ReferenceError|SyntaxError|NameError|AttributeError|KeyError|ValueError|FileNotFoundError|RuntimeError)\b[^\n]*/g, "처리 중 일시적인 오류가 났어요");
  t = t.replace(/\b(?:Failed to fetch|NetworkError|ECONNREFUSED|ETIMEDOUT|502 Bad Gateway|504 Gateway Timeout)\b[^\n]*/gi, "서버와 연결이 잠시 원활하지 않아요");
  t = t.replace(/\bHTTP\s*50[0-9]\b/gi, "서버 일시 오류");
  t = t.replace(/\bHTTP\s*404\b/gi, "대상을 찾지 못함");
  t = t.replace(/\b(?:rc|exit_code)\s*[:=]\s*\d+/gi, "");
  t = t.replace(/\s{2,}/g, " ").trim();
  if (maxLen && t.length > maxLen) t = t.slice(0, maxLen - 1) + "…";
  return t;
}

function friendlyErrMsg(err, fallback) {
  var fb = fallback || "잠시 연결이 원활하지 않아요. 잠시 후 다시 시도해 주세요.";
  var raw = (err && err.message) ? String(err.message) : String(err || "");
  if (!raw) return fb;
  if (/Failed to fetch|NetworkError|AbortError|Load failed|ECONNREFUSED|502|503|504/i.test(raw)) {
    return "서버와 연결이 잠시 원활하지 않아요. 잠시 후 다시 시도해 주세요.";
  }
  if (/Unexpected token|JSON|SyntaxError|TypeError|ReferenceError|undefined|null/i.test(raw)) {
    return fb;
  }
  var cleaned = plainChatText(raw, 120);
  if (!cleaned || /^[A-Za-z0-9_.:\s-]+$/.test(cleaned)) return fb;
  return cleaned;
}

function humanizeCmd(cmd) {
  var c = String(cmd || "").trim();
  if (!c) return "";
  var low = c.toLowerCase();
  /* base64 덩어리·아주 긴 한 줄은 스크립트 실행으로 */
  if (/^echo\s+[A-Za-z0-9+\/]{40,}/.test(c) || /base64\s+-d/.test(low)) return "준비된 스크립트 실행";
  var rules = [
    [/queue_board\.py[^\n]*\blist\b/,        "대기열 목록 확인"],
    [/queue_board\.py[^\n]*claim/,           "티켓 선점"],
    [/queue_board\.py[^\n]*\bdone\b/,        "티켓 완료 처리"],
    [/queue_board\.py[^\n]*\bblock\b/,       "티켓 보류 처리"],
    [/queue_board\.py/,                      "대기열 관리"],
    [/n8n\s+execute|docker\s+exec[^\n]*n8n/, "자동화(n8n) 작업 실행"],
    [/\bnode\s+--check\b|\bpy_compile\b|-m\s+py_compile/, "코드 문법 검사"],
    [/\brestart\b/,                          "서비스 재시작"],
    [/\bsystemctl\b/,                        "서비스 상태 확인"],
    [/\bdf\s+-h\b|\bdu\s+-s?h?\b/,           "디스크 용량 점검"],
    [/\bmount\b/,                            "NAS 연결 상태 확인"],
    [/\bcurl\b/,                             "서버 응답 확인"],
    [/\btail\b|\bhead\b/,                    "로그 마지막 부분 보기"],
    [/\bgrep\b/,                             "파일에서 내용 찾기"],
    [/\bsed\s+-n\b/,                         "파일 일부 구간 읽기"],
    [/\bwc\s+-l\b/,                          "줄 수 세기"],
    [/\bcat\b|\bless\b|\bmore\b/,            "파일 내용 확인"],
    [/\bls\b(-\w+)?\s/,                      "폴더 목록 확인"],
    [/\bfind\b/,                             "파일 찾기"],
    [/\bpython3?\b/,                         "파이썬 스크립트 실행"],
    [/\bnode\b/,                             "자바스크립트 실행"],
    [/\bgit\b/,                              "버전 관리 작업"],
    [/\becho\b/,                             "간단한 값 확인"]
  ];
  for (var i = 0; i < rules.length; i++) {
    if (rules[i][0].test(low)) return rules[i][1];
  }
  /* 명령어 첫 낱말만 남겨 사람이 읽을 수 있게 */
  var first = c.split(/[\s;&|]+/).filter(Boolean)[0] || c;
  return "시스템 작업 (" + hzShortPath(first).slice(0, 30) + ")";
}


        function formatMarkdown(text) {
            if (!text) return '';
            let clean = String(text).replace(/^---[\s\S]*?---\s*/m, '');
            clean = clean.replace(/\\n/g, '\n');
            let lines = clean.split('\n');
            let html = [];
            let inHtmlBlock = false;
            let htmlBlock = [];
            let inSpecialBlock = false;

            function renderInlineFormatting(rawStr) {
                let s = escapeHtml(rawStr);
                // Telegram HTML 태그 복원: <b>, </b>, <i>, </i>, <code>, </code>
                s = s.replace(/&lt;b&gt;(.*?)&lt;\/b&gt;/gi, '<strong style="color:#60a5fa;">$1</strong>');
                s = s.replace(/&lt;strong&gt;(.*?)&lt;\/strong&gt;/gi, '<strong style="color:#60a5fa;">$1</strong>');
                s = s.replace(/&lt;i&gt;(.*?)&lt;\/i&gt;/gi, '<em style="color:#cbd5e1;">$1</em>');
                s = s.replace(/&lt;em&gt;(.*?)&lt;\/em&gt;/gi, '<em style="color:#cbd5e1;">$1</em>');
                s = s.replace(/&lt;code&gt;(.*?)&lt;\/code&gt;/gi, '<code style="background:rgba(255,255,255,0.08); padding:2px 5px; border-radius:4px; font-size:0.9em;">$1</code>');
                // Telegram 링크 복원: <a href="...">...</a>
                s = s.replace(/&lt;a\s+href=(&quot;|&#039;)(https?:\/\/[^\s&]+)\1&gt;(.*?)&lt;\/a&gt;/gi, '<a href="$2" target="_blank" rel="noopener noreferrer" style="color:#38bdf8; text-decoration:underline;">$3</a>');
                // Markdown 포맷: **bold**, [text](url)
                s = s.replace(/\*\*(.*?)\*\*/g, '<strong style="color:#60a5fa;">$1</strong>');
                s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s\)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer" style="color:#38bdf8; text-decoration:underline;">$1</a>');
                // 유튜브 타임스탬프 앵커 자동 변환: [01:23] 또는 [01:23-04:56]
                s = s.replace(/\[(\d{1,2}:\d{2})(?:-(\d{1,2}:\d{2}))?\]/g, function(match, start, end) {
                    const parts = start.split(':').map(Number);
                    const totalSec = parts.length === 2 ? (parts[0] * 60 + parts[1]) : 0;
                    return `<button type="button" class="btn-action" style="display:inline-flex; align-items:center; gap:3px; padding:1px 6px; font-size:0.75rem; border-radius:4px; margin:0 3px; background:rgba(239,68,68,0.12); border-color:rgba(239,68,68,0.35); color:#f87171; font-weight:600; cursor:pointer;" onclick="jumpToYoutubeTimestamp(${totalSec})" title="${start} 영상 위치로 이동">▶ ${match}</button>`;
                });
                return s;
            }

            function flushHtmlBlock() {
                if (htmlBlock.length === 0) return;
                let raw = htmlBlock.join('\n');
                let safeVisual = raw.replace(/<img\s+src="(\/home\/fred9303\/[^"]+)"\s+alt="([^"]*)"\s*\/?>/g, function(m, src, alt) {
                    return `<img src="/api/media?path=${encodeURIComponent(src)}" alt="${escapeHtml(alt)}" style="max-width:100%; height:auto; border-radius:8px; margin:10px 0; border:1px solid #334155; display:block;" />`;
                });
                html.push(`<div class="textbook-visual-block" style="margin: 14px 0; background:#161f30; padding:12px; border-radius:10px; border:1px solid #283958;">${safeVisual}</div>`);
                htmlBlock = [];
            }

            for (let line of lines) {
                let trimmed = line.trim();

                if (trimmed.startsWith('<figure')) {
                    inHtmlBlock = true;
                    htmlBlock = [line];
                    if (trimmed.endsWith('</figure>')) {
                        inHtmlBlock = false;
                        flushHtmlBlock();
                    }
                    continue;
                }
                if (inHtmlBlock) {
                    htmlBlock.push(line);
                    if (trimmed.endsWith('</figure>')) {
                        inHtmlBlock = false;
                        flushHtmlBlock();
                    }
                    continue;
                }

                if (!trimmed) {
                    html.push('<div style="height: 14px;"></div>');
                    continue;
                }
                if (trimmed.startsWith('### ')) {
                    const hText = trimmed.slice(4).trim();
                    if (hText.includes('오늘 배운 내용') || hText.includes('실전 행동 체크리스트')) {
                        html.push(`<div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.95), rgba(15, 23, 42, 0.98)); border:1px solid #38bdf8; border-radius: 12px; padding: 14px 18px; margin: 24px 0 14px; box-shadow:0 1px 2px rgba(0,0,0,.06);"><div style="color: #38bdf8; font-weight: 700; font-size: 1rem; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;"><span></span> ${renderInlineFormatting(hText)}</div>`);
                        inSpecialBlock = true;
                    } else {
                        if (inSpecialBlock) { html.push('</div>'); inSpecialBlock = false; }
                        html.push(`<h4 style="color:#93c5fd; margin: 24px 0 10px; font-size: 1.05rem; font-weight: 600; line-height: 1.5; word-break: keep-all;">${renderInlineFormatting(hText)}</h4>`);
                    }
                } else if (trimmed.startsWith('## ')) {
                    if (inSpecialBlock) { html.push('</div>'); inSpecialBlock = false; }
                    html.push(`<h3 style="color:#ffffff; margin: 32px 0 14px; font-size: 1.25rem; font-weight: 700; border-bottom: 1px solid #283958; padding-bottom: 8px; line-height: 1.45; word-break: keep-all;">${renderInlineFormatting(trimmed.slice(3))}</h3>`);
                } else if (trimmed.startsWith('# ')) {
                    if (inSpecialBlock) { html.push('</div>'); inSpecialBlock = false; }
                    html.push(`<h2 style="color:#ffffff; margin: 32px 0 16px; font-size: 1.4rem; font-weight: 700; line-height: 1.4; word-break: keep-all;">${renderInlineFormatting(trimmed.slice(2))}</h2>`);
                } else if (trimmed.startsWith('> ')) {
                    if (inSpecialBlock) { html.push('</div>'); inSpecialBlock = false; }
                    html.push(`<div style="background: #151e32; border-left: 3px solid #3b82f6; padding: 12px 16px; margin: 14px 0; font-size: 0.92rem; line-height: 1.75; color: #94a3b8; border-radius: 4px; word-break: keep-all;">${renderInlineFormatting(trimmed.slice(2))}</div>`);
                } else if (trimmed.startsWith('- ')) {
                    let itemText = renderInlineFormatting(trimmed.slice(2));
                    html.push(`<div style="padding-left: 18px; position: relative; margin-bottom: 8px; line-height: 1.75; word-break: keep-all;"><span style="position: absolute; left: 0; color:#38bdf8;">•</span>${itemText}</div>`);
                } else if (trimmed.startsWith('• ')) {
                    let itemText = renderInlineFormatting(trimmed.slice(2));
                    html.push(`<div style="padding-left: 18px; position: relative; margin-bottom: 8px; line-height: 1.75; word-break: keep-all;"><span style="position: absolute; left: 0; color:#38bdf8;">•</span>${itemText}</div>`);
                } else {
                    let itemText = renderInlineFormatting(line);
                    html.push(`<div style="margin-bottom: 12px; line-height: 1.8; word-break: keep-all;">${itemText}</div>`);
                }
            }
            if (inSpecialBlock) html.push('</div>');
            if (inHtmlBlock) flushHtmlBlock();
            return html.join('');
        }