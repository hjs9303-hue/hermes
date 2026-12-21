#!/usr/bin/env python3
"""전 앱 실사용 검수: 390px 실제 브라우저 로드/렌더/클릭/넘침/토글/자산차단.

검수 패턴 (2026-12-21 후속 C에서 확정, 상세는 ~/.hermes/docs/APP_QA_PATTERN.md)
- 대상 11앱: index,music,invest,shift,study,life,news,deck,aptech,collab,work
- 정상 로드: HTTP 200, 본문 textLen>=50, 가로 넘침<=4px, 버튼 존재,
  거대 토글(h>40 또는 w>90) 없음, 콘솔 오류 없음, 주요 탭/버튼 클릭 실측 >=1건
  (클릭 0건은 '정상'이 아니라 선택자 누락 의심으로 실패 처리한다)
- 첫 방문 온보딩/안내 모달(aria-modal, music 취향·invest 가이드)이 탭을 덮으면
  실제 사용자처럼 '건너뛰기'를 눌러 닫은 뒤 탭을 실측한다. 모달에 가려진
  탭 클릭 타임아웃을 앱 고장으로 오판하지 않는다(2026-12-21 후속 A 실측).
  탭 핸들은 클릭마다 다시 조회한다(재렌더로 분리된 핸들 오판 방지).
- 클릭: 앱별 지정 라벨(APP_CLICKS) 우선, 없으면 탭/내비 선택자, 그래도 0건이면
  화면에 보이는 안전한 버튼으로 폴백. 삭제/초기화/결제/전송/저장/설치/잠금 등
  파괴적·상태변경 버튼은 누르지 않는다. deck 스타일 버튼은 버전 기록이 남을 수
  있어 제외한다.
- 카드 0개라도 '아직 ~없어요/0건' 같은 빈 상태 문구가 있으면 정상(예: life).
- 자산 차단(CSS/JS/폰트 차단, 사파리·LTE 유사): 차단 자체로 생기는
  ERR_FAILED 콘솔 오류와 무스타일 거대 토글은 제외하고, 콘텐츠·버튼·넘침만 본다.
- 자료 신선도(FRESHNESS): 상태 데이터(invest_daily_guide data_as_of, 영업일
  1일 허용 — 금요일 종가는 월요일까지 정상, 화요일에도 그대로면 멈춤)와
  실적 자료(earnings_db source_updated, 3일 허용), 투자 상태/뉴스/시장
  (updated, 주말 간격 3일), 관심종목 시세(generated_at, 1일)의 갱신
  멈춤을 검출한다 (2026-12-21: 실적 자료가 12-12에서 멈춘 것을 눈으로
  발견해 추가, 같은 날 원천 전수 점검으로 확장. 30분 단위 감지·알림은
  collector_freshness_check.py 전용 타이머, 여기는 일일 이중 확인).
- 대시보드(index) 하단 6탭(홈·투자·작업·뉴스·생활·운영) 전부 실측 클릭:
  탭 중심 좌표를 실제로 눌러 활성 탭 전환(작업은 /collab.html 이동)을 확인하고,
  탭별 화면 길이(scrollHeight) 상한 6000px(약 7화면)를 넘으면 실패한다.
  2026-12-21 사용자 지적: 작업 탭이 안 눌리고 투자 탭이 13,262px로 너무 길었다.
  일반 클릭 실측(최대 4건)으로는 하단 탭 일부를 안 눌러 이걸 못 잡았다.
- music 온보딩 '건너뛰기' 버튼 터치 크기 44px 이상 (토글 알약 얇게 규칙의
  예외 대상이 아님). 모달을 닫기 전에 실측해 verdict에서 판정한다.
- 공개 경로(PUBLIC_APPS, pages.dev): 로컬 8082가 멀쩡해도 공개 프록시가
  /static/* 등을 401로 막으면 카카오 인앱에서 깨진다(2026-12-21 공부앱:
  자산 67건 401, 스켈레톤+무스타일 본문 겹침). 390px·카카오 UA로 실제
  공개 주소를 열어 자산 실패(>=400)·스켈레톤 미제거·빈 화면·넘침을 본다.
  invest/news/collab/aptech 공개는 비밀번호 게이트가 정상이라 게이트
  렌더링(textLen>=20·버튼)으로 판정한다. life/deck은 공개 경로 없음.
- 인앱 유사 조건(INAPP_APPS=study/shift/music): 공개 주소 + 카카오톡 인앱
  UA + 서비스워커 차단 + 느린 네트워크(CDP 1.6Mbps/지연 150ms 흉내).
  공개 정상 속도로는 통과해도 인앱·느린망에서 스켈레톤에 멈추는 경우를 잡는다.
- 핵심 CSS/JS 인라인(INLINE_CORE_APPS=shift/study/music/work): 폰트를 뺀 외부
  stylesheet/script 참조가 있으면 실패. 자산이 막히거나 401이면 카드·버튼이
  죽는 구조라는 뜻이라 자산 차단 검사와 함께 본다.
- 노선도 가독성(shift): zero_shift_qa.py의 2호선 항목(역이름 13px 이상,
  역 간격 46 이상, max-width:none, 가로 스크롤, 탭 확대 line2Zoom) 통합.
- 하드코딩 개인값: 라이브 앱 HTML에서 grade:'7급'·baseStep:10·'10호봉' 같은
  고정 개인값이 급/호봉 선택 UI(select/input) 없이 박혀 있으면 실패.
  백업 파일은 보지 않는다(라이브 파일만). 선택 UI가 있으면 기본값으로 정상.
- PWA 설치(check_pwa): manifest 링크→HTTP 실측으로 manifest 존재/파싱,
  name·short_name·start_url(200)·display(standalone 등), 아이콘 192·512·
  maskable 512 선언+실재 PNG 크기 일치, apple-touch-icon(정사각 180 이상),
  theme-color, 서비스워커 등록 코드(직접 register 또는 pwa-install
  data-sw)+SW 파일 200·fetch 핸들러+외부 등록 스크립트 200을 본다.
  공개 주소도 같은 검사를 한다(자산 200). 비밀번호 게이트 앱
  (invest/news/collab/aptech)은 게이트라 자산 401이 정상이라 gated로
  기록만 하고 실패로 세지 않는다. --pwa-only는 브라우저 없이
  로컬+공개 PWA만 실측한다. --static-only에도 로컬 PWA가 포함된다.
- 카드 대비·차트 넘침(2026-12-21 국내 3종 낙폭 카드 재발): .kd-title 글자색과
  .kd-card 배경의 대비비 4.5 이상, .kd-spark svg가 타일/스파크 영역 밖으로
  넘치지 않을 것. 밝은 카드를 어두운 배경으로 강제하면 제목이 사라진다.
- 내용 검사(2026-12-22 사용자 사진 지적): 미완성 표시(undefined/NaN/null),
  내부 표기(uid·파일명) 노출, 배너·팝업 계속 표시, 같은 화면 숫자 갈림,
  정상 표시와 멈춘 숫자 모순, 범례 줄 목록 중간 끼어듦, 칸 아래 빈 공간,
  휴무 날 근무 카드. 첫 화면뿐 아니라 클릭 후 화면과 교번앱 달력 날짜
  상세까지 측정해 판정한다(기존에는 클릭 후 측정값을 버려 상세 NaN을 못 잡음).
- 내용 검사 추가(2026-12-22 제안 5건, 261222-SHIFT-PROP5): 달력 배지 위치
  들쭉날쭉(칸 위에서 배지 중심 오차 4px 초과), 한글 단어 중간 깨짐
  (출근·퇴근 등 단어가 두 줄로 갈라짐), 주간에 박 수면 문구, 맨 위 문구와
  소속 설정 갈림, 통일 안 된 문구(바로 먹어야 가능). 깨진 합성 화면으로
  잡히는지 시험한 뒤 넣는다.
- 새 감지(2026-12-21 연계): 깨진 이미지, 미완성 표시(undefined/NaN/[object
  Object]/{{ }}), 작은 글자(<10px) 5곳 이상, 차트·도형(svg) 부모 넘침,
  중복 id, viewport 메타 없음.
- 자동화: 매일 06:35·21:35 cron(--alert). 새로 생긴 실패는 티켓 자동
  발행(issue_tickets, 같은 실패 반복은 발행 안 함, 회당 최대 3건). 실패 집합이 바뀔 때만 #앱QA wake,
  정상 실패 3앱 이상 또는 로드 실패면 #긴급비상도 wake. 같은 실패 반복은
  로그와 아침 요약(09:30 morning_pipeline)에만 남겨 알림 피로를 막는다.
사용: full_app_qa.py [--alert] [--public-only|--inapp-only|--static-only|--pwa-only] [앱이름 ...]
  (앱 지정 시 부분 결과 파일에 쓰고 알림 없음. --public-only는 공개 경로만,
   --inapp-only는 인앱 유사 조건만, --static-only는 인라인/노선도/하드코딩/PWA,
   --pwa-only는 로컬+공개 PWA 설치만)
"""
import json, os, re, struct, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, timedelta
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8082"
HOME = os.path.expanduser("~")
APPS = [
    ("index", "/"), ("music", "/music.html"), ("invest", "/invest.html"),
    ("shift", "/shift.html"), ("study", "/study.html"), ("life", "/life.html"),
    ("news", "/news.html"), ("deck", "/deck.html"), ("aptech", "/aptech.html"),
    ("collab", "/collab.html"), ("work", "/work-app"),
]
# 2026-12-21 실측으로 확인한 앱별 주요 버튼 (deck/work는 탭 클래스가 없어
# 일반 선택자로는 클릭 0건이었다. life는 5개 탭 전부 확인)
APP_CLICKS = {
    "deck": ["카드 1:1", "슬라이드", "어둡게"],
    "work": ["일차별", "고장 찾기", "용어 사전", "비상 대응", "자료실", "홈"],
    "life": ["가족일정", "집안관리", "돈흐름", "유주기록", "홈"],
}
BAD_CLICK = ["삭제", "초기화", "로그아웃", "탈퇴", "결제", "구매", "전송", "보내기",
             "제출", "저장", "확인", "취소", "닫기", "설치", "잠금", "디자인", "설정"]
TAB_SELECTOR = ("[role=tab], nav button, nav a, button[class*=tab], [class*=tab] button, "
                "[class*=Tab] button, footer button, [class*=bottom] button, "
                "[class*=Bottom] button, [class*=nav] button")
# 대시보드 하단 6탭 전수 클릭 + 탭별 화면 길이 상한 (2026-12-21 사용자 지적)
BOTTOM_HUB_ORDER = ["invest", "news", "growth", "ops", "home", "work"]  # work는 페이지 이동이라 마지막
BOTTOM_HUB_LABELS = {"home": "홈", "invest": "투자", "work": "작업",
                     "news": "뉴스", "growth": "생활", "ops": "운영"}
TAB_SCROLL_MAX = 6000  # 390px 기준 약 7화면. 투자 탭 13,262px 사고 재발 방지
HUB_TAB_MIN_H = 42  # 실측 높이(화면 배율 90% 반영). 수리 전 38px, 수리 후 44px
# 자료 신선도: (앱, 라벨, 자료 URL, 날짜 필드, 허용 나이, 영업일 기준 여부)
# 상태 데이터는 미국장 종가 기준이라 주말을 빼고 센다(금 종가→월 정상).
FRESHNESS = [
    ("invest", "상태 데이터", "/data/invest_daily_guide.json", "data_as_of", 1, True),
    ("index", "실적 자료", "/earnings_db.json", "source_updated", 3, False),
    # 2026-12-21 원천 수집 전수 점검 연계: 투자 상태/뉴스/시장(주말 간격 3일),
    # 관심종목 시세(시간당 수집이라 1일이면 멈춤). 30분 감지는
    # collector_freshness_check.py 전용 타이머가 맡고 여기는 일일 이중 확인.
    ("invest", "투자 상태", "/invest_state.json", "updated", 3, False),
    ("invest", "투자 뉴스", "/invest_news.json", "updated", 3, False),
    ("invest", "투자 시장", "/invest_market.json", "updated", 3, False),
    ("invest", "관심종목 시세", "/data/watchlist_snapshot.json", "generated_at", 1, False),
]
# 공개 경로 (2026-12-21 실측 확정): pages.dev 프록시는 /*-app/* 등 허용
# 구간만 통과시키고 /static/*·/shared_tokens.css·/api/* 는 401로 막는다.
# 그래서 공개 앱 자산·API는 허용 구간(/study-app/ 등) 아래에 있어야 한다.
# life/deck은 공개 경로가 없어 제외. musewave.pages.dev는 일기장이라 제외.
PUBLIC_APPS = [
    ("music", "https://musewave-music.pages.dev/"),
    ("shift", "https://musewave-shift.pages.dev/"),
    ("study", "https://musewave-study.pages.dev/"),
    ("work", "https://musewave-work.pages.dev/"),
    ("invest", "https://musewave-invest.pages.dev/"),   # 비밀번호 게이트 정상
    ("news", "https://musewave-news.pages.dev/"),       # 비밀번호 게이트 정상
    ("collab", "https://musewave-music.pages.dev/collab"),  # 게이트 정상
    ("aptech", "https://musewave-music.pages.dev/aptech"),  # 게이트 정상
]

# 인앱 브라우저 유사 조건 대상 (공개 주소 기준, 느린망 흉내까지)
INAPP_APPS = ["study", "shift", "music"]
# 핵심 CSS/JS 인라인 대상: 외부 참조(폰트 제외)가 있으면 실패
INLINE_CORE_APPS = ["shift", "study", "music", "work"]
FONT_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net/gh/orioncactus")
DASH_DIR = f"{HOME}/.hermes/services/runtime/dashboard"
APP_FILES = {
    "index": "index.html", "music": "music.html", "invest": "invest.html",
    "shift": "shift.html", "study": "study.html", "life": "life.html",
    "news": "news.html", "deck": "deck.html", "aptech": "aptech.html",
    "collab": "collab.html", "work": "work-app/index.html",
}

MEASURE = """() => {
  const de = document.documentElement;
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none'; };
  const cards = [...document.querySelectorAll('[class*=card],[class*=Card],article,section li,.item')].filter(vis).length;
  const btns = [...document.querySelectorAll('button,a,[role=button],[role=tab]')].filter(vis);
  const toggles = [...document.querySelectorAll('[class*=toggle],[class*=switch],input[type=checkbox]')].filter(vis)
    .map(el => { const r = el.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })
    .filter(([w,h]) => h > 40 || w > 90);
  const smallTargets = btns.filter(el => { const r = el.getBoundingClientRect();
    return r.height > 0 && r.height < 24 && (el.innerText||'').trim().length > 0; }).length;
  const text = document.body ? document.body.innerText.trim() : '';
  const activeTabs = [...document.querySelectorAll('button.on,[aria-selected=true]')].filter(vis)
    .map(el => (el.innerText||'').trim().slice(0,20)).filter(Boolean).slice(0,3);
  const rgb = str => { const m = String(str||'').match(/[0-9.]+/g); return m && m.length>=3 ? [+m[0],+m[1],+m[2], m[3]===undefined?1:+m[3]] : null; };
  const lum = c => { const f = v => { v/=255; return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]); };
  let kdContrast = null;
  const kdT = document.querySelector('.kd-title'), kdC = document.querySelector('.kd-card');
  if (kdT && kdC) {
    const fg = rgb(getComputedStyle(kdT).color);
    const cs = getComputedStyle(kdC);
    let bg = rgb(cs.backgroundColor);
    if (!bg || bg[3] === 0) bg = rgb(cs.backgroundImage);
    if (fg && bg) { const l1=lum(fg), l2=lum(bg); kdContrast = Math.round(((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05))*100)/100; }
  }
  let kdSparkOverflow = 0;
  document.querySelectorAll('.kd-spark svg').forEach(svg => {
    const sr = svg.getBoundingClientRect();
    const tile = svg.closest('.kd-tile'), spark = svg.closest('.kd-spark');
    if (sr.height && ((tile && sr.bottom > tile.getBoundingClientRect().bottom + 1) ||
        (spark && sr.bottom > spark.getBoundingClientRect().bottom + 1))) kdSparkOverflow++;
  });
  const brokenImgs = [...document.querySelectorAll('img')].filter(el => vis(el) && el.complete
    && el.naturalWidth === 0 && /^https?:/.test(el.currentSrc || el.src || '')).length;
  const placeholderHits = (text.match(/\\bundefined\\b|\\bNaN\\b|\\bnull\\b|\\[object Object\\]|\\{\\{[^}]{1,40}\\}\\}|Lorem ipsum/g) || []).length;
  const internalHits = (text.match(/\\buid\\b|[\\w-]+\\.(?:py|db)\\b/g) || []).length;
  const bannerHits = [...document.querySelectorAll('body *')]
    .filter(el => vis(el) && el.children.length === 0
      && /새 버전이 준비|현재 자료예요/.test(el.textContent || '')).length;
  const numGroups = {};
  for (const m of text.matchAll(/(?:전체\\s*)?(대기|진행중|진행|완료|마감|보류|멈춘 일)(?:\\s+|[:·]\\s*)([0-9][0-9,]*)/g)) {
    const k = m[1] === '진행중' ? '진행' : (m[1] === '마감' ? '완료' : m[1]);
    (numGroups[k] = numGroups[k] || new Set()).add(m[2].replace(/,/g, ''));
  }
  const numberMismatch = Object.values(numGroups).filter(v => v.size > 1).length;
  const statusContradiction = (/정상/.test(text) && /멈춘\\s*일?\\s*[1-9]/.test(text)) ? 1 : 0;
  let legendMid = 0;
  document.querySelectorAll('[class*=legend],[class*=Legend],[data-legend]').forEach(el => {
    if (!vis(el) || !el.parentElement) return;
    const sib = [...el.parentElement.children].filter(vis);
    const i = sib.indexOf(el);
    const tall = x => x.getBoundingClientRect().height > 100;
    if (i > 0 && i < sib.length - 1 && sib.slice(0, i).some(tall)
        && sib.slice(i + 1).some(tall)) legendMid++;
  });
  let emptyCells = 0;
  document.querySelectorAll('[class*=cal-cell],[class*=calendar-cell],[class*=day-cell],.sb.day,.day.hasb,td').forEach(el => {
    if (!vis(el)) return;
    const r = el.getBoundingClientRect();
    if (r.height < 120 || r.width > 200) return;
    const kids = [...el.querySelectorAll('*')].filter(vis);
    if (!kids.length) return;
    const contentBottom = Math.max(...kids.map(k => k.getBoundingClientRect().bottom));
    if (r.bottom - contentBottom > 60) emptyCells++;
  });
  const holidayCards = (/휴무/.test(text)
    && /(근무 바꾸기|비는 시간 식사)/.test(text)) ? 1 : 0;
  let badgeMisalign = 0;
  { const offs = [...document.querySelectorAll('.day.hasb')].filter(vis)
      .map(c => { const b = c.querySelector('.bdg');
        if (!b || !vis(b)) return null;
        const cr = c.getBoundingClientRect(), br = b.getBoundingClientRect();
        return Math.round((br.top + br.height / 2) - cr.top); })
      .filter(v => v !== null);
    if (offs.length >= 7) {
      const med = [...offs].sort((a, b) => a - b)[Math.floor(offs.length / 2)];
      badgeMisalign = offs.filter(v => Math.abs(v - med) > 4).length;
    } }
  let wordBreak = 0;
  { const words = ['출근', '퇴근', '광안', '호포', '장산', '양산중앙역', '식사', '휴식', '취침', '기상'];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node, scanned = 0;
    while ((node = walker.nextNode()) && scanned < 400) {
      const t = node.textContent || '';
      if (!/[가-힣]/.test(t)) continue;
      const par = node.parentElement;
      if (!par || !vis(par)) continue;
      scanned++;
      for (const w of words) {
        let i = t.indexOf(w);
        while (i >= 0) {
          const range = document.createRange();
          range.setStart(node, i); range.setEnd(node, i + w.length);
          if (range.getClientRects().length > 1) wordBreak++;
          i = t.indexOf(w, i + w.length);
        }
      }
    } }
  const daySleep = (() => {
    const t = text.replace(/주간조|야간조/g, '');
    return (/주간/.test(t) && /(박에서 잘|박 수면|박 취침|취침 · 기상)/.test(t)) ? 1 : 0;
  })();
  let headerMismatch = 0;
  { const hSub = document.getElementById('hSub');
    const m = hSub && (hSub.textContent || '').match(/(광안|호포) · 4교대/);
    if (m) {
      let office = null;
      try { office = (JSON.parse(localStorage.getItem('shiftApp.v2') || '{}') || {}).office; } catch (e) {}
      if (office !== 'gwangan' && office !== 'hopo') {
        const on = document.querySelector('#pane-set [data-off].on');
        if (on) office = on.dataset.off;
      }
      if (office === 'gwangan' || office === 'hopo') {
        const want = office === 'hopo' ? '호포' : '광안';
        if (m[1] !== want) headerMismatch = 1;
      }
    } }
  const phraseHits = (text.match(/바로\\s*먹어야\\s*가능/g) || []).length;
  let tinyText = 0;
  for (const el of [...document.querySelectorAll('body *')].slice(0, 600)) {
    if (!vis(el)) continue;
    const t = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length >= 2);
    if (t && parseFloat(getComputedStyle(el).fontSize) < 10) tinyText++;
  }
  let svgOverflow = 0;
  document.querySelectorAll('svg').forEach(svg => {
    const sr = svg.getBoundingClientRect(), par = svg.parentElement;
    if (!sr.height || !par) return;
    const pr = par.getBoundingClientRect();
    if (sr.bottom > pr.bottom + 2 || sr.right > pr.right + 2) svgOverflow++;
  });
  const ids = [...document.querySelectorAll('[id]')].map(el => el.id).filter(Boolean);
  const dupIds = ids.length - new Set(ids).size;
  const viewportMeta = !!document.querySelector('meta[name=viewport]');
  const sk = document.querySelector('#studySkeleton');
  return {
    title: document.title,
    skeletonVisible: !!(sk && vis(sk)),
    loadingText: text.includes('불러오는 중'),
    gate: document.title.includes('비밀번호') || (text.includes('비밀번호') && text.includes('열기')),
    textLen: text.length,
    overflowX: de.scrollWidth - de.clientWidth,
    cards, buttons: btns.length, bigToggles: toggles.slice(0,5), smallTargets,
    emptyState: /아직[^\\n]{0,20}없|0건|기록 없음/.test(text),
    activeTabs, kdContrast, kdSparkOverflow,
    brokenImgs, placeholderHits, tinyText, svgOverflow, dupIds, viewportMeta,
    internalHits, bannerHits, numberMismatch, statusContradiction,
    legendMid, emptyCells, holidayCards,
    badgeMisalign, wordBreak, daySleep, headerMismatch, phraseHits,
    bg: getComputedStyle(document.body).backgroundColor,
  };
}"""

def find_by_label(page, label):
    cands = []
    for h in page.query_selector_all("button,a,[role=tab],[role=button]"):
        try:
            if not h.is_visible():
                continue
            txt = (h.inner_text() or "").strip()
        except Exception:
            continue
        if txt == label:
            return h
        if txt.startswith(label):
            cands.append(h)
    return cands[0] if cands else None

def dismiss_onboarding(page, result=None):
    """첫 방문 모달이 화면을 덮으면 실제 사용자 흐름대로 건너뛰기/닫기를 누른다.

    반환: 닫은 버튼 라벨, 모달 없으면 None, 닫기 실패면 'FAIL:...'.
    """
    try:
        modals = page.query_selector_all('[role=dialog][aria-modal="true"]')
    except Exception:
        return None
    for m in modals:
        try:
            if not m.is_visible():
                continue
            bb = m.bounding_box()
            if not bb or bb["width"] < 200 or bb["height"] < 200:
                continue  # 화면을 덮는 모달만 대상
            cands = []
            for b in m.query_selector_all("button,a,[role=button]"):
                try:
                    if not b.is_visible():
                        continue
                    txt = (b.inner_text() or "").strip()
                    aria = b.get_attribute("aria-label") or ""
                except Exception:
                    continue
                if txt == "건너뛰기":
                    if result is not None:  # 닫기 전 터치 크기 실측 (44px 판정은 verdict)
                        bb = b.bounding_box()
                        if bb:
                            result["onboarding_skip_size"] = [round(bb["width"]), round(bb["height"])]
                    cands.insert(0, (b, txt))
                elif txt in ("✕", "×") or "닫기" in aria:
                    cands.append((b, txt or aria))
            if not cands:
                return "FAIL:닫기버튼없음"
            btn, label = cands[0]
            btn.click(timeout=3000)
            page.wait_for_timeout(800)
            try:
                gone = (not m.is_visible())
            except Exception:
                gone = True  # DOM에서 제거됨
            return label if gone else "FAIL:닫은후에도표시"
        except Exception as e:
            return "FAIL:" + str(e)[:80]
    return None

def click_error(e):
    """타임아웃 원인이 오버레이 가로채기면 그 요소를 오류에 남긴다."""
    s = str(e)
    if "intercepts pointer events" in s:
        seg = s.split("intercepts pointer events")[0]
        seg = seg[seg.rfind("- <"):] if "- <" in seg else seg[-160:]
        return ("가로채기 " + seg.replace("\n", " ")[:180])
    return s[:160].replace("\n", " ")

def do_click(page, handle, label, home_url):
    handle.scroll_into_view_if_needed(timeout=3000)
    handle.click(timeout=4000)
    page.wait_for_timeout(800)
    try:
        m = page.evaluate(MEASURE)
    except Exception:  # 내비게이션으로 컨텍스트가 바뀐 경우
        page.wait_for_timeout(1200)
        m = page.evaluate(MEASURE)
    rec = {"label": label, "textLen": m["textLen"], "overflowX": m["overflowX"],
           "activeTabs": m["activeTabs"]}
    for k in ("placeholderHits", "internalHits", "bannerHits", "numberMismatch",
              "statusContradiction", "legendMid", "emptyCells", "holidayCards",
              "brokenImgs"):
        rec[k] = m.get(k, 0)
    if page.url.split("#")[0] != home_url.split("#")[0]:
        rec["nav"] = page.url
        page.goto(home_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
    return rec

def click_plan(page, name, home_url):
    clicks, seen = [], set()
    labels = APP_CLICKS.get(name)
    if labels:
        for label in labels:
            try:
                h = find_by_label(page, label)
                if h is None:
                    clicks.append({"label": label, "error": "버튼 없음"})
                    continue
                clicks.append(do_click(page, h, label, home_url))
            except Exception as e:
                clicks.append({"label": label, "error": click_error(e)})
        return clicks
    while len(clicks) < 4:  # 클릭마다 재조회: 재렌더로 분리된 핸들 방지
        picked = None
        for h in page.query_selector_all(TAB_SELECTOR)[:60]:
            try:
                label = (h.inner_text() or "").strip()[:20]
                if not label or label in seen or any(b in label for b in BAD_CLICK):
                    continue
                if not h.is_visible():
                    continue
                picked = (h, label)
                break
            except Exception:
                continue
        if picked is None:
            break
        h, label = picked
        seen.add(label)
        try:
            clicks.append(do_click(page, h, label, home_url))
        except Exception as e:
            clicks.append({"label": label, "error": click_error(e)})
    if not clicks:  # 폴백: 보이는 안전한 짧은 버튼
        for h in page.query_selector_all("button"):
            if len(clicks) >= 4:
                break
            label = "?"
            try:
                label = (h.inner_text() or "").strip()
                if not (1 <= len(label) <= 12) or label in seen:
                    continue
                if any(b in label for b in BAD_CLICK) or not h.is_visible():
                    continue
                seen.add(label)
                clicks.append(do_click(page, h, label, home_url))
            except Exception as e:
                clicks.append({"label": label[:20], "error": click_error(e)})
    return clicks


def measure_all(page):
    """메인 프레임 + iframe 콘텐츠 합산 (news.html iframe 껍데기 오판 방지)."""
    m = page.evaluate(MEASURE)
    for fr in page.frames[1:]:
        if not fr.url.startswith(BASE):
            continue
        try:
            fm = fr.evaluate(MEASURE)
            m["textLen"] += fm.get("textLen", 0)
            m["cards"] += fm.get("cards", 0)
            m["buttons"] += fm.get("buttons", 0)
            m["overflowX"] = max(m.get("overflowX", 0), fm.get("overflowX", 0))
            for k in ("placeholderHits", "internalHits", "bannerHits",
                      "numberMismatch", "statusContradiction", "legendMid",
                      "emptyCells", "holidayCards", "brokenImgs",
                      "badgeMisalign", "wordBreak", "daySleep",
                      "headerMismatch", "phraseHits"):
                m[k] = m.get(k, 0) + fm.get(k, 0)
        except Exception:
            pass
    return m

def check_bottom_hub(page, home_url):
    """대시보드 하단 6탭을 중심 좌표로 실제로 눌러 전환/이동과 화면 길이를 실측한다.

    핸들 click()이 아니라 좌표 클릭이라 오버레이가 덮으면 그대로 드러난다.
    작업 탭은 /collab.html로 이동하므로 마지막에 누른다.
    """
    out = []
    if page.url.split("#")[0] != home_url.split("#")[0]:
        page.goto(home_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2500)
    for hub in BOTTOM_HUB_ORDER:
        rec = {"hub": hub, "label": BOTTOM_HUB_LABELS[hub]}
        try:
            loc = page.locator(f"#bottom-hub .hub-tab[data-hub='{hub}']")
            box = loc.bounding_box(timeout=4000)
            if not box:
                rec["error"] = "탭 없음/숨김"
                out.append(rec)
                continue
            rec["h"] = round(box["height"])
            rec["hit_ok"] = page.evaluate(
                """(hub) => { const t = document.querySelector(
                     "#bottom-hub .hub-tab[data-hub='" + hub + "']");
                   if (!t) return false;
                   const r = t.getBoundingClientRect();
                   const hit = document.elementFromPoint(
                     r.left + r.width / 2, r.top + r.height / 2);
                   return !!(hit && (hit === t || t.contains(hit))); }""", hub)
            page.mouse.click(box["x"] + box["width"] / 2,
                             box["y"] + box["height"] / 2)
            page.wait_for_timeout(1600)
            rec["url"] = page.url
            if hub == "work":
                rec["ok"] = "/collab.html" in page.url
                rec["scrollH"] = page.evaluate(
                    "document.documentElement.scrollHeight")
            else:
                state = page.evaluate(
                    """() => { const a = document.querySelector(
                         '#bottom-hub .hub-tab.active');
                       return {active: a ? a.dataset.hub : null,
                               scrollH: document.documentElement.scrollHeight}; }""")
                rec.update(state)
                rec["ok"] = state.get("active") == hub
        except Exception as e:
            rec["error"] = click_error(e)
            rec["ok"] = False
        out.append(rec)
    return out


def deep_click_shift(page, home_url):
    """달력 탭 -> 날짜 칸을 눌러 상세(다이아 그림·휴무 카드)까지 측정한다."""
    try:
        page.goto(home_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
        dismiss_onboarding(page)
        # 등록 오버레이는 첫 화면 측정에서 이미 봤다. 상세 측정을 막지 않게만 걷는다.
        page.evaluate("document.querySelectorAll('#onboardOv,#diaGuideOv')"
                      ".forEach(e => e.remove())")
        for label in ("건너뛰기", "닫기", "시작하기", "확인"):
            b = find_by_label(page, label)
            if b is not None:
                try:
                    b.click(timeout=2000)
                    page.wait_for_timeout(600)
                except Exception:
                    pass
                break
        h = find_by_label(page, "달력")
        if h is None:
            return {"label": "달력 날짜 상세", "error": "달력 탭 없음"}
        h.click(timeout=4000)
        page.wait_for_timeout(1200)
        page.evaluate("document.querySelectorAll('#onboardOv,#diaGuideOv')"
                      ".forEach(e => e.remove())")
        cell = None
        for el in page.query_selector_all(".day.hasb,.sb.day,[class*=day-cell],[class*=cal-cell],td,[data-date]"):
            try:
                if not el.is_visible():
                    continue
                txt = (el.inner_text() or "").strip()
            except Exception:
                continue
            if "DIA" in txt or "휴" in txt:
                cell = el
                break
        if cell is None:
            return {"label": "달력 날짜 상세", "error": "날짜 칸 없음"}
        return do_click(page, cell, "달력 날짜 상세", home_url)
    except Exception as e:
        return {"label": "달력 날짜 상세", "error": click_error(e)}

def check_app(browser, name, path, block_assets=False):
    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              service_workers="block",
                              user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
    page = ctx.new_page()
    errors, failed = [], []
    page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    page.on("requestfailed", lambda r: failed.append(r.url[:120]))
    if block_assets:
        page.route("**/*", lambda route: route.abort()
                   if route.request.resource_type in ("stylesheet", "script", "font")
                   and not route.request.url.startswith("data:")
                   else route.continue_())
    result = {"app": name, "path": path, "blocked_assets": block_assets}
    try:
        print(f'  ..{name} goto', flush=True)
        resp = page.goto(BASE + path, wait_until="domcontentloaded", timeout=30000)
        result["status"] = resp.status if resp else None
        page.wait_for_timeout(3500)
        print(f'  ..{name} measure', flush=True)
        result.update(measure_all(page))
        print(f'  ..{name} clicks', flush=True)
        if block_assets:
            result["clicks"] = []
        else:
            dismissed = dismiss_onboarding(page, result)
            if dismissed:
                result["onboarding_dismissed"] = dismissed
                if not dismissed.startswith("FAIL"):
                    result.update(measure_all(page))
            result["clicks"] = click_plan(page, name, BASE + path)
            if name == "shift":
                result["clicks"].append(deep_click_shift(page, BASE + path))
            if name == "index":
                result["bottom_hub"] = check_bottom_hub(page, BASE + path)
        result["console_errors"] = errors[:6]
        result["failed_requests"] = failed[:6]
    except Exception as e:
        result["fatal"] = str(e)[:300]
        result["console_errors"] = errors[:6]
    ctx.close()
    return result

def check_freshness(name):
    """자료 날짜 필드가 허용 나이를 넘으면 갱신 멈춤으로 기록한다."""
    out = []
    for app, label, url, field, max_age, business in FRESHNESS:
        if app != name:
            continue
        rec = {"label": label, "url": url, "field": field, "max_age": max_age,
               "business_days": business}
        try:
            with urllib.request.urlopen(BASE + url, timeout=10) as resp:
                raw = str(json.load(resp).get(field) or "")[:10]
            as_of = date.fromisoformat(raw)
            today = date.today()
            if business:  # as_of 다음날부터 오늘까지 평일 수
                age, d = 0, as_of
                while d < today:
                    d += timedelta(days=1)
                    age += d.weekday() < 5
            else:
                age = (today - as_of).days
            rec.update(as_of=raw, age=age, stale=age > max_age)
        except Exception as e:
            rec.update(as_of=None, age=None, stale=True, error=str(e)[:80])
        out.append(rec)
    return out


def _read_app_file(name):
    try:
        with open(f"{DASH_DIR}/{APP_FILES[name]}", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return ""

def check_inline_core(name):
    """핵심 앱 HTML의 외부 핵심 CSS/JS 참조 검사 (폰트만 예외)."""
    if name not in INLINE_CORE_APPS:
        return None
    html = _read_app_file(name)
    refs = []
    for m in re.finditer(r'<link[^>]+rel=["\']stylesheet["\'][^>]*>|<link[^>]+href=["\'][^"\']+\.css[^"\']*["\'][^>]*rel=["\']stylesheet["\'][^>]*>|<script[^>]+src=["\']([^"\']+)["\']', html):
        tag = m.group(0)
        hm = re.search(r'(?:href|src)=["\']([^"\']+)["\']', tag)
        if not hm:
            continue
        url = hm.group(1)
        if url.startswith("data:") or any(h in url for h in FONT_HOSTS):
            continue
        refs.append(url.split("?")[0])
    style_chars = sum(len(x) for x in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
    script_chars = sum(len(x) for x in re.findall(r"<script(?![^>]+src=)[^>]*>(.*?)</script>", html, re.S))
    return {"external_refs": refs[:12], "external_count": len(refs),
            "style_chars": style_chars, "script_chars": script_chars,
            "file": APP_FILES[name]}

def check_line2():
    """shift 2호선 노선도 가독성 (zero_shift_qa.py 항목 통합)."""
    try:
        with open(f"{DASH_DIR}/shift_src/modules/86-line2.js", encoding="utf-8", errors="ignore") as f:
            line2 = f.read()
    except Exception as e:
        return {"checks": {"노선도 소스 읽기": False}, "error": str(e)[:80]}
    fonts = [int(x) for x in re.findall(r'font-size=["\'](\d+)["\']', line2)]
    return {"checks": {
        "역이름 13px 이상": bool(fonts) and max(fonts) >= 13 and 'font-size="13"' in line2 or (bool(fonts) and min(fonts) >= 13),
        "역 간격 46 이상": bool(re.search(r"LINE2_STN\.length\*4[6-9]", line2)),
        "max-width:none(눌림 차단)": "max-width:none" in line2,
        "가로 스크롤": "overflow-x:auto" in line2,
        "탭 확대 line2Zoom": "function line2Zoom" in line2,
    }, "font_sizes": sorted(set(fonts))}

def check_hardcoded(name):
    """고정 개인값(급/호봉)이 선택 UI 없이 박혔는지 검사. 백업 파일 제외."""
    html = _read_app_file(name)
    found = []
    for pat, label in [(r"grade\s*:\s*['\"](\d+급)['\"]", "grade 기본값"),
                       (r"baseStep\s*:\s*(\d+)", "baseStep 기본값"),
                       (r"['\"](\d+급\s*\d+호봉)['\"]", "급/호봉 고정 표시"),
                       (r"['\"](\d+호봉)['\"]\s*[,;)]", "호봉 고정값")]:
        for m in re.finditer(pat, html):
            found.append(f"{label}={m.group(1)}")
    # 급여표(PAY_GRADE/PAY_TABLE) 자체는 자료라 제외 — 위 패턴은 기본값만 잡는다
    has_select = bool(re.search(
        r'<select[^>]+id=["\'][^"\']*(payGrade|payStep|grade|step)[^"\']*["\']', html, re.I)
        or re.search(r'<(select|input)[^>]*>[^<]{0,80}(급|호봉)', html)
        or ("payGrade" in html and "payStep" in html))
    return {"found": sorted(set(found)), "has_select_ui": has_select,
            "file": APP_FILES.get(name)}


# --- PWA 설치 검사 (2026-12-21 추가) -------------------------------------
# manifest 링크→실제 HTTP로 manifest/아이콘/apple-touch/SW를 받아 본다.
# 파일 존재만으로는 공개 프록시 401(예: /music-maskable-512.png,
# /static/shared/pwa-install.js)을 못 잡으므로 로컬·공개 모두 HTTP 실측.
APP_PATHS = dict(APPS)

def _pwa_fetch(url, limit=262144):
    """(status, body_bytes). HTTP 오류도 status로 돌려주고, 네트워크
    오류만 1회 재시도한다(일시 장애를 설치 실패로 오판 방지)."""
    last = None
    for _ in range(2):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) "
                              "AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"})
            with urllib.request.urlopen(req, timeout=12) as r:
                return r.status, r.read(limit)
        except urllib.error.HTTPError as e:
            try:
                return e.code, e.read(limit)
            except Exception:
                return e.code, b""
        except Exception as e:  # 네트워크 오류만 재시도
            last = e
    return None, str(last)[:100].encode()

def _png_size(body):
    if body[:8] == b"\x89PNG\r\n\x1a\n" and len(body) >= 24:
        return list(struct.unpack(">II", body[16:24]))
    return None

def _tag_attr(tag, name):
    m = re.search(name + r"\s*=\s*[\"']([^\"']*)[\"']", tag, re.I)
    return m.group(1) if m else None

def _link_href(html, rel):
    for tag in re.findall(r"<link\b[^>]*>", html, re.I):
        if (_tag_attr(tag, "rel") or "").lower() == rel:
            return _tag_attr(tag, "href")
    return None

def _check_pwa_icon(cands, want, label, base_url, issues):
    """선언 크기 want(예: 192) 후보 중 하나라도 실재 PNG·크기 일치면 통과."""
    detail = {"want": want, "candidates": []}
    if not cands:
        issues.append(f"PWA 아이콘 {label} 선언 없음")
        return detail
    for icon in cands:
        src = icon.get("src") or ""
        rec = {"src": src[:90]}
        detail["candidates"].append(rec)
        if src.startswith("data:"):
            rec["error"] = "data URI (실재 파일 아님)"
            continue
        url = urllib.parse.urljoin(base_url, src)
        status, body = _pwa_fetch(url, 65536)
        size = _png_size(body)
        rec.update(status=status, size=size)
        if status == 200 and size == [want, want]:
            detail["ok"] = rec
            return detail
    bad = detail["candidates"][0]
    issues.append(f"PWA 아이콘 {label} 실재/크기 실패: {bad.get('src')} "
                  f"HTTP {bad.get('status')} 크기 {bad.get('size')}"
                  + (f" {bad['error']}" if bad.get("error") else ""))
    return detail

def check_pwa(name, page_url, html=None):
    """한 앱 페이지의 PWA 설치 요건 실측. 반환 dict에 issues 포함."""
    issues = []
    out = {"page_url": page_url, "issues": issues}
    if html is None:
        status, body = _pwa_fetch(page_url, 3145728)
        out["page_status"] = status
        if status != 200:
            issues.append(f"PWA 페이지 HTTP {status}")
            return out
        html = body.decode("utf-8", "ignore")
    # theme-color / apple-touch-icon (iOS 홈 화면 추가)
    theme = None
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        if (_tag_attr(tag, "name") or "").lower() == "theme-color":
            theme = _tag_attr(tag, "content")
            if theme:
                break
    out["theme_color"] = theme
    if not theme:
        issues.append("PWA theme-color 없음")
    apple_href = _link_href(html, "apple-touch-icon")
    apple = {"href": (apple_href or "")[:90]}
    out["apple_touch_icon"] = apple
    if not apple_href:
        issues.append("PWA apple-touch-icon 링크 없음")
    elif apple_href.startswith("data:"):
        issues.append("PWA apple-touch-icon data URI (실재 파일 아님)")
    else:
        status, body = _pwa_fetch(urllib.parse.urljoin(page_url, apple_href), 65536)
        size = _png_size(body)
        apple.update(status=status, size=size)
        if status != 200 or not size or size[0] != size[1] or size[0] < 180:
            issues.append(f"PWA apple-touch-icon 실패: {apple_href} "
                          f"HTTP {status} 크기 {size} (정사각 180 이상 필요)")
    # 서비스워커 등록 코드: 직접 register('...') 또는 공용 pwa-install
    # (data-sw 속성 + 스크립트). 외부 등록 스크립트는 그 파일 자체도
    # 200이어야 한다 — 공개에서 /static/* 401이면 등록이 아예 안 된다.
    sw_paths = re.findall(r"serviceWorker\.register\(\s*[\"']([^\"']+)[\"']", html)
    reg_scripts = []
    for tag in re.findall(r"<script\b[^>]*>", html, re.I):
        data_sw = _tag_attr(tag, "data-sw")
        if data_sw:
            sw_paths.append(data_sw)
            src = _tag_attr(tag, "src")
            if src:
                reg_scripts.append(src)
    sw_paths = sorted(set(sw_paths))
    sw = {"paths": sw_paths, "register_scripts": []}
    out["service_worker"] = sw
    if not sw_paths:
        issues.append("PWA 서비스워커 등록 코드 없음")
    for src in sorted(set(reg_scripts)):
        status, _ = _pwa_fetch(urllib.parse.urljoin(page_url, src), 65536)
        sw["register_scripts"].append({"src": src, "status": status})
        if status != 200:
            issues.append(f"PWA SW 등록 스크립트 HTTP {status}: {src}")
    for path in sw_paths:
        status, body = _pwa_fetch(urllib.parse.urljoin(page_url, path))
        has_fetch = bool(re.search(rb"addEventListener\(\s*[\"']fetch[\"']", body))
        sw.setdefault("files", []).append(
            {"path": path, "status": status, "fetch_handler": has_fetch})
        if status != 200:
            issues.append(f"PWA 서비스워커 파일 HTTP {status}: {path}")
        elif not has_fetch:
            issues.append(f"PWA 서비스워커 fetch 핸들러 없음: {path}")
    # manifest 존재/파싱/필수 필드/아이콘
    man_href = _link_href(html, "manifest")
    out["manifest_href"] = man_href
    if not man_href:
        issues.append("PWA manifest 링크 없음")
        return out
    man_url = urllib.parse.urljoin(page_url, man_href)
    out["manifest_url"] = man_url
    status, body = _pwa_fetch(man_url)
    out["manifest_status"] = status
    if status != 200:
        issues.append(f"PWA manifest HTTP {status}: {man_href}")
        return out
    try:
        man = json.loads(body.decode("utf-8"))
    except Exception as e:
        issues.append(f"PWA manifest 파싱 실패: {str(e)[:60]}")
        return out
    for field in ("name", "short_name", "start_url"):
        out[field] = man.get(field)
        if not man.get(field):
            issues.append(f"PWA manifest {field} 없음")
    out["display"] = man.get("display")
    if man.get("display") not in ("standalone", "fullscreen", "minimal-ui"):
        issues.append(f"PWA manifest display 설치 불가 값: {man.get('display')}")
    if man.get("start_url"):
        su = urllib.parse.urljoin(man_url, man["start_url"])
        status, _ = _pwa_fetch(su, 65536)
        out["start_url_status"] = status
        if status != 200:
            issues.append(f"PWA start_url HTTP {status}: {man['start_url']}")
    icons = man.get("icons") or []
    def _cands(want, purpose):
        got = []
        for icon in icons:
            purposes = (icon.get("purpose") or "any").split()
            if purpose not in purposes:
                continue
            if f"{want}x{want}" in (icon.get("sizes") or "").split():
                got.append(icon)
        return got
    out["icons"] = {
        "192": _check_pwa_icon(_cands(192, "any"), 192, "192", man_url, issues),
        "512": _check_pwa_icon(_cands(512, "any"), 512, "512", man_url, issues),
        "maskable": _check_pwa_icon(_cands(512, "maskable"), 512,
                                     "maskable 512", man_url, issues),
    }
    return out

def check_pwa_public(name, url):
    """공개 주소 PWA 자산 200 실측. 비밀번호 게이트 앱은 게이트 HTML에
    manifest가 없고 자산이 401(pin_required)인 게 정상이라, 실패로
    세지 않고 gated로 기록만 한다(설치는 잠금 해제 후에만 검증 가능)."""
    status, body = _pwa_fetch(url, 3145728)
    html = body.decode("utf-8", "ignore")
    if status == 200 and not _link_href(html, "manifest") and "비밀번호" in html:
        return {"page_url": url, "gated": True, "issues": [],
                "note": "비밀번호 게이트 — 공개 PWA 자산 미검증"}
    out = check_pwa(name, url, html=html)
    out["page_status"] = status
    return out

def static_checks(name):
    """브라우저 없이 하는 검사 묶음 (인라인/노선도/하드코딩/PWA 로컬)."""
    out = {"hardcoded": check_hardcoded(name),
           "pwa": check_pwa(name, BASE + APP_PATHS[name])}
    ic = check_inline_core(name)
    if ic is not None:
        out["inline_core"] = ic
    if name == "shift":
        out["line2"] = check_line2()
    return out

def static_issues(name, st):
    issues = []
    ic = (st or {}).get("inline_core")
    if ic:
        if ic["external_count"]:
            issues.append(f"핵심 CSS/JS 외부 참조 {ic['external_count']}건: "
                          + ", ".join(ic["external_refs"][:4]))
        if ic["style_chars"] < 1000 or ic["script_chars"] < 1000:
            issues.append(f"핵심 인라인 부족 style={ic['style_chars']}자 script={ic['script_chars']}자")
    l2 = (st or {}).get("line2")
    if l2:
        bad = [k for k, ok in l2["checks"].items() if not ok]
        if bad:
            issues.append("노선도 가독성 실패: " + ", ".join(bad))
    hc = (st or {}).get("hardcoded") or {}
    if hc.get("found") and not hc.get("has_select_ui"):
        issues.append("하드코딩 개인값(선택 UI 없음): " + ", ".join(hc["found"]))
    issues += ((st or {}).get("pwa") or {}).get("issues", [])
    return issues

def check_public(browser, name, url, inapp=False):
    """공개 주소(pages.dev)를 390px·카카오 인앱 UA로 열어 자산 실패까지 본다.

    inapp=True면 서비스워커 차단에 더해 CDP로 느린 네트워크(1.6Mbps,
    지연 150ms)를 흉내 낸다 — 카카오 인앱+느린망 유사 조건.
    """
    result = {"app": name, "path": url, "public": True, "inapp": inapp,
              "blocked_assets": False}
    for attempt in range(2):  # 일시 네트워크 실패 1회 재시도
        ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                  service_workers="block",
                                  user_agent="Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36 KAKAOTALK 10.0")
        page = ctx.new_page()
        errors, bad = [], []
        page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)[:200]))
        def _on_resp(r, bad=bad):
            if r.status >= 400 and "pages.dev" in r.url:
                bad.append(f"{r.status} {urllib.parse.urlparse(r.url).path}")
        page.on("response", _on_resp)
        if inapp:  # 느린 네트워크 흉내 (실패해도 검사는 계속, 기록만 남긴다)
            try:
                cdp = ctx.new_cdp_session(page)
                cdp.send("Network.enable")
                cdp.send("Network.emulateNetworkConditions",
                         {"offline": False, "latency": 150,
                          "downloadThroughput": 1.6 * 1024 * 1024 / 8,
                          "uploadThroughput": 750 * 1024 / 8})
                result["throttle"] = "1.6Mbps/150ms"
            except Exception as e:
                result["throttle"] = "실패:" + str(e)[:60]
        try:
            resp = page.goto(url, wait_until="domcontentloaded",
                             timeout=60000 if inapp else 30000)
            result["status"] = resp.status if resp else None
            page.wait_for_timeout(7000 if inapp else 4000)
            result.update(measure_all(page))
            if result.get("skeletonVisible") or result.get("loadingText"):
                page.wait_for_timeout(3000)  # 늦은 로드와 멈춤 구분
                result.update(measure_all(page))
            result.pop("fatal", None)
        except Exception as e:
            result["fatal"] = str(e)[:300]
            result["status"] = None
        result["bad_responses"] = bad[:10]
        result["bad_count"] = len(bad)
        result["console_errors"] = errors[:6]
        result["clicks"] = []
        ctx.close()
        if result.get("status") == 200:
            break
    return result


CONTENT_CHECKS = [
    ("placeholderHits", "미완성 표시(undefined/NaN/null 등)"),
    ("internalHits", "내부 표기(uid·파일명) 노출"),
    ("bannerHits", "배너·팝업 계속 표시"),
    ("numberMismatch", "같은 화면 숫자 갈림"),
    ("statusContradiction", "정상 표시와 멈춘 숫자 모순"),
    ("legendMid", "범례·안내 줄 목록 중간 끼어듦"),
    ("emptyCells", "칸 아래 빈 공간 과다"),
    ("holidayCards", "휴무 날 근무 카드 표시"),
    ("badgeMisalign", "달력 배지 위치 들쭉날쭉"),
    ("wordBreak", "한글 단어 중간 깨짐"),
    ("daySleep", "주간에 박 수면 문구"),
    ("headerMismatch", "맨 위 문구와 소속 설정 갈림"),
    ("phraseHits", "통일 안 된 문구(바로 먹어야 가능)"),
]
def content_issues(r, prefix=""):
    return [f"{prefix}{label} {r[key]}건"
            for key, label in CONTENT_CHECKS if r.get(key)]

def verdict_public(r):
    issues = []
    tag = "인앱" if r.get("inapp") else "공개"
    if r.get("fatal"): issues.append(tag + " 로드 실패: " + r["fatal"][:80])
    if r.get("status") not in (200, None): issues.append(f"{tag} HTTP {r.get('status')}")
    min_text = 20 if r.get("gate") else 50  # 비밀번호 게이트는 짧은 게 정상
    if r.get("textLen", 0) < min_text:
        issues.append(f"{tag} 콘텐츠 부족 textLen={r.get('textLen')}")
    if r.get("overflowX", 0) > 4: issues.append(f"{tag} 가로 넘침 {r['overflowX']}px")
    if r.get("buttons", 0) == 0: issues.append(tag + " 버튼 없음")
    if r.get("brokenImgs"): issues.append(f"{tag} 깨진 이미지 {r['brokenImgs']}건")
    issues += [tag + " " + i for i in content_issues(r)]
    if r.get("svgOverflow"): issues.append(f"{tag} 차트·도형 넘침 {r['svgOverflow']}건")
    if r.get("skeletonVisible"): issues.append(tag + " 스켈레톤(불러오는 중) 미제거")
    if r.get("bad_count"):
        issues.append(f"{tag} 자산 실패 {r['bad_count']}건: {', '.join(r.get('bad_responses', [])[:3])}")
    perrs = [e for e in r.get("console_errors", []) if e.startswith("PAGEERROR")]
    if perrs: issues.append(f"{tag} JS 오류 {len(perrs)}건: {perrs[0][:80]}")
    if not r.get("inapp"):  # 인앱은 공개와 같은 자산이라 중복 판정 제외
        issues += ["공개 " + i for i in (r.get("pwa_public") or {}).get("issues", [])]
    return issues

def verdict(r):
    if r.get("public"):
        return verdict_public(r)
    issues = []
    blocked = r.get("blocked_assets")
    if r.get("fatal"): issues.append("로드 실패: " + r["fatal"][:80])
    if r.get("status") not in (200, None): issues.append(f"HTTP {r.get('status')}")
    if r.get("textLen", 0) < 50: issues.append(f"콘텐츠 부족 textLen={r.get('textLen')}")
    if r.get("overflowX", 0) > 4: issues.append(f"가로 넘침 {r['overflowX']}px")
    if r.get("kdContrast") is not None and r["kdContrast"] < 4.5 and not blocked:
        issues.append(f"낙폭 카드 제목 대비 부족 {r['kdContrast']} (기준 4.5)")
    if r.get("kdSparkOverflow") and not blocked:
        issues.append(f"낙폭 차트 넘침 {r['kdSparkOverflow']}건")
    if r.get("buttons", 0) == 0: issues.append("버튼 없음")
    if not blocked:
        if r.get("brokenImgs"): issues.append(f"깨진 이미지 {r['brokenImgs']}건")
        issues += content_issues(r)
        if r.get("tinyText", 0) >= 5: issues.append(f"읽기 어려운 작은 글자(<10px) {r['tinyText']}곳")
        if r.get("svgOverflow"): issues.append(f"차트·도형 넘침 {r['svgOverflow']}건")
        if r.get("dupIds"): issues.append(f"중복 id {r['dupIds']}건 (탭·버튼 오작동 위험)")
        if r.get("viewportMeta") is False: issues.append("viewport 메타 없음 (모바일 배율 깨짐)")
    if r.get("bigToggles") and not blocked: issues.append(f"거대 토글 {r['bigToggles']}")
    errs = [e for e in r.get("console_errors", []) if "favicon" not in e]
    if blocked:  # 차단 자체가 만든 ERR_FAILED는 제외
        errs = [e for e in errs if "ERR_FAILED" not in e and "Failed to load resource" not in e]
    if errs: issues.append(f"콘솔 오류 {len(errs)}건: {errs[0][:80]}")
    for f in r.get("freshness", []):
        if f.get("stale"):
            unit = "영업일" if f["business_days"] else "일"
            issues.append(f"자료 갱신 멈춤 {f['label']} 기준일={f.get('as_of')} "
                          f"나이={f.get('age')}{unit} (허용 {f['max_age']}{unit})"
                          + (f" 조회실패 {f['error']}" if f.get("error") else ""))
    if r.get("app") == "music" and not blocked and r.get("onboarding_skip_size"):
        w, h = r["onboarding_skip_size"]
        if w < 44 or h < 44:
            issues.append(f"온보딩 건너뛰기 터치 크기 미달 {w}x{h}px (기준 44px)")
    issues += static_issues(r.get("app"), r.get("static"))
    if not blocked:
        if not r.get("clicks"):
            issues.append("클릭 실측 0건 (선택자/버튼 확인 필요)")
        for c in r.get("clicks", []):
            if c.get("error"): issues.append(f"클릭 실패 {c['label']}")
            elif c.get("textLen", 999) < 30: issues.append(f"클릭 후 빈 화면 {c['label']}")
            issues += content_issues(c, f"클릭 후({c['label']}) ")
    if r.get("app") == "index" and not blocked:
        hub = r.get("bottom_hub")
        if not hub:
            issues.append("하단 탭 전수 클릭 실측 없음 (선택자/탭 확인 필요)")
        else:
            for t in hub:
                label = t.get("label") or t.get("hub")
                if t.get("error") or not t.get("ok"):
                    issues.append(f"하단 탭 클릭 실패 {label}"
                                  + (f" ({t['error']})" if t.get("error") else
                                     f" (활성={t.get('active')} 주소={t.get('url')})"))
                if t.get("hit_ok") is False:
                    issues.append(f"하단 탭 가려짐 {label} (중심 좌표에 다른 요소)")
                if t.get("h") is not None and t["h"] < HUB_TAB_MIN_H:
                    issues.append(f"하단 탭 터치 높이 미달 {label} {t['h']}px "
                                  f"(기준 {HUB_TAB_MIN_H}px)")
                # 작업 탭은 다른 앱(collab)으로 이동하므로 길이 상한 대상이 아니다
                if (t.get("hub") != "work" and t.get("scrollH") is not None
                        and t["scrollH"] > TAB_SCROLL_MAX):
                    issues.append(f"탭 화면 너무 김 {label} {t['scrollH']}px "
                                  f"(상한 {TAB_SCROLL_MAX}px, 기본 접힘/요약 필요)")
    return issues

def send_bus(topic, msg, kind="wake"):
    try:
        r = subprocess.run([sys.executable, f"{HOME}/.hermes/scripts/team_bus.py",
                            "send", topic, msg, "--from", "muse_4", "--kind", kind],
                           capture_output=True, text=True, timeout=60)
        print(f"team_bus {topic} rc={r.returncode}")
        return r.returncode == 0
    except Exception as e:
        print(f"team_bus {topic} FAIL {e}")
        return False

def new_failure_sigs(sig, prev):
    """이전에 없던 실패 서명만 골라 티켓 후보로 (합성 검증 대상)."""
    return [x for x in sig if x not in set(prev)]

def issue_tickets(out, sig, prev):
    """새로 생긴 검수 실패를 티켓으로 자동 발행한다. 같은 실패 반복은 발행 안 함.
    QA_TICKET_DRYRUN=1이면 발행 없이 후보만 출력(합성 검증용). 회당 최대 3건."""
    fresh = new_failure_sigs(sig, prev)
    if not fresh:
        return []
    by_key = {}
    for r in out:
        if not r["issues"]:
            continue
        key = f"{r['app']}{'인앱' if r.get('inapp') else '공개' if r.get('public') else ''}{'B' if r['blocked_assets'] else ''}"
        by_key.setdefault(key, r)
    made = []
    for entry in fresh[:3]:
        key = entry.split(":", 1)[0]
        r = by_key.get(key)
        if not r:
            continue
        title = f"[자동검수] {key} {r['issues'][0][:60]}"
        content = ("전 앱 실사용 검수(full_app_qa.py, 무토큰)에서 새로 발견된 실패.\n"
                   f"앱: {key}\n문제: " + "; ".join(r["issues"]) +
                   "\n증거: ~/.hermes/logs/full_app_qa.json, full_app_qa.log"
                   "\n검수 정본: ~/.hermes/docs/APP_QA_PATTERN.md"
                   "\n합격: full_app_qa.py 해당 앱 재실행 통과 + 검수 패턴에 재발 방지 항목 확인")
        if os.environ.get("QA_TICKET_DRYRUN") == "1":
            print(f"QA_TICKET_DRYRUN would issue: {title}")
            made.append(title)
            continue
        for _ in range(4):
            try:
                res = subprocess.run(
                    [sys.executable, f"{HOME}/.hermes/scripts/queue_board.py", "add",
                     "--title", title, "--owner", "muse_4", "--content", content,
                     "--source", "full_app_qa", "--size", "S",
                     "--verify-cmd", f"python3 {HOME}/.hermes/scripts/full_app_qa.py {r['app']}",
                     "--recipe", "custom", "--assign-reason", "자동검수 실패 수리"],
                    capture_output=True, text=True, timeout=60)
            except Exception as e:
                print(f"QA ticket FAIL {title}: {e}")
                break
            if res.returncode != 75:  # 75=BOARD_BUSY 재시도
                print(f"QA ticket rc={res.returncode} {title} {(res.stdout or res.stderr)[-160:]}")
                if res.returncode == 0:
                    made.append(title)
                break
            time.sleep(3)
    if made:
        with open(f"{HOME}/.hermes/logs/full_app_qa.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} full_app_qa 티켓 자동발행 {len(made)}건: "
                    + " | ".join(made) + "\n")
    return made

def alert(out):
    bad = [r for r in out if r["issues"] and not r["blocked_assets"]]
    badb = [r for r in out if r["issues"] and r["blocked_assets"]]
    sig = sorted(f"{r['app']}{'인앱' if r.get('inapp') else '공개' if r.get('public') else ''}{'B' if r['blocked_assets'] else ''}:{re.sub(r'[0-9]+','#',';'.join(r['issues']))}"
                 for r in bad + badb)
    state_path = f"{HOME}/.hermes/logs/full_app_qa_alert_state.json"
    try:
        prev = json.load(open(state_path)).get("sig", [])
    except Exception:
        prev = []
    detail = ", ".join(f"{r['app']}{'인앱' if r.get('inapp') else '공개' if r.get('public') else ''}{'차단' if r['blocked_assets'] else ''}({'; '.join(r['issues'])[:90]})"
                       for r in bad + badb)
    line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} full_app_qa "
            f"{'FAIL' if sig else 'OK'} normal_bad={len(bad)} blocked_bad={len(badb)} "
            f"total={len(out)} {detail}".strip())
    with open(f"{HOME}/.hermes/logs/full_app_qa.log", "a") as f:
        f.write(line + "\n")
    print(line)
    if sig and sig != prev:
        issue_tickets(out, sig, prev)
        msg = (f"[전 앱 검수 실패] 정상 {len(bad)}앱·자산차단 {len(badb)}앱 문제. {detail} "
               f"— 결과 ~/.hermes/logs/full_app_qa.json")
        send_bus("#앱QA", msg, "wake")
        if len(bad) >= 3 or any(r.get("fatal") for r in bad):
            send_bus("#긴급비상", msg, "wake")
    elif not sig and prev:
        send_bus("#앱QA", "[전 앱 검수 회복] 로컬+공개+자산차단 전부 통과", "info")
    with open(state_path, "w") as f:
        json.dump({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sig": sig}, f, ensure_ascii=False)

def main():
    flags = ("--alert", "--public-only", "--inapp-only", "--static-only", "--pwa-only")
    args = [a for a in sys.argv[1:] if a not in flags]
    do_alert = "--alert" in sys.argv
    public_only = "--public-only" in sys.argv
    inapp_only = "--inapp-only" in sys.argv
    static_only = "--static-only" in sys.argv
    pwa_only = "--pwa-only" in sys.argv
    known = {a[0] for a in APPS}
    if any(a not in known for a in args):
        print(f"알 수 없는 앱: {args} (가능: {[a[0] for a in APPS]})")
        return 2
    apps = [] if (public_only or inapp_only or static_only or pwa_only) else [a for a in APPS if not args or a[0] in args]
    pub_apps = [] if (inapp_only or static_only or pwa_only) else [a for a in PUBLIC_APPS if not args or a[0] in args]
    inapp_apps = [] if (public_only or static_only or pwa_only) else [
        (n, u) for n, u in PUBLIC_APPS if n in INAPP_APPS and (not args or n in args)]
    if static_only:
        out = []
        for name, _ in [a for a in APPS if not args or a[0] in args]:
            st = static_checks(name)
            r = {"app": name, "static_only": True, "blocked_assets": False,
                 "static": st, "issues": static_issues(name, st)}
            out.append(r)
            print(f"[{name}:static] {st} issues={r['issues']}", flush=True)
        bad = [r for r in out if r["issues"]]
        print(f"SUMMARY static_bad={len(bad)} total={len(out)}")
        return 1 if bad else 0
    if pwa_only:
        out = []
        for name, path in [a for a in APPS if not args or a[0] in args]:
            pwa = check_pwa(name, BASE + path)
            r = {"app": name, "pwa_only": True, "blocked_assets": False,
                 "pwa": pwa, "issues": pwa["issues"]}
            out.append(r)
            print(f"[{name}:pwa] manifest={pwa.get('manifest_status')} "
                  f"name={pwa.get('name')} display={pwa.get('display')} "
                  f"theme={pwa.get('theme_color')} issues={r['issues']}", flush=True)
        for name, url in [a for a in PUBLIC_APPS if not args or a[0] in args]:
            pwa = check_pwa_public(name, url)
            r = {"app": name, "pwa_only": True, "public": True,
                 "blocked_assets": False, "pwa_public": pwa,
                 "issues": ["공개 " + i for i in pwa["issues"]]}
            out.append(r)
            print(f"[{name}:pwa-public] gated={pwa.get('gated', False)} "
                  f"manifest={pwa.get('manifest_status')} issues={r['issues']}", flush=True)
        os.makedirs(f"{HOME}/.hermes/logs", exist_ok=True)
        with open(f"{HOME}/.hermes/logs/full_app_qa_partial.json", "w") as f:
            json.dump({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "results": out},
                      f, ensure_ascii=False, indent=1)
        bad = [r for r in out if r["issues"]]
        print(f"SUMMARY pwa_bad={len(bad)} total={len(out)}")
        return 1 if bad else 0
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path in apps:
            r = check_app(browser, name, path)
            r["freshness"] = check_freshness(name)
            r["static"] = static_checks(name)
            r["issues"] = verdict(r)
            out.append(r)
            print(f"[{name}] status={r.get('status')} text={r.get('textLen')} cards={r.get('cards')} "
                  f"empty={r.get('emptyState')} btn={r.get('buttons')} overflow={r.get('overflowX')} "
                  f"clicks={len(r.get('clicks', []))} skip_size={r.get('onboarding_skip_size')} "
                  f"freshness={r['freshness']} issues={r['issues']}", flush=True)
            rb = check_app(browser, name, path, block_assets=True)
            rb["issues"] = verdict(rb)
            out.append(rb)
            print(f"[{name}:blocked] text={rb.get('textLen')} cards={rb.get('cards')} btn={rb.get('buttons')} "
                  f"issues={rb['issues']}", flush=True)
        for name, url in pub_apps:
            r = check_public(browser, name, url)
            r["pwa_public"] = check_pwa_public(name, url)
            r["issues"] = verdict(r)
            out.append(r)
            print(f"[{name}:public] status={r.get('status')} text={r.get('textLen')} "
                  f"btn={r.get('buttons')} overflow={r.get('overflowX')} gate={r.get('gate')} "
                  f"skeleton={r.get('skeletonVisible')} bad={r.get('bad_count')} "
                  f"issues={r['issues']}", flush=True)
        for name, url in inapp_apps:
            r = check_public(browser, name, url, inapp=True)
            r["issues"] = verdict(r)
            out.append(r)
            print(f"[{name}:inapp] status={r.get('status')} text={r.get('textLen')} "
                  f"btn={r.get('buttons')} overflow={r.get('overflowX')} "
                  f"skeleton={r.get('skeletonVisible')} bad={r.get('bad_count')} "
                  f"throttle={r.get('throttle')} issues={r['issues']}", flush=True)
        browser.close()
    os.makedirs(f"{HOME}/.hermes/logs", exist_ok=True)
    fname = "full_app_qa.json" if not args and not (public_only or inapp_only) else "full_app_qa_partial.json"
    with open(f"{HOME}/.hermes/logs/{fname}", "w") as f:
        json.dump({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "results": out}, f,
                  ensure_ascii=False, indent=1)
    bad = [r for r in out if r["issues"] and not r["blocked_assets"]]
    badb = [r for r in out if r["issues"] and r["blocked_assets"]]
    pub_bad = [r for r in bad if r.get("public") and not r.get("inapp")]
    inapp_bad = [r for r in bad if r.get("inapp")]
    print(f"SUMMARY normal_bad={len(bad)} blocked_bad={len(badb)} "
          f"public_bad={len(pub_bad)} inapp_bad={len(inapp_bad)} total={len(out)}")
    if do_alert and not args and not public_only:
        alert(out)
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
