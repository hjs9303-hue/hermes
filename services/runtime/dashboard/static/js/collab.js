"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pad2 = (n) => String(n).padStart(2, "0");
const hhmmss = (t) => { const d = new Date(t); return isNaN(d) ? "–" : `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`; };
const ago = (iso) => {
  if (!iso) return "";
  const t = typeof iso === "number" ? iso : Date.parse(iso);
  if (isNaN(t)) return iso;
  const d = Math.max(0, (Date.now() - t) / 1000);
  if (d < 60) return Math.round(d) + "초 전";
  if (d < 3600) return Math.round(d / 60) + "분 전";
  if (d < 86400) return Math.round(d / 3600) + "시간 전";
  return Math.round(d / 86400) + "일 전";
};
const fmtTs = (iso) => {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (isNaN(t)) return iso;
  const d = new Date(t);
  return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};
const OWNER = {keyring:"키링1(1 지우)", hermes:"헤르메스", hermes_2:"헤르메스 2", muse:"뮤즈1(1 지우)", any:"공용", pickle:"피클1(1 지우)",
               pickle_2:"피클4(4 정심)", keyring_2:"키링2(2 인우)",
               pickle_3:"피클3(3 유경)", keyring_3:"키링3(3 유경)", cue:"큐잉(1 지우)",
               keyring_4:"키링4(4 정심)", pickle_4:"피클2(2 인우)", muse_2:"뮤즈2(2 인우)", queing_2:"큐잉2(2 인우)",
               muse_3:"뮤즈3(3 유경)", queuing_3:"큐잉3(3 유경)",
               gemini:"제미나이", gemini_agent:"제미나이 에이전트",gemini_auto:"제미나이 AUTO1", gemini_auto_2:"제미나이 AUTO2", gemini_2:"제미나이2", gemini_3:"제미나이3", gemini_4:"제미나이4", gemini_5:"제미나이5",
               keyring_5:"키링5(민우)", queing:"큐잉(1 지우)", all:"전체", jiwoo:"지우님",
               coord_duty:"총괄팀 당번", queue_watcher:"대기열 감시", queue_renotify:"다시 알림",
               proposal_nag:"제안 알림", coordinator_watch:"조율 감시", nightly_qa:"야간 점검",
               svc_alert:"서비스 알림", "bridge-rescue":"다리 복구",
               "조율팀":"총괄팀", "총괄팀":"총괄팀", "실행팀":"실행팀", "지원팀":"지원팀",
               autochain:"자동 연쇄", queue_board:"큐 보드", queue_auto_verify:"자동 검증", unknown:"시스템"};
const ownerKr = (v) => OWNER[String(v || "").toLowerCase()] || v || "공용";
const STATUS = {done:"완료", running:"작업 중", queued:"대기 중", failed:"실패",
                idle:"대기", assigned:"배정", notice:"공지", completed:"완료", error:"오류", blocked:"보류", warn:"주의",
                doing:"진행 중", teach:"배움 공유", info:"알림", note:"메모", reply:"답글",
                held:"보류", claiming:"가져가는 중", waiting:"대기 중"};
const statusKr = (v) => STATUS[String(v || "").toLowerCase()] || v || "기록";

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
  if (/^(?:queue_renotify|watchdog|queue_watch|service_alert|coord_duty|nightly_qa|bridge_heal|bridge-rescue|nightly_qa|queue_watcher|queue_board|svc_alert|backlog_sync|대기열 감시|서비스 알림|조율 당번|야간 점검|다리 복구|작업판)$/i.test(src)) return true;
  if (/^(?:py_compile|node --check|traceback \(most recent)/i.test(body)) return true;
  /* 2026-12-15 (261215-39): 반납·거절·수거 자동 로그는 서버와 같은 기준으로 숨긴다 */
  if (["반납","가져감","배정","넘김","수거","거절"].includes(String(m.stage || ""))) return true;
  if (st === "claiming") return true;
  if (/완료를 시도해 거절하고 대기로 되돌렸|가짜 완료 의심|방치된 티켓을 대기\/로 되돌렸|스스로 가져가기:/.test(body)) return true;
  return false;
}

/* 같은 알림은 한 번만 보여 준다 (2026-12-14).
   완료 한 건이 완료 알림·배움 알림·조율팀 보고 세 갈래로 겹쳐 올라오던 길을
   여기서 한 건으로 접는다. 내용이 똑같은 알림도 한 시간 안에는 한 번만 남긴다. */
function dedupChatMessages(msgs) {
  const out = [], seen = new Map();
  const coreOf = (m) => {
    let s = String((m && (m.summary || m.task)) || "");
    s = s.replace(/^\[[^\]]+\]\s*(완료|가져감|진행|보류|반납|넘김)\s*·\s*사람:\s*\S+\s*·[^\n]*\n?/, "");
    s = s.split(/(^|\n)다음 할 일:/)[0];
    s = s.replace(/\(근거:[^)]*\)\s*$/, "");
    s = s.replace(/^\[배움:[^\]]+\]\s*/, "");
    return s.replace(/\s+/g, " ").trim().toLowerCase();
  };
  const toNorm = (m) => {
    const t = String(m.to || "").toLowerCase();
    return ["all", "any", "조율팀", "총괄팀", ""].includes(t) ? "전체" : t;
  };
  for (const m of (msgs || [])) {
    /* 2026-12-14: 답장(스레드에 이어 붙은 글)은 내용이 비슷해도 지우지 않는다.
       지우면 대화가 끊겨 양방향 흐름이 사라진다. */
    if (m && m.thread_id && m.id && m.thread_id !== m.id) { out.push(m); continue; }
    const src = String(m.source || "").toLowerCase();
    const ts = Date.parse(m.ts || "") || 0;
    const st = String(m.status || "").toLowerCase();
    const text = String(m.task || "") + " " + String(m.summary || "");
    const tid = m.ticket_id || (text.match(/\b(\d{6}-\d+)\b/) || [])[1] || "";
    const keys = [];
    const core = coreOf(m);
    const taskCore = String(m.task || "").replace(/^\[배움:[^\]]+\]\s*/, "").replace(/\s+/g, " ").trim().toLowerCase();
    if (core.length >= 12 || taskCore.length >= 12)
      keys.push(["core|" + src + "|" + toNorm(m) + "|" + taskCore + "|" + core, 3600]);
    if (tid && (st === "done" || st === "completed" || st === "teach" || m.stage === "완료"))
      keys.push(["done|" + tid, 1800]);
    let dupIdx = -1;
    for (const [k, win] of keys) {
      const prev = seen.get(k);
      if (prev && (!ts || !prev.ts || Math.abs(ts - prev.ts) <= win * 1000)) { dupIdx = prev.idx; break; }
    }
    if (dupIdx >= 0) {
      const kept = out[dupIdx];
      const keptSt = String(kept.status || "").toLowerCase();
      if ((keptSt === "teach" && (st === "done" || st === "completed"))
          || (kept.stage !== "완료" && m.stage === "완료")) {
        out[dupIdx] = m;
        for (const [k] of keys) seen.set(k, {idx: dupIdx, ts: ts || (seen.get(k) || {}).ts || 0});
      }
      continue;
    }
    const idx = out.length;
    out.push(m);
    for (const [k] of keys) seen.set(k, {idx, ts});
  }
  /* 2026-12-14 가져감·배정 반복은 한 말풍선으로 묶는다. 완료·막힘은 그대로 자세히. */
  const grouped = []; const bundles = new Map();
  const stageOf = (m) => {
    if (m.stage) return String(m.stage);
    const t = String(m.summary || "");
    const x = t.match(/\]\s*(가져감|배정|완료|진행|보류|반납|넘김)\s*·/);
    if (x) return x[1];
    const st = String(m.status || "").toLowerCase();
    if (st === "assigned" || st === "claiming") return "배정";
    if (st === "queued" && /배정/.test(t)) return "배정";
    return "";
  };
  const oneLine = (m) => String(m.summary || m.task || "").split("\n")[0].replace(/^\[[^\]]+\]\s*/, "").slice(0, 90);
  for (const m of out) {
    const g = stageOf(m);
    if (g === "가져감" || g === "배정") {
      const bk = g + "|" + Math.floor((Date.parse(m.ts || "") || 0) / 1800000);
      let bundle = bundles.get(bk);
      if (bundle) {
        bundle._items.push(oneLine(m)); bundle.ts = m.ts;
        bundle.summary = g + " " + bundle._items.length + "건\n" + bundle._items.map(x => "· " + x).join("\n");
        grouped.splice(grouped.indexOf(bundle), 1); grouped.push(bundle);
        continue;
      }
      bundle = Object.assign({}, m, {_stage: g, _items: [oneLine(m)], _orig: m, task: g + " 묶음", summary: g + " 1건\n· " + oneLine(m)});
      bundles.set(bk, bundle); grouped.push(bundle); continue;
    }
    grouped.push(m);
  }
  return grouped.map(m => (m._items && m._items.length === 1) ? m._orig : m);
}
function plainChatText(s, maxLen) {
  if (s === null || s === undefined) return "";
  var t = String(s);
  t = t.replace(/^[①]\s*결과:\s*/g, "");
  t = t.replace(/\s*[②]\s*변경\s*파일:\s*/g, " · 수정한 곳: ");
  t = t.replace(/\s*[③]\s*검증:\s*/g, " · 확인 결과: ");
  t = t.replace(/\(백업\s*\.bak[^)]*\)/g, "");
  t = t.replace(/\(근거:[^)]*(?:\([^)]*\)[^)]*)*\)/g, "");
  /* 파일명을 쉬운 화면 이름으로 번역 (내용 보존) */
  t = t.replace(/(?:dashboard\/)?index\.html/gi, "대시보드 메인 화면");
  t = t.replace(/(?:dashboard\/)?collab\.html/gi, "협업 관제 화면");
  t = t.replace(/(?:dashboard\/)?music\.html/gi, "뮤직앱 화면");
  t = t.replace(/(?:dashboard\/)?study\.html/gi, "공부앱 화면");
  t = t.replace(/(?:static\/js\/)?app-main\.js/gi, "대시보드 화면 동작 파일");
  t = t.replace(/server\.py/gi, "웹 서버");
  t = t.replace(/queue_board\.py/gi, "작업판 관리");
  t = t.replace(/factory_supervisor\.py/gi, "무토큰 감독관");
  t = t.replace(/hermes_scout\.py/gi, "5초 비서");
  t = t.replace(/(?:hermes[_-])?queue[_-]auto[_-]verify(?:\.(?:py|service|timer))?/gi, "완료 자동 검사기");
  t = t.replace(/hermes_queue_watcher(?:\.py)?/gi, "5초 대기열 감시기");
  t = t.replace(/zero_token_ops(?:\.py)?/gi, "무토큰 자동 청소기");
  t = t.replace(/study_audio_api(?:\.py)?/gi, "음원·오디오 서버");
  t = t.replace(/chabun_live_radar(?:\.py)?/gi, "15분 투자 레이더");
  t = t.replace(/gemini_wake_gate(?:\.py)?/gi, "제미나이 깨우기 검사기");
  t = t.replace(/\bExecCondition\b/gi, "실행 조건");
  t = t.replace(/\bskip\b/gi, "건너뛰기");
  t = t.replace(/(\d+)\s*tick/gi, "$1번 주기");
  t = t.replace(/워커/g, "일꾼");
  t = t.replace(/게이트/g, "자동 검사");
  t = t.replace(/restic[_-]backup[_-]share(?:\.\w+)?/gi, "공유폴더 자동 백업");
  t = t.replace(/bridge[_-]rescue(?:\.py)?/gi, "다리 복구기");
  t = t.replace(/queue[_-]ops(?:\.py)?/gi, "작업판 도우미");
  t = t.replace(/collab\.py/gi, "협업 관제 서버");
  t = t.replace(/\bstudy-app\b/gi, "공부앱");
  t = t.replace(/\bmusic-app\b/gi, "뮤직앱");
  t = t.replace(/\bowner\s*[:=]\s*["']?any["']?/gi, "담당 공용");
  t = t.replace(/\bowner\b/gi, "담당자");
  t = t.replace(/\bany\b/gi, "공용");
  t = t.replace(/\bpri(?:o)?\b/gi, "우선순위");
  t = t.replace(/\bclaim\b/gi, "일감 집기");
  t = t.replace(/\bhandoff\b/gi, "작업 넘기기");
  t = t.replace(/\bsystemd\b/gi, "시스템");
  t = t.replace(/\btimer\b/gi, "자동 예약");
  t = t.replace(/\bhumanizeCmd\b/gi, "명령어 한글 변환");
  t = t.replace(/\bkeyring_5\b/gi, "키링5");
  t = t.replace(/\bkeyring_4\b/gi, "키링4");
  t = t.replace(/\bkeyring_3\b/gi, "키링3");
  t = t.replace(/\bkeyring_2\b/gi, "키링2");
  t = t.replace(/\bkeyring\b/gi, "키링1");
  t = t.replace(/\bpickle_3\b/gi, "피클3");
  t = t.replace(/\bpickle_4\b/gi, "피클2");
  t = t.replace(/\bpickle_2\b/gi, "피클4");
  t = t.replace(/\bpickle\b/gi, "피클1");
  t = t.replace(/\bmuse_2\b/gi, "뮤즈2");
  t = t.replace(/\bmuse\b/gi, "뮤즈1");
  t = t.replace(/\bhermes_2\b/gi, "헤르메스2");
  t = t.replace(/\bhermes\b/gi, "헤르메스");
  t = t.replace(/\bqueing_2\b/gi, "큐잉2");
  t = t.replace(/\bqueing\b/gi, "큐잉");
  t = t.replace(/\bcue\b/gi, "큐잉");
  t = t.replace(/\bcoord_duty\b/gi, "총괄팀 당번");
  t = t.replace(/\bqueue_renotify\b/gi, "다시 알림");
  t = t.replace(/\bqueue_watcher\b/gi, "대기열 감시");
  t = t.replace(/\bproposal_nag\b/gi, "제안 알림");
  t = t.replace(/\bgemini_?([1-5])?\b/gi, function(_, n){ return "제미나이" + (n || ""); });
  t = t.replace(/ui_smoke_390\.py/gi, "모바일 화면 점검기");
  t = t.replace(/full_app_qa\.py/gi, "전 앱 자동 검수기");
  t = t.replace(/\b[\w-]+\.(?:py|db)\b/gi, "내부 파일");
  t = t.replace(/\/home\/[\w-]+\/[^\s)"']*/gi, "내부 경로");
  t = t.replace(/\b(?:localhost|127\.0\.0\.1)(?::\d+)?\b/gi, "내부 서버");
  t = t.replace(/\b(?:uid|TODO|FIXME)\b/gi, "내부 항목");
  t = t.replace(/(?:전체\s*)?대기(?=\s+[0-9])/g, "대기함");
  /* 개발자 용어를 쉬운 한국어로 번역 (내용 보존) */
  t = t.replace(/인라인\s*onclick/gi, "개별 버튼 연결");
  t = t.replace(/data-act[^(\s,)]*/gi, "공통 버튼 속성");
  t = t.replace(/document\s*레벨\s*이벤트\s*위임/gi, "화면 전체 일괄 버튼 처리");
  t = t.replace(/이벤트\s*위임/gi, "일괄 버튼 처리");
  t = t.replace(/스텁\s*DOM\s*단위테스트/gi, "가상 화면 사전 점검");
  t = t.replace(/단위테스트/gi, "사전 점검");
  t = t.replace(/\bnode\s*--check\b/gi, "화면 코드 문법 검사");
  t = t.replace(/\bpy_compile\b/gi, "파이썬 문법 검사");
  t = t.replace(/playwright[^)]*/gi, "모바일 자동 점검기");
  t = t.replace(/전용\s*venv\s*[\w-]+/gi, "전용 점검 환경");
  t = t.replace(/390x844(?:\([^)]*\))?/gi, "모바일 화면 크기");
  t = t.replace(/systemd\s*타이머/gi, "자동 예약 실행");
  t = t.replace(/\bHTTP\s*200\b/gi, "정상 접속(200)");
  t = t.replace(/\bHTTP\s*404\b/gi, "페이지 없음(404)");
  t = t.replace(/\bHTTP\s*50[0-9]\b/gi, "서버 오류");
  t = t.replace(/\b(?:GET|POST)\s+\/[^\s→]+/gi, "화면 데이터 요청");
  t = t.replace(/\/(?:home|mnt|var|etc|usr|tmp)\/[\w가-힣.\-\/]+\/([\w가-힣.\-]+)/g, "$1");
  t = t.replace(/~\/[\w가-힣.\-\/]+\/([\w가-힣.\-]+)/g, "$1");
  t = t.replace(/\b(?:TypeError|ReferenceError|SyntaxError|NameError|AttributeError|KeyError|ValueError|FileNotFoundError|RuntimeError)\b[^\n]*/g, "처리 중 일시적인 오류가 났어요");
  t = t.replace(/\b(?:Failed to fetch|NetworkError|ECONNREFUSED|ETIMEDOUT|502 Bad Gateway|504 Gateway Timeout)\b[^\n]*/gi, "서버와 연결이 잠시 원활하지 않아요");
  t = t.replace(/\b(?:rc|exit_code|exit)\s*[:=]?\s*\d+/gi, "");
  t = t.replace(/\s{2,}/g, " ").trim();
  if (maxLen && t.length > maxLen) t = t.slice(0, maxLen) + "…";
  return t;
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

const statusClass = (v) => {
  const s = String(v || "").toLowerCase();
  if (s === "done" || s === "completed") return "ok";
  if (s === "running") return "run";
  if (s === "assigned" || s === "idle" || s === "queued") return "warn";
  if (s === "failed" || s === "error" || s === "blocked") return "err";
  return "";
};
const lifeClass = (lc) => {
  const s = String(lc || "");
  if (s === "최종완료") return "ok";
  if (s === "완료보고") return "warn";
  if (s === "진행" || s === "자동검증") return "run";
  if (s === "실패" || s === "보류") return "err";
  return "";
};

/* ---------------- 상태 ---------------- */
const S = {backlog:null, worker:null, collab:null, agentFilter:""};
const dirty = {home:true, tasks:true, agents:true, log:true, system:true, chat:true, notices:true, research:true, ledger:true};
let current = "home";
let screenAt = null;       // 화면 갱신 시각
let lastErr = "";

// 명단은 이 한곳에서만 정한다. 팀·가족·역할·방식·소속은 여기서 만들어 낸다.
// 2026-12-16 정본(구조_현행_2026-12-15.md, 261215-209·261216-135) 기준 17명 = 총괄 6(제미나이·제미나이 에이전트) · 실행 7 · 지원 4.
// 이름에 괄호 닉네임은 쓰지 않는다. 소속(org)은 카드 배지로 보여 준다.
const ORG_KR = {direct:"지우직속", cloud:"클라우드팀", local:"N100"};
const ROSTER_DEF = [
  {id:"muse", name:"뮤즈1", family:"뮤즈", team:"총괄팀", role:"총괄", mode:"앱", org:"direct", coord:true},
  {id:"muse_2", name:"뮤즈2", family:"뮤즈", team:"총괄팀", role:"총괄", mode:"앱", org:"direct", coord:true},
  {id:"muse_3", name:"뮤즈3", family:"뮤즈", team:"총괄팀", role:"총괄", mode:"앱", org:"direct", coord:true},
  {id:"pickle", name:"피클1", family:"피클", team:"총괄팀", role:"총괄", mode:"앱", org:"direct"},
  {id:"pickle_2", name:"피클4", family:"피클", team:"총괄팀", role:"총괄", mode:"앱", org:"cloud"},
  {id:"pickle_3", name:"피클3", family:"피클", team:"실행팀", role:"실행", mode:"자동", org:"cloud"},
  {id:"pickle_4", name:"피클2", family:"피클", team:"실행팀", role:"실행", mode:"앱", org:"direct"},
  {id:"keyring", name:"키링1", family:"키링", team:"실행팀", role:"실행", mode:"앱", org:"direct"},
  {id:"keyring_2", name:"키링2", family:"키링", team:"실행팀", role:"실행", mode:"자동", org:"direct"},
  {id:"keyring_3", name:"키링3", family:"키링", team:"실행팀", role:"실행", mode:"자동", org:"cloud"},
  {id:"keyring_4", name:"키링4", family:"키링", team:"실행팀", role:"실행", mode:"앱", org:"cloud"},
  {id:"keyring_5", name:"키링5", family:"키링", team:"실행팀", role:"실행", mode:"자동", org:"cloud"},
  {id:"cue", name:"큐잉", family:"큐잉", team:"지원팀", role:"지원", mode:"앱", org:"direct"},
  {id:"queing_2", name:"큐잉2", family:"큐잉", team:"지원팀", role:"지원", mode:"앱", org:"direct"},
  {id:"queuing_3", name:"큐잉3", family:"큐잉", team:"지원팀", role:"지원", mode:"앱", org:"direct"},
  {id:"hermes", name:"헤르메스", family:"헤르메스", team:"지원팀", role:"지원", mode:"자동", org:"local"},
  {id:"hermes_2", name:"헤르메스 2", family:"헤르메스", team:"지원팀", role:"지원", mode:"자동", org:"local"},
  {id:"gemini_agent", name:"제미나이 에이전트", family:"제미나이", team:"총괄팀", role:"총괄", mode:"자동", org:"local"},
  {id:"gemini_auto", name:"제미나이 AUTO1", family:"제미나이", team:"실행팀", role:"실행", mode:"자동", org:"local"},
  {id:"gemini_auto_2", name:"제미나이 AUTO2", family:"제미나이", team:"실행팀", role:"실행", mode:"자동", org:"local"}
];
/* 2026-12-16 지우님 확정 (261216-304): 숫자 = 폰 주인. 1 지우 · 2 인우 · 3 유경 · 4 정심 · 키링5 = 민우(회사 동기) */
const PHONE_OWNER = {
  muse:{no:"1",name:"지우"}, pickle:{no:"1",name:"지우"}, keyring:{no:"1",name:"지우"}, queing:{no:"1",name:"지우"}, cue:{no:"1",name:"지우"},
  muse_2:{no:"2",name:"인우"}, keyring_2:{no:"2",name:"인우"}, queing_2:{no:"2",name:"인우"}, pickle_4:{no:"2",name:"인우"},
  muse_3:{no:"3",name:"유경"}, queuing_3:{no:"3",name:"유경"}, keyring_3:{no:"3",name:"유경"}, pickle_3:{no:"3",name:"유경"},
  pickle_2:{no:"4",name:"정심"}, keyring_4:{no:"4",name:"정심"},
  keyring_5:{no:"",name:"민우"}
};
/* 한도 충전 주기 (2026-12-16 지우님 확정, 261216-304): 키링 매일 00시 · 피클 매일 04시 · 뮤즈/큐잉 주간 · 제미나이 에이전트 5시간(주간 여유) */
const LIMIT_CYCLE = {
  keyring:"매일 00시 충전", keyring_2:"매일 00시 충전", keyring_3:"매일 00시 충전", keyring_4:"매일 00시 충전", keyring_5:"매일 00시 충전",
  pickle:"매일 04시 충전", pickle_2:"매일 04시 충전", pickle_3:"매일 04시 충전", pickle_4:"매일 04시 충전",
  muse:"주간 한도", muse_2:"주간 한도", muse_3:"주간 한도", queing:"주간 한도", cue:"주간 한도", queing_2:"주간 한도", queuing_3:"주간 한도",
  gemini_agent:"5시간 제한 · 주간 여유"
};
function phoneTagHtml(who) {
  const p = PHONE_OWNER[who];
  if (!p) return "";
  const txt = (p.no ? p.no + " " : "") + p.name;
  const tip = p.no ? ("폰 주인 " + p.no + " " + p.name) : (p.name + " · 회사 동기");
  return `<span class="ph${p.no ? " ph" + p.no : " phm"}" title="${esc(tip)}">${esc(txt)}</span>`;
}
function limitCycleHtml(who) {
  const t = LIMIT_CYCLE[who];
  return t ? `<div class="alim limitcycle" title="한도 충전 주기">한도 <b>${esc(t)}</b></div>` : "";
}
const WORKERS = ROSTER_DEF.filter(p => !p.coord).map(p => [p.id, p.name]);
const COORD = ROSTER_DEF.filter(p => p.coord).map(p => [p.id, p.name]);
const ROSTER = ROSTER_DEF.map(p => [p.id, p.name]);
const ROSTER_BY_ID = Object.fromEntries(ROSTER_DEF.map(p => [p.id, p]));
function rosterGroups(key, order) {
  const out = {};
  order.forEach(name => { out[name] = ROSTER_DEF.filter(p => p[key] === name).map(p => p.id); });
  return out;
}
const TEAMS = rosterGroups("team", ["총괄팀", "실행팀", "지원팀"]);
const FAMILIES = rosterGroups("family", ["뮤즈", "피클", "키링", "헤르메스", "큐잉", "제미나이"]);
const ROLE = Object.fromEntries(ROSTER_DEF.map(p => [p.id, p.role]));
const MODE = Object.fromEntries(ROSTER_DEF.map(p => [p.id, p.mode]));
const ORG = Object.fromEntries(ROSTER_DEF.map(p => [p.id, p.org || ""]));
const LANE_KR = {ocr_excerpt:"피디에프 글자 뽑기", flashcards:"암기 카드 만들기",
                 llm_doc:"문서 쓰기", sandbox_patch:"코드 고치기"};

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove("show"), 1800);
}

/* 261216-311: 소통메모 새 글 → 알림 팝업(토스트). 조용한 시간 설정(display-settings.js)은 localStorage 값을 따른다. */
function _dsQuietNow() {
  try {
    const ds = JSON.parse(localStorage.getItem("hermes-display-settings") || "{}");
    if (!ds.quietOn) return false;
    const toMin = (v) => { const p = String(v || "00:00").split(":"); return (Number(p[0]) || 0) * 60 + (Number(p[1]) || 0); };
    const a = toMin(ds.quietStart), b = toMin(ds.quietEnd), d = new Date();
    const m = d.getHours() * 60 + d.getMinutes();
    if (a === b) return false;
    return a < b ? (m >= a && m < b) : (m >= a || m < b);
  } catch (e) { return false; }
}
function memoPopup(text) {
  if (_dsQuietNow()) return;
  toast(text);
}
let _memoKey = null;
function loadMemoNotice() {
  fetch("/bottleneck_data.json?t=" + Date.now(), {cache: "no-store"})
    .then(r => r.ok ? r.json() : null).then(d => {
      const memo = (d && Array.isArray(d.memo)) ? d.memo : [];
      if (!memo.length) return;
      const last = memo[memo.length - 1];
      const key = [last.time || "", last.who || "", String(last.text || "").slice(0, 60)].join("|");
      if (_memoKey === null) { _memoKey = key; return; }
      if (key !== _memoKey) {
        _memoKey = key;
        memoPopup("소통메모 · " + (last.who || "누군가") + ": " + String(last.text || "").slice(0, 70));
      }
    }).catch(() => {});
}

/* ---------------- 탭 ---------------- */
function renderPane(name) {
  dirty[name] = false;
  if (name === "home") renderHome();
  else if (name === "tasks") renderTasks();
  else if (name === "agents") renderAgentsPane();
  else if (name === "log") renderLog();
  else if (name === "system") renderSystem();
  else if (name === "chat") renderChat();
  else if (name === "notices") renderNotices();
  else if (name === "research") renderResearch();
  else if (name === "ledger") { if (window.__ledgerRender) window.__ledgerRender(); }
}
/* 2026-12-14 지우님: 탭 9개 → 5개. 여러 화면을 한 탭 안 세그먼트로 묶는다.
   장기 복리 구조: 소통(대화→공지→이해→조치→조사기록)이 한 줄로 이어지고, 기록이 쌓인다. */
const TABGROUPS = {
  tasks:  { subs: ["tasks", "ledger", "debates"], labels: { tasks: "작업 보드", ledger: "통합 장부", debates: "내 결정함" }, badge: { debates: "n-debates" } },
  comm:   { subs: ["chat", "notices", "research"], labels: { chat: "대화", notices: "공지·확인", research: "조사기록" } },
  system: { subs: ["system", "log"], labels: { system: "시스템", log: "작업기록" } }
};
const SUBOF = {};   // sub → group
Object.keys(TABGROUPS).forEach(g => TABGROUPS[g].subs.forEach(s => { SUBOF[s] = g; }));
const lastSub = { tasks: "tasks", comm: "chat", system: "system" };

function groupOf(name) { return SUBOF[name] || (TABGROUPS[name] ? name : null); }

function paintTabs(group) {
  document.querySelectorAll("#tabs .tab").forEach(b => {
    const on = b.dataset.tab === group;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
}

function paintSubnav(group, sub) {
  const bar = $("subnav");
  if (!bar) return;
  if (!group || !TABGROUPS[group]) { bar.hidden = true; bar.innerHTML = ""; return; }
  const g = TABGROUPS[group];
  bar.hidden = false;
  const badge = g.badge || {};
  bar.innerHTML = g.subs.map(s => {
    const b = badge[s] ? `<span class="n" id="${badge[s]}"></span>` : "";
    return `<button type="button" class="seg${s === sub ? " on" : ""}" data-sub="${s}">${esc(g.labels[s] || s)}${b}</button>`;
  }).join("");
}

function activate(name, explicitSub) {
  const group = groupOf(name);
  if (group) {
    const sub = (explicitSub || name !== group) ? name : (lastSub[group] || TABGROUPS[group].subs[0]);
    lastSub[group] = sub;
    current = sub;
    paintTabs(group);
    paintSubnav(group, sub);
    document.querySelectorAll(".pane").forEach(p => p.classList.toggle("on", p.id === "pane-" + sub));
    if (location.hash !== "#" + sub) history.replaceState(null, "", "#" + sub);
    if (dirty[sub]) renderPane(sub);
    if (group === "comm") { try { loadNotices(); } catch (e) {} }
    window.scrollTo(0, 0);
    return;
  }
  if (!["home", "agents"].includes(name)) name = "home";
  current = name;
  paintTabs(name);
  paintSubnav(null, null);
  document.querySelectorAll(".pane").forEach(p => p.classList.toggle("on", p.id === "pane-" + name));
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  if (dirty[name]) renderPane(name);
  window.scrollTo(0, 0);
}

$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest(".tab");
  if (b) activate(b.dataset.tab);
});
document.addEventListener("click", (e) => {
  const s = e.target.closest(".seg[data-sub]");
  if (s) { activate(s.dataset.sub, true); return; }
});
document.addEventListener("click", (e) => {
  const g = e.target.closest("[data-goto]");
  if (g) activate(g.dataset.goto, true);
});

/* ---------------- 공통 유틸 ---------------- */
const staleNotes = {};
function renderStale() {
  const el = $("clk-err");
  const msgs = Object.values(staleNotes).filter(Boolean);
  lastErr = msgs.join(" · ");
  if (!lastErr) { el.style.display = "none"; return; }
  el.style.display = "";
  el.textContent = lastErr;
}
function markStale(msg) { staleNotes.main = msg || ""; renderStale(); }
function noteStale(key, msg) { staleNotes[key] = msg || ""; renderStale(); }
function oldValueText(at) { return at ? `이전 값 ${ago(at)}` : "이전 값 없음"; }
function stampScreen() {
  screenAt = Date.now();
  $("clk-screen").textContent = hhmmss(screenAt);
}
function stampData() {
  const bm = S.backlog?.summary?.measured_at || S.backlog?.measured_at;
  $("clk-data").textContent = bm ? `${hhmmss(bm)} (${ago(bm)})` : "—";
  const om = S.collab?.measured?.ops_at || S.collab?.ops?.measured_at;
  $("clk-ops").textContent = om ? `${hhmmss(om)} (${ago(om)})` : "—";
  const br = (S.collab && S.collab.bridge) || null;
  const el = $("clk-bridge");
  if (el) {
    el.textContent = br ? (br.ok ? "정상 " + br.ms + "ms" : "응답 없음") : "—";
    el.style.color = br ? (br.ok ? "var(--ok)" : "var(--err)") : "";
  }
  const bh = S.bh || null;
  const elo = $("clk-outage");
  if (elo) {
    const lo = (bh && bh.last_outage) || null;
    if (lo && lo.last_down) {
      const t = String(lo.last_down).slice(5, 16).replace("T", " ");
      elo.textContent = t + (lo.today_outages ? " · 오늘 " + lo.today_outages + "회" : "");
      elo.title = "마지막 끊김 " + lo.last_down + (lo.last_recovered ? " · 복구 " + lo.last_recovered : "");
    } else {
      elo.textContent = "—";
    }
  }
  const elh = $("clk-healthz");
  if (elh) {
    const b = bh && bh.bridge ? bh.bridge : null;
    if (b) {
      elh.textContent = b.ok ? "정상 " + (b.healthz_ms ?? "-") + "ms" : "이상";
      elh.style.color = b.ok ? "var(--ok)" : "var(--err)";
      elh.title = b.ok ? "다리 속살 정상 (" + (bh.source || "") + " 경유)" : "다리 속살 확인 실패";
    } else {
      elh.textContent = bh ? (bh.ok ? "정상" : "확인 불가") : "—";
      elh.style.color = bh ? (bh.ok ? "var(--ok)" : "var(--err)") : "";
    }
  }
}
function refresh() {
  // 필요한 영역만 다시 그립니다: 화면에 보이는 탭만 갱신하고 나머지는 dirty 로 남겨 둡니다.
  stampScreen();
  stampData();
  if (dirty[current]) renderPane(current);
}

/* ---------------- 데이터 로드 ---------------- */

/* 2026-12-15: 느린 조회 하나가 쌓여 화면 갱신 전체를 막지 않게 시간 제한과 중복 방지를 둔다. */
const _inflight = {};
/* 먹통 수리: 자료가 안 바뀌면 다시 그리지 않는다. 시각·부하처럼 늘 바뀌는 값은 빼고 비교한다. */
const _dataSig = {};
function dataChanged(key, d) {
  try {
    const c = Object.assign({}, d);
    delete c.ts; delete c.age_s; delete c.read_at; delete c.measured_at;
    delete c.system; delete c.refreshing; delete c.events_ms; delete c.events_at;
    const sig = JSON.stringify(c);
    if (_dataSig[key] === sig) return false;
    _dataSig[key] = sig; return true;
  } catch (e) { return true; }
}
async function fetchJsonOnce(key, url, ms) {
  if (_inflight[key]) return null;
  _inflight[key] = true;
  try {
    const r = await fetch(url, {cache: "no-store", signal: AbortSignal.timeout(ms || 8000)});
    return await r.json();
  } finally { _inflight[key] = false; }
}
async function loadBacklog(force) {
  try {
    const d = await fetchJsonOnce("backlog", "/api/backlog?compact=1" + (force ? "&refresh=1" : ""), 10000);
    if (!d) return;
    if (d.ok === false) { markStale("작업 데이터 오류: " + (d.error || "")); return; }
    if (S.backlog && !dataChanged("backlog", d)) { S.backlog.system = d.system; renderLoadBar(); markStale(""); if (d.loading) setTimeout(() => loadBacklog(false), 3000); return; }
    S.backlog = d; try { localStorage.setItem("hermes_collab_backlog_cache_v1", JSON.stringify(d)); } catch(e){}
    dirty.home = dirty.tasks = dirty.agents = dirty.log = true;
    renderLoadBar();
    markStale("");
    if (d.loading) setTimeout(() => loadBacklog(false), 3000);
    refresh();
  } catch (e) {
    markStale("작업 데이터 연결 실패 (이전 값 유지)");
  }
}
async function loadWorker() {
  try {
    const d = await fetchJsonOnce("worker", "/api/worker-status", 6000);
    if (!d) return;
    if (d.ok === false) throw new Error(d.error || "조회 실패");
    if (S.worker && !dataChanged("worker", d)) { S._workerAt = Date.now(); noteStale("worker", ""); return; }
    S.worker = d; S._workerAt = Date.now(); noteStale("worker", "");
    dirty.home = dirty.agents = true;
    refresh();
  } catch (e) { noteStale("worker", `일꾼 상태 조회 실패 · ${oldValueText(S._workerAt)}`); }
}
async function loadStatus() {
  try {
    const d = await fetchJsonOnce("status", "/api/collab-status", 8000);
    if (!d) return;
    if (S.collab && !dataChanged("status", d)) { if (!S.worker) loadWorker(); else if (Date.now() - (S._w || 0) > 4500) { S._w = Date.now(); loadWorker(); } return; }
    S.collab = d;
    dirty.home = dirty.log = dirty.system = true;
    // 일꾼별 최근 한 일이 티켓을 끝내면 5초 안에 보이도록 상태도 5초마다 받는다(261212-64).
    if (!S.worker) loadWorker(); else if (Date.now() - (S._w || 0) > 4500) { S._w = Date.now(); loadWorker(); }
    refresh();
  } catch (e) {
    markStale("상태 연결 실패 (이전 값 유지)");
  }
}
async function loadBridgeHealth() {
  try {
    const r = await fetch("/api/bridge-health", {cache:"no-store"});
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "조회 실패");
    S.bh = d; S._bhAt = Date.now(); noteStale("bridge", d.ok === false ? `다리 상태 이상 · ${oldValueText(S._bhAt)}` : "");
    dirty.system = true;
    stampData();
  } catch (e) { noteStale("bridge", `다리 상태 조회 실패 · ${oldValueText(S._bhAt)}`); stampData(); }
}
function refreshAll(force) { loadBacklog(force); loadStatus(); }
/* AP097: 서버 부하 한 줄 — /api/backlog.system(서버 실측 5초 샘플)을 그대로 씁니다. */
function lbGb(mb) { return mb == null ? "–" : (mb / 1024).toFixed(1); }
function lbSet(id, txt, level) {
  const el = $(id); if (!el) return;
  const b = el.querySelector("b"); if (b) b.textContent = txt;
  el.classList.toggle("warn", level === "warn");
  el.classList.toggle("err", level === "err");
}
function lbBar(id, pct) {
  const el = $(id); if (!el) return;
  const b = el.querySelector(".bar > i");
  if (b) b.style.width = Math.max(0, Math.min(100, Number(pct) || 0)) + "%";
}
function renderLoadBar() {
  const s = (S.backlog && S.backlog.system) || {};
  const cores = s.cpu_count || 0;
  lbSet("lb-item-load", s.load1 != null ? Number(s.load1).toFixed(2) : "–",
    s.load1 == null ? "" : (cores && s.load1 >= cores * 3 ? "err" : (cores && s.load1 >= cores * 1.5 ? "warn" : "")));
  lbSet("lb-item-cpu", s.cpu_pct != null ? "사용 " + Math.round(s.cpu_pct) + "% · 남음 " + Math.round(100 - s.cpu_pct) + "%" : "–",
    s.cpu_pct == null ? "" : (s.cpu_pct >= 90 ? "err" : (s.cpu_pct >= 75 ? "warn" : "")));
  lbSet("lb-item-ram", s.mem_total_mb ? "사용 " + lbGb(s.mem_used_mb) + "GB · 남음 " + lbGb(s.mem_total_mb - s.mem_used_mb) + "GB" : "–",
    s.mem_used_pct == null ? "" : (s.mem_used_pct >= 92 ? "err" : (s.mem_used_pct >= 85 ? "warn" : "")));
  lbSet("lb-item-disk", s.disk_used_pct != null ? Math.round(s.disk_used_pct) + "%" : "–",
    s.disk_used_pct == null ? "" : (s.disk_used_pct >= 92 ? "err" : (s.disk_used_pct >= 85 ? "warn" : "")));
  lbSet("lb-item-nas", s.nas_10tb_used_pct != null ? Math.round(s.nas_10tb_used_pct) + "%" : "–",
    s.nas_10tb_used_pct == null ? "" : (s.nas_10tb_used_pct >= 92 ? "err" : (s.nas_10tb_used_pct >= 85 ? "warn" : "")));
  lbBar("lb-item-load", (cores && s.load1 != null) ? (s.load1 / cores * 100) : 0);
  lbBar("lb-item-cpu", s.cpu_pct);
  lbBar("lb-item-ram", s.mem_used_pct);
  lbBar("lb-item-disk", s.disk_used_pct);
  lbBar("lb-item-nas", s.nas_10tb_used_pct);
  const bar = $("loadbar");
  if (bar) bar.title = (s.ts ? "N100 서버 실측 " + String(s.ts).replace("T", " ").slice(0, 19) + " · " : "") + "5초마다 새로 잽니다";
}
// 261212-58: 서버는 완료 10건만 보낸다. 전체가 필요한 화면(완료 필터·작업기록)은 ?all=1 을 한 번만 받는다.
let _doneFullAsked = false;
function ensureFullDone() {
  if (_doneFullAsked) return;
  if (!(S.backlog && S.backlog.done_truncated)) return;
  _doneFullAsked = true;
  fetch("/api/backlog?all=1", {cache: "no-store"}).then(r => r.json()).then(d => {
    if (!d || !d.columns) return;
    S.backlog = d;
    dirty.home = dirty.tasks = dirty.agents = dirty.log = true;
    refresh();
  }).catch(() => { _doneFullAsked = false; });
}

/* ---------------- 집계 ---------------- */
function cols() { return (S.backlog && S.backlog.columns) || []; }
function itemsOf(key) {
  const c = cols().find(c => c.key === key);
  let arr = (c && c.items) || [];
  // 261215-51: 대기 칸은 막힘 이유 칩으로 거를 수 있다.
  if (key === "대기" && S.boardFilter && S.boardFilter.block) {
    const f = S.boardFilter.block;
    arr = arr.filter(t => Array.isArray(t.block_kinds) && t.block_kinds.indexOf(f) >= 0);
  }
  return arr;
}
function allItems() { return cols().reduce((a, c) => a.concat(c.items || []), []); }
function summary() { return (S.backlog && S.backlog.summary) || {}; }
function agentsList() { return (S.backlog && S.backlog.agents) || []; }
function workersList() { return (S.worker && S.worker.workers) || []; }

function agentStat(who) {
  const done = itemsOf("완료");
  const mine = done.filter(t => (t.claimed_by || "") === who);
  if (!mine.length) return {n24:null, avg:null};
  const now = Date.now();
  let n24 = 0, timed = 0, sum = 0;
  mine.forEach(t => {
    const rep = t.reported_at ? Date.parse(t.reported_at) : NaN;
    if (!isNaN(rep)) {
      if (now - rep < 864e5) n24++;
      const c = t.claimed_at ? Date.parse(t.claimed_at) : NaN;
      if (!isNaN(c) && rep > c) { sum += rep - c; timed++; }
    }
  });
  return {n24, avg: timed ? Math.round(sum / timed / 60000) : null};
}

function lastEventOf(who) {
  const msgs = (CH.data && CH.data.messages) || [];
  for (let i = msgs.length - 1; i >= 0; i--) {
    if (String(msgs[i].source || "").toLowerCase() === who) return msgs[i];
  }
  return null;
}
function heldQuotaOf(who) {
  return allItems().find(t => (t.lifecycle === "보류" || t.status === "보류")
    && String(t.owner || t.claimed_by || "").toLowerCase() === who
    && /한도|RESOURCE_EXHAUSTED|quota/i.test(String(t.fail_reason || t.title || "")));
}
function isWorkingState(state) {
  return /^(작업 중|검증 중|조율 중|검토 중|조사 중)$/.test(String(state || ""));
}
let _reviewers = {}, _reviewersAt = 0;
function ensureReviewers() {
  const now = Date.now();
  if (now - _reviewersAt < 60000) return;
  _reviewersAt = now;
  fetch("/api/debates", {cache: "no-store"}).then(r => r.json()).then(d => {
    const m = {};
    (d.items || []).forEach(it => {
      if (it.status && it.status !== "대기") return;
      const f = it.flow || {};
      ["dev", "coord"].forEach(k => {
        const e = f[k] || {};
        const assignedMs = Number(e.assigned_at || 0) * 1000;
        if (assignedMs && Date.now() - assignedMs > 2 * 3600 * 1000) return;
        if (e.reviewer && !e.verdict && !e.reviewed_at && !String(e.opinion || "").trim())
          m[e.reviewer] = (m[e.reviewer] || 0) + 1;
      });
    });
    _reviewers = m;
    dirty.home = dirty.agents = true;
    refresh();
  }).catch(() => {});
}
function agentState(who) {
  ensureReviewers();
  const person = ROSTER_BY_ID[who] || {};
  // 같은 사람을 다른 이름으로 남긴 기록을 모은다 (cue=큐잉 등).
  const alias = who === "cue" ? "queing" : (who === "queing" ? "cue" : (who === "queuing_3" ? "queing_3" : (who === "queing_3" ? "queuing_3" : who)));
  const w = workersList().find(x => (x.worker || "") === who || (x.worker || "") === alias) || null;
  const a = agentsList().find(x => (x.who || "") === who || (x.who || "") === alias) || {};
  const ev = lastEventOf(who) || lastEventOf(alias);
  const active = Array.isArray(a.active) ? a.active : [];
  // 헤르메스 두 자리는 진행중 폴더를 함께 쓰므로 자기 상태의 일감만 본다.
  const held = who === "hermes_2" ? !!(w && w.ticket) : active.length > 0;
  const lifecycle = active.length ? String(active[0].lifecycle || "") : "";
  const candidates = [w && w.last_activity_at, a.last_activity, ev && ev.ts,
    a.recent_done_at, w && w.recent_done_at]
    .map(v => Date.parse(v || "")).filter(v => !isNaN(v));
  const lastMs = candidates.length ? Math.max(...candidates) : null;
  const mins = lastMs == null ? null : Math.max(0, Math.round((Date.now() - lastMs) / 60000));
  const rawStatus = String((w && (w.file_status || w.status)) || "").toLowerCase();
  const statusWorking = rawStatus === "working" && !!(w && w.fresh);
  // 261216-292 의 quiet(본인 알림 180분 넘게 없음 + 티켓 보유) = 죽은 담당자 → 끊김으로 보인다.
  const quietDead = rawStatus === "quiet" && !!(w && w.ticket);
  const reviewN = Math.max(Number(a.review_pending || 0), Number((w && w.review_pending) || 0),
    _reviewers[who] || 0, _reviewers[alias] || 0);
  const activeTitle = active.length ? String(active[0].title || "") : "";
  const investigating = /조사|검수|확인|점검|감사|정찰|검토/.test(activeTitle);
  const fileWaitN = itemsOf("대기").filter(t =>
    String(t.owner || t.claimed_by || "").toLowerCase() === who
    && /파일|겹침|잠금|순서/.test(String(t.title || "") + " " + String(t.fail_reason || ""))).length;
  const quota = !!heldQuotaOf(who) || ["limit_waiting", "near_limit", "human"].includes(rawStatus);
  let state;
  if (held && mins != null && mins > 30) {
    state = "기록 끊김";
  } else if (held || (mins != null && mins <= 20) || statusWorking) {
    if (lifecycle === "자동검증" || lifecycle === "완료보고") state = "검증 중";
    else if (held && investigating) state = "조사 중";
    else if (!held && reviewN) state = "검토 중";
    else if (!held && (who === "hermes" || who === "hermes_2" || who === "queing" || who === "queing_2")) state = "조사 중";
    else if (person.coord && !held) state = "조율 중";
    else state = "작업 중";
  } else if (reviewN) {
    state = "검토 중";
  } else if (quota) {
    state = "한도 대기";
  } else if (fileWaitN) {
    state = "파일 겹침 대기";
  } else if ((mins != null && mins <= 60) || (mins == null && (rawStatus === "idle" || rawStatus === "quiet"))) {
    state = "대기 중";
  } else if (mins != null || ["human", "dormant"].includes(rawStatus)) {
    state = "쉬는 중";
  } else {
    state = "미확인";
  }
  // 서버가 상태 파일·진행중 폴더·팀 알림을 이미 합쳐 판정한 값이 있으면 그것을 먼저 믿는다.
  // (화면이 따로 계산하면 일하는 사람을 '쉬는 중'으로, 한도 초과를 '휴면'으로 잘못 덮어썼다)
  const srvState = String((w && (w.state_kr || w.state)) || "").trim();
  if (srvState && (w.fresh || ["human", "limit_waiting", "near_limit"].includes(rawStatus))) {
    state = srvState;
  }
  if (quietDead) state = "기록 끊김";
  // 261219-COLLAB1: 휴먼·한도 상태는 최근 활동·서버 판정보다 먼저 보여 준다(빈손·작업 중으로 덮지 않음).
  if (["human", "limit_waiting", "near_limit"].includes(rawStatus)) state = "휴먼 처리";
  // 261216-304: 제미나이 에이전트는 5시간 제한이라 휴먼 처리로 표시하지 않는다.
  if (who === "gemini_agent" && state === "휴먼 처리") state = "한도 대기";
  const worker = Object.assign({}, w || {worker: who}, {
    activity_badge: state,
    last_activity_at: lastMs == null ? ((w && w.last_activity_at) || "") : new Date(lastMs).toISOString()
  });
  return {
    state,
    tone: isWorkingState(state) ? "run" : (["쉬는 중", "한도 대기", "기록 끊김", "파일 겹침 대기", "휴먼 처리"].includes(state) ? "warn" : ""),
    conn: (held || reviewN || (mins != null && mins <= 60) || statusWorking) ? "정상" : "미확인",
    evidence: (a.evidence && a.evidence.length) ? a.evidence
      : ((w && w.evidence && w.evidence.length) ? w.evidence
        : (reviewN ? ["제안 검토 " + reviewN + "건"] : [])),
    worker,
    agent: a,
    held,
    reviewN,
    fileWaitN,
    lastActivityMins: mins
  };
}
function rosterCounts() {
  const states = ROSTER_DEF.map(p => agentState(p.id).state);
  // 261214 회차: 휴면은 '등록' 분모에서 빠지므로 분자도 활성만 따로 센다.
  const activeStates = ROSTER_DEF.filter(p => p.team !== "휴면").map(p => agentState(p.id).state);
  const dormantStates = ROSTER_DEF.filter(p => p.team === "휴면").map(p => agentState(p.id).state);
  return {
    registered: ROSTER_DEF.filter(p => p.team !== "휴면").length,
    activeWorking: activeStates.filter(isWorkingState).length,
    activeWaiting: activeStates.filter(s => s === "대기 중").length,
    activeResting: activeStates.filter(s => s === "쉬는 중").length,
    activeHuman: activeStates.filter(s => s === "휴먼 처리").length,
    dormantHuman: dormantStates.filter(s => s === "휴먼 처리").length,
    workers: WORKERS.length,
    coord: COORD.length,
    working: states.filter(isWorkingState).length,
    verifying: states.filter(s => s === "검증 중").length,
    reviewing: states.filter(s => s === "검토 중").length,
    investigating: states.filter(s => s === "조사 중").length,
    stale: states.filter(s => s === "기록 끊김").length,
    quota: states.filter(s => s === "한도 대기").length,
    fileWait: states.filter(s => s === "파일 겹침 대기").length,
    waiting: states.filter(s => s === "대기 중").length,
    resting: states.filter(s => s === "쉬는 중").length,
    human: states.filter(s => s === "휴먼 처리").length,
    unknown: states.filter(s => s === "미확인").length
  };
}
function StIsIdle(st) { return /대기|조율/.test(String(st || "")); }
// 상태 배지는 작업 중·대기 중·쉬는 중 한 기준을 쓴다.
function stateKr(s){ return s === "휴먼 처리" ? "휴먼(한도)" : s; }
function badgeHtml(w, st) {
  const lbl = stateKr((st && st.state) || (w && w.state_kr) || "");
  if (!lbl) return "";
  const tone = (st && st.tone) || (isWorkingState(lbl) ? "run" : (["쉬는 중", "한도 대기", "기록 끊김", "파일 겹침 대기", "휴먼 처리"].includes(lbl) ? "warn" : ""));
  return `<span class="abdg st ${tone}">${esc(lbl)}</span>`;
}
function lastAct(a, w) {
  if (w && w.last_activity_kr) return w.last_activity_kr;
  return (a && a.last_activity_kr) || "기록 없음";
}
function lastActAgo(a, w) {
  const iso = (w && w.last_activity_at) || (a && a.last_activity) || "";
  return iso ? ago(iso) : "";
}
function todayDoneOf(a, w) {
  // 헤르메스 두 자리는 이번 주기 자리별 값, 나머지는 오늘 완료 보고 건수.
  if (w && w.slot_done != null && (w.worker === "hermes" || w.worker === "hermes_2")) return w.slot_done;
  if (a && a.today_done != null) return a.today_done;
  return a ? (a.done || 0) : 0;
}

/* ---------------- 261213-16 오늘 작업 필터 ---------------- */
function isTodayIso(iso) {
  if (!iso) return false;
  const d = new Date(iso);
  if (isNaN(d)) return false;
  const n = new Date();
  return d.getFullYear() === n.getFullYear() && d.getMonth() === n.getMonth() && d.getDate() === n.getDate();
}
// 오늘 접수(created)했거나 오늘 끝난(reported_at/verified_at) 작업
function isTodayItem(x) {
  return isTodayIso(x.created) || isTodayIso(x.reported_at) || isTodayIso(x.verified_at);
}

/* ---------------- 261212-160 도우미 ---------------- */
function waitMin(t) {
  const iso = (t && (t.updated_iso || t.created)) || "";
  const ms = Date.parse(iso);
  if (isNaN(ms)) return 0;
  return Math.max(0, Math.round((Date.now() - ms) / 60000));
}
/* 261215-51: 막힘 이유를 다섯 갈래로 나눠 건수 칩으로 보여준다. 칩을 누르면 그 이유만 거른다. */
var BLOCK_KINDS = [
  {key:"결정필요", label:"결정 필요", act:"결정함으로 보내기"},
  {key:"담당쉬는중", label:"담당 쉬는 중", act:"다른 담당에게 넘기기"},
  {key:"파일겹침", label:"파일 겹침", act:"순서 정해 이어주기"},
  {key:"증거부족", label:"증거 부족", act:"증거 보완 요청"},
  {key:"다시시작", label:"재개 기다림", act:"지금 시작하기"},
  {key:"이어서대기", label:"앞 일 끝나면 이어서", act:""}
];
function bfActOf(k){ const x = BLOCK_KINDS.find(y => y.key === k); return x ? x.act : k; }
function blockFilterKey(){ return (S.boardFilter && S.boardFilter.block) || ""; }
function setBlockFilter(k){ S.boardFilter = S.boardFilter || {}; S.boardFilter.block = (S.boardFilter.block === k ? "" : k); if (typeof renderTasks === "function") renderTasks(); if (typeof renderHome === "function") renderHome(); renderBlockedLine(); }
function renderBlockedLine() {
  const el = $("blocked-line"); if (!el) return;
  // 한 티켓은 가장 먼저 풀어야 할 이유 하나로만 센다. 합계가 대기 건수와 맞아야 한다.
  const order = ["결정필요","담당쉬는중","파일겹침","증거부족","다시시작","이어서대기"];
  const bl = {}; order.forEach(k => bl[k] = 0);
  let nb = 0, waiting = 0;
  allItems().forEach(t => {
    if (t.lifecycle !== "대기") return;
    waiting++;
    const ks = Array.isArray(t.block_kinds) ? t.block_kinds : [];
    const primary = order.find(k => ks.includes(k));
    if (primary) bl[primary]++; else nb++;
  });
  const active = blockFilterKey();
  const chips = BLOCK_KINDS.map(function(k){
    const n = bl[k.key] || 0;
    const on = (active === k.key);
    const cls = "bkchip" + (on ? " on" : "") + (n ? "" : " zero");
    return '<button type="button" class="' + cls + '" data-bk="' + k.key + '">' + esc(k.label) + ' <b>' + n + '</b></button>';
  }).join("");
  const nbChip = nb ? ('<span class="bkchip nobasis" title="막힌 이유 없이 차례를 기다리는 대기">단순 기다림 <b>' + nb + '</b></span>') : "";
  const totalBlocked = order.reduce(function(a,k){ return a + (bl[k]||0); }, 0);
  /* 261222-QA-b9349c: 같은 "대기 N건" 라벨이 두 숫자(막힌 대기 부분집합·전체 대기)로 읽혀 숫자불일치로 오탐됐다. 라벨을 갈라 한 숫자만 남긴다. */
  const head = totalBlocked ? "막힌 이유: 막힌 티켓 " + totalBlocked + "건 (전체 대기 " + waiting + "건) 이유별" : "막힌 이유: 지금 막힌 건 없어요";
  const counts = rosterCounts();
  const tail = '일하는 ' + counts.activeWorking + '명 · 대기자 ' + counts.activeWaiting + '명 · 쉬는 ' + counts.activeResting + '명';
  el.className = "blockedline" + (totalBlocked ? " warn" : "");
  el.innerHTML = '<span class="bkhead">' + esc(head) + '</span><span class="bkchips">' + chips + nbChip + '</span><span class="sub">' + tail + '</span>';
  el.querySelectorAll("[data-bk]").forEach(function(btn){
    btn.addEventListener("click", function(){ setBlockFilter(btn.getAttribute("data-bk")); });
  });
}
/* ---------------- 261212-205: 한눈에 (지우님이 묻지 않아도 다 보이게) ---------------- */
function minsSince(iso) {
  const t = Date.parse(iso || "");
  if (isNaN(t)) return null;
  return Math.max(0, Math.round((Date.now() - t) / 60000));
}
async function blockFixClick(btn) {
  const tid = btn.getAttribute("data-bf") || "";
  const kind = btn.getAttribute("data-bfkind") || "";
  if (!tid || !kind) return;
  const row = btn.closest("[data-bfrow]") || btn.closest(".tr");
  btn.disabled = true;
  const oldTxt = btn.textContent;
  btn.textContent = "처리 중…";
  try {
    const r = await fetch("/api/block-fix", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: tid, kind: kind})});
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "바로 풀지 못했어요");
    if (row) {
      const note = document.createElement("span");
      note.className = "bfnote ok";
      note.textContent = d.message || ("[" + tid + "] " + kind + " 처리함");
      row.querySelectorAll(".bfnote").forEach(x => x.remove());
      row.appendChild(note);
      row.querySelectorAll("button[data-bf]").forEach(b => { b.disabled = true; b.style.display = "none"; });
    }
    toast(d.message || ("[" + tid + "] " + kind + " 처리했어요"));
    if (typeof loadBacklog === "function") loadBacklog(false);
    if (typeof loadBacklog === "function") setTimeout(() => loadBacklog(true), 800);
  } catch (err) {
    btn.disabled = false; btn.textContent = oldTxt;
    if (row) {
      const note = document.createElement("span");
      note.className = "bfnote err";
      note.textContent = err.message || "실패했어요";
      row.appendChild(note);
    }
    toast("바로 풀지 못했어요. " + (err.message || err));
  }
}
function blockedOf(who) {
  return allItems().filter(t => (t.lifecycle === "보류" || t.lifecycle === "실패")
      && String(t.claimed_by || t.owner || "").toLowerCase() === who)
    .map(t => ({id: t.display_id || t.id || "", title: cleanTitle(t.title || "", t.display_id || t.id || "")}));
}
function renderGlance() {
  const el = $("gl-list");
  if (!el) return;
  if (!agentsList().length && !workersList().length) {
    el.innerHTML = '<div class="empty">에이전트 현황을 아직 받지 못했습니다.</div>';
    return;
  }
  let busyN = 0, doneN = 0, blockedN = 0;
  // 홈도 식구별로 묶는다 (뮤즈 맨 위). 에이전트 탭과 같은 순서.
  const rows = [];
  for (const [fam, members] of Object.entries(TEAMS)) {
    const famWorking = members.filter(who => isWorkingState(agentState(who).state)).length;
    const famHuman = members.filter(who => agentState(who).state === "휴먼 처리").length;
    const famRows = members.map(who => {
    const fallback = (ROSTER.find(([w]) => w === who) || [who, who])[1];
    const st = agentState(who);
    const a = agentsList().find(x => x.who === who) || {};
    const on = isWorkingState(st.state);
    if (on) busyN++;
    const liveDoing = (S.backlog && Array.isArray(S.backlog.tickets) ? S.backlog.tickets : []).find(t => t.folder === "진행중" && (t.owner === who || t.worker === who));
    const act = who === "hermes_2" ? null : (liveDoing || (a.active || [])[0]);
    const wTicket = (st.worker && st.worker.ticket) || "";
    let now;
    if (act && act.id) now = `<span class="id">${esc(act.id)}</span> ${esc(cleanTitle(act.title || "", act.id))}`;
    else if (wTicket) {
      const tk = allItems().find(x => (x.id || "") === wTicket || (x.display_id || "") === wTicket);
      now = `<span class="id">${esc(wTicket)}</span>${tk ? " " + esc(cleanTitle(tk.title || "", wTicket)) : ""}`;
    }
    else if (st.state === "휴먼 처리") now = esc("휴먼(한도) · 사람이 처리 중");
    else if (st.reviewN) now = esc("제안 검토 " + st.reviewN + "건 맡는 중");
    else if (on && st.evidence && st.evidence.length) now = esc(st.evidence.join(" · "));
    else now = esc(stateKr(st.state));
    const since = act && act.since ? minsSince(act.since) : null;
    const doneR = (recentWork(who, 1) || [])[0];
    const doneMin = doneR ? minsSince(doneR.at) : null;
    if (doneMin != null && doneMin <= 60) doneN++;
    const bl = blockedOf(who);
    blockedN += bl.length;
    const badge = stateKr(st.state);
    const cls = bl.length ? "blocked" : (on ? "busy" : "rest");
    const doneTxt = doneR
      ? `<span class="lb">끝낸 일</span>${doneR.id ? `<span class="id">${esc(doneR.id)}</span>` : ""}<span class="tt" title="${esc(doneR.title || "")}">${esc(doneR.title || "")}</span><span class="tm">${esc(fmtTs(doneR.at))}</span>`
      : `<span class="lb">끝낸 일</span><span class="tt">기록 없음</span>`;
    return `<div class="glr ${cls}" data-filter="${esc(who)}">
      <div class="hg"><span style="display:inline-flex;align-items:center">${agentAvatar(who)}${esc((st.worker && st.worker.name) || a.name || fallback)}</span>${phoneTagHtml(who)}<span class="role">${esc(ROLE[who] || "")}</span><span class="mode">${esc(MODE[who] || "")}</span>
        <span class="st ${bl.length ? "err" : st.tone}">${esc(badge)}</span></div>
      <div class="now">${now}${(since != null && on) ? ` <span class="age">${since}분째</span>` : ""}</div>
      <div class="gsub">${doneTxt}</div>
      
    </div>`;
    }).join("");
    if (!famRows) continue;
    if (fam === "휴면") {
      /* 261213-164: 다섯 명을 한 칸에 작게 묶는다(카드 5장 대신 미니 줄 5개). */
      const mini = members.map(who => {
        const st2 = agentState(who);
        const on2 = isWorkingState(st2.state);
        const a2 = agentsList().find(x => x.who === who) || {};
        const live2 = (S.backlog && Array.isArray(S.backlog.tickets) ? S.backlog.tickets : []).find(t => t.folder === "진행중" && (t.owner === who || t.worker === who));
        const act2 = live2 || (a2.active || [])[0];
        const what = act2 && act2.id ? act2.id : (st2.state || "");
        return `<div class="glmini-r${on2 ? " on" : " rest"}" data-filter="${esc(who)}" title="${esc(what)}">${agentAvatar(who)}<span class="glmini-n">${esc(agentKr(who))}</span><span class="st ${st2.tone}">${esc(stateKr(st2.state))}</span></div>`;
      }).join("");
      rows.push(`<details class="glfam-dorm glfam-mini" open><summary>한도 초과 ${famWorking}/${members.length}명 작업 중${famHuman ? ` · ${famHuman}명 사람 확인 필요` : ""}</summary><div class="glmini">${mini}</div></details>`);
    } else {
      rows.push(`<div class="glfam">${esc(fam)} ${famWorking}/${members.length}명 작업 중${famHuman ? ` · ${famHuman}명 사람 확인 필요` : ""}</div>${famRows}`);
    }
  }
  $("gl-sum").textContent = `지금 일하는 사람 ${busyN}명 · 1시간 안에 끝낸 일 ${doneN}건 · 막힌 일 ${blockedN}건`;
  el.innerHTML = rows.join("");
  const note = $("gl-note");
  if (note) {
    const msgs = (CH.data && CH.data.messages) || [];
    const lastRelay = [...msgs].reverse().find(m => m.source === "coord_duty" || /동적 배정|릴레이/.test(String(m.task || "")));
    const relayTxt = lastRelay ? (" · 🔄 최근 릴레이: " + esc(plainChatText(oneLine(cleanMsgBody(lastRelay.summary || lastRelay.task || "")), 52)) + " (" + esc(fmtTs(lastRelay.ts)) + ")") : " · 🔄 총괄팀 동적 릴레이 대기 중";
    note.innerHTML = "카드를 누르면 그 사람 일만 작업관리에 모아 봅니다." + relayTxt;
  }
}
function renderGlanceChat() {
  const el = $("gl-chat");
  if (!el) return;
  const msgs = (CH.data && CH.data.messages) || [];
  const cnt = $("gl-chat-count");
  if (cnt) cnt.textContent = msgs.length
    ? `최근 ${Math.min(4, msgs.length)}개 · ${CH.data.read_at ? hhmmss(CH.data.read_at) : ""} 기준`
    : "";
  if (!msgs.length) {
    el.innerHTML = '<div class="empty">아직 오간 말이 없습니다. 에이전트가 말을 주고받으면 여기에 바로 쌓입니다.</div>';
    return;
  }
  el.innerHTML = msgs.slice(-4).reverse().map(m => {
    const _toNames = (m.to_list && m.to_list.length) ? m.to_list.map(agentKr).join(", ") : agentKr(m.to);
    const to = (m.to && m.to !== m.source) ? `<span class="arrow">→</span><span class="to">${esc(_toNames)}</span>` : "";
    const mine = m.source === "jiwoo" ? " mine" : " bot";
    return `<div class="cmsg${mine}"><div class="ch">${agentAvatar(m.source)}<span class="from">${esc(agentKr(m.source))}</span>${to}` +
      `<span class="tm">${esc(fmtTs(m.ts))}</span></div>` +
      `<div class="body">${esc(plainChatText(oneLine(cleanMsgBody(m.summary || "")), 400))}</div></div>`;
  }).join("");
}

/* ---------------- 홈 ---------------- */
function renderHome() {
  renderBlockedLine();
  const sm = summary(), t = sm.tickets || {}, ag = rosterCounts(), cp = sm.completed || {};
  const failed = (t.failed || 0), held = (t.held || 0);
  const kpi = [
    {v: t.waiting ?? 0, l:"아직 시작 전", d:"등록됐지만 아직 실행 전", tone:""},
    {v: `${ag.activeWorking ?? 0}/${ag.registered ?? 0}`, l:"일하는 사람", d:"사람 수(일 건수와 다름)", tone:(ag.working?"run":"")},
    {v: t.in_progress ?? 0, l:"하는 중인 일", d:"진행중 폴더의 티켓 수", tone:""},
    {v: t.verifying ?? 0, l:"검사 기다리는 일", d:"검증 중인 작업", tone:""},
    {v: cp.last24h ?? 0, l:"최근 24시간 다 끝낸 일", d:`누적 ${cp.total ?? 0}건 중`, tone:"ok"},
    {v: failed + held, l:"실패 · 보류", d:`실패 ${failed} · 멈춘 작업 ${held}`, tone:(failed ? "err" : (held ? "warn" : ""))}
  ];
  $("home-kpi").innerHTML = kpi.map(k =>
    `<div class="k ${k.tone}"><div class="v">${esc(k.v)}</div><div class="l">${esc(k.l)}</div><div class="d">${esc(k.d)}</div></div>`).join("");

  renderAlerts();
  renderGlance();
  renderGlanceChat();
  renderTodo();
  /* 261213-53: 홈의 15명 카드 중복 제거 — 상세는 에이전트 탭에서만 */
  renderEventsInto("home-events", 6);
  renderSystemInto("home-sys", true);
  renderStats();
}

function buildAlerts() {
  const out = [];
  const sm = summary(), t = sm.tickets || {}, cp = sm.completed || {};
  const o = (S.collab && S.collab.ops) || {};
  const m = (S.backlog && S.backlog.measure) || {};
  const bridge = (S.collab && S.collab.bridge) || {};
  const seen = (iso) => iso ? fmtTs(iso) + " (" + ago(iso) + ")" : "미기록";

  if ((t.failed || 0) > 0) out.push({lv:"err", title:`작업 실패 ${t.failed}건`,
    since:m.measured_at, cause:"실행 오류 또는 검증 실패로 실패 칸에 남은 작업입니다.",
    act:"작업관리 → 실패 항목을 열어 원인과 결과물 경로를 확인하세요."});
  if ((t.held || 0) > 0) {
    // 261212-150: 보류는 고장이 아니라 '확인 필요'. 사유 첫 줄을 티켓 본문에서 읽어 그대로 보여 준다.
    const heldItems = allItems().filter(x => x.lifecycle === "보류");
    const h0 = heldItems[0] || {};
    const hid = h0.id || h0.display_id || "";
    out.push({lv:"notice", title:`멈춘 작업 ${t.held}건 — 사유가 적힌 채 보류 중`,
      since:h0.blocked_at || h0.updated_iso || m.measured_at,
      cause:"사유 기록이 있는 작업이라 고장이 아닙니다.",
      ticketRel:h0.rel || "", ticketId:hid,
      act:"작업관리 → 보류 항목의 사유를 확인하고 필요하면 다시 배정하세요."});
  }
  if (o.failed_units != null && o.failed_units > 0) out.push({lv:"err",
    title:`서비스 실패 유닛 ${o.failed_units}개`, since:o.measured_at,
    cause:(o.failed_unit_names || []).join(", ") || "systemd 실패 유닛이 있습니다.",
    act:"시스템 → 서버에서 유닛 이름을 보고 재시작 또는 복구하세요."});
  if (o.nas_10tb_ok === 0 || o.nas_10tb_ok === false) out.push({lv:"err", title:"NAS 10TB 연결 끊김",
    since:o.measured_at, cause:"마운트가 끊기면 큐·자료실·백업이 모두 멈춥니다.",
    act:"NAS 전원·네트워크와 마운트 상태를 확인한 뒤 큐 작업을 다시 시작하세요."});
  if (o.nas_10tb_free_gb != null && o.nas_10tb_free_gb < 150) out.push({lv:"warn",
    title:`NAS 10TB 여유 ${Math.round(o.nas_10tb_free_gb)}GB`, since:o.measured_at,
    cause:"저장 공간이 150GB 미만입니다.", act:"중복·휴지통 정리 후 다시 확인하세요."});
  if (S.collab && bridge.ok === false) out.push({lv:"err", title:"게이트웨이 응답 없음",
    since:(S.collab && S.collab.ts), cause:"브리지가 응답하지 않아 에이전트 연락이 끊긴 상태입니다.",
    act:"피클 브리지 서비스(pickle-bridge)를 확인하세요."});
  if (m.stale || (m.age_s != null && m.age_s > 300)) out.push({lv:"warn",
    title:`작업 데이터 지연 ${Math.round(m.age_s || 0)}초`, since:m.built_at,
    cause:"작업 폴더를 읽은 지 5분이 넘었습니다. 화면 숫자는 마지막으로 읽은 값입니다.",
    act:"NAS 응답과 큐 워처(hermes-queue-watcher)를 확인하세요."});
  if (o.snapshot_age_s != null && o.snapshot_age_s > 600) out.push({lv:"warn",
    title:`운영 지표 지연 ${Math.round(o.snapshot_age_s / 60)}분`, since:o.measured_at,
    cause:"서버 지표가 10분 넘게 갱신되지 않았습니다.",
    act:"health-monitor 서비스와 스냅샷 갱신 주기를 확인하세요."});

  const waiting = itemsOf("대기");
  const stuck = waiting.filter(x => {
    if (x.lifecycle === "보류") return false;   // 261212-150: 보류는 따로 알린다(이중 집계 방지)
    const c = x.created ? Date.parse(x.created) : NaN;
    return !isNaN(c) && (Date.now() - c) > 30 * 60 * 1000;
  });
  if (stuck.length) {
    const stuckIds = stuck.slice(0, 3).map(x => (x.id || x.display_id) + " " + ownerKr(x.claimed_by || x.owner)).join(", ");
    out.push({lv:"notice", title:`대기 30분 초과 ${stuck.length}건 — 아직 실행 전`,
      since:stuck[0].created,
      cause:`${stuckIds}${stuck.length > 3 ? " 외 " + (stuck.length - 3) + "건" : ""}`,
      note:batchNote(stuck),
      act:"작업관리에서 담당자를 확인하고, 비어 있으면 직접 가져가세요."});
  }

  const running = itemsOf("진행중");
  const stalled = running.filter(x => {
    const u = x.updated_iso ? Date.parse(x.updated_iso) : NaN;
    return !isNaN(u) && (Date.now() - u) > 60 * 60 * 1000;
  });
  if (stalled.length) out.push({lv:"warn", title:`진행 정체 ${stalled.length}건`, since:stalled[0].updated_iso,
    cause:`마지막 갱신이 1시간 전입니다: ${stalled.slice(0, 3).map(x => x.display_id || x.id).join(", ")}`,
    act:"진행 중 티켓의 마지막 활동을 확인하고 필요하면 block 처리하세요."});

  return out;
}

/* 261212-150: 알림 등급을 '심각'(실제 고장)과 '확인 필요'(작업 흐름)로 나눠 보여 준다. */
const ALERT_LV_KR = {err:"심각", warn:"주의", notice:"확인 필요"};
const _blockReasonCache = new Map();
function alertUnesc(s) {
  return String(s || "").replace(/\\u([0-9a-fA-F]{4})/g, (_m, h) => String.fromCharCode(parseInt(h, 16)));
}
async function ticketBlockReason(rel) {
  // 보류 티켓 본문에서 마지막 '보류 — 사유' 줄만 읽는다. 실패하면 빈 문자열.
  if (!rel) return "";
  if (_blockReasonCache.has(rel)) return _blockReasonCache.get(rel);
  let out = "";
  try {
    const r = await fetch("/api/ticket?path=" + encodeURIComponent(rel), {cache:"no-store"});
    const j = await r.json();
    const body = String((j && (j.markdown || j.body)) || "");
    const hits = body.split(/\r?\n/).filter(l => /보류\s*[—–-]/.test(l));
    if (hits.length) {
      const line = hits[hits.length - 1].replace(/^[\s\-*]+/, "")
        .replace(/^\d{4}-\d{2}-\d{2}T[0-9:.+\-]+\s*/, "");
      const m = line.match(/^([^\s:]{1,24})\s*:\s*보류\s*[—–-]\s*([\s\S]*)$/);
      if (m) {
        out = alertUnesc(m[2]).trim();
        const who = m[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        out = out.replace(new RegExp("^" + who + "\\s*:\\s*"), "").trim();
      } else {
        out = alertUnesc(line.replace(/^보류\s*[—–-]\s*/, "")).trim();
      }
      if (out.length > 200) out = out.slice(0, 200).replace(/\s+\S*$/, "") + "…";
    }
  } catch (e) { out = ""; }
  _blockReasonCache.set(rel, out);
  return out;
}
function batchNote(items) {
  // 오늘 같은 시각에 몰아 등록된 작업이면, 오래 밀린 것처럼 보이는 이유를 한 줄로 알린다.
  const groups = new Map();
  items.forEach(x => {
    const c = x.created ? Date.parse(x.created) : NaN;
    if (isNaN(c)) return;
    const d = new Date(c);
    const k = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    groups.set(k, (groups.get(k) || 0) + 1);
  });
  const pairs = [...groups.entries()].filter(([, n]) => n >= 2).sort((a, b) => b[1] - a[1]);
  const n = pairs.reduce((s, [, c]) => s + c, 0);
  if (!pairs.length || n < 3) return "";
  return `오늘 ${pairs.slice(0, 3).map(([k]) => k).join("·")} 무렵 한꺼번에 등록된 작업 ${n}건이라 접수 시각이 몰려 있습니다.`;
}
async function renderAlerts() {
  const list = buildAlerts();
  const sec = $("home-alert-sec");
  if (!list.length) { sec.style.display = "none"; $("alert-list").innerHTML = ""; $("alert-count").textContent = ""; return; }
  await Promise.all(list.filter(a => a.ticketRel).map(async a => {
    const reason = await ticketBlockReason(a.ticketRel);
    if (reason) a.cause = (a.ticketId ? a.ticketId + ": " : "") + reason;
  }));
  sec.style.display = "";
  const errN = list.filter(a => a.lv === "err").length;
  const checkN = list.length - errN;
  $("alert-count").textContent = errN ? `${errN}건 심각 · ${checkN}건 확인 필요` : `심각한 고장 없음 · 확인 필요 ${checkN}건`;
  $("alert-list").innerHTML = list.map(a => `
    <div class="alert ${a.lv === "err" ? "err" : ""}">
      <div class="ah"><span class="lv">${ALERT_LV_KR[a.lv] || "주의"}</span><span>${esc(a.title)}</span></div>
      <div class="bd">발생 <b>${esc(fmtTs(a.since) || "시각 미기록")}</b> · 원인 ${esc(a.cause)}${a.note ? "<br>" + esc(a.note) : ""}<br>권장 조치 ${esc(a.act)}</div>
    </div>`).join("");
}

function todoOrder() {
  const failed = itemsOf("진행중").filter(t => t.lifecycle === "실패");
  const failedCol = cols().find(c => /실패|보류/.test(c.key));
  const failedList = (failedCol ? failedCol.items : []).concat(failed);
  const running = itemsOf("진행중");
  const verifying = allItems().filter(t => t.lifecycle === "자동검증");
  const waiting = itemsOf("대기").filter(t => t.lifecycle !== "보류" && (t.owner || "") !== "pickle");
  const blockedWait = itemsOf("대기").filter(t => (t.owner || "") === "pickle");
  const urgent = waiting.filter(t => (Number(t.priority) || 9) <= 2);
  const normal = waiting.filter(t => (Number(t.priority) || 9) > 2);
  return [
    ["실패·재작업", failedList],
    ["긴급 대기", urgent],
    ["진행 중", running],
    ["검증 대기", verifying],
    ["일반 대기", normal],
    ["순서 대기(선행 완료 후)", blockedWait]
  ];
}

const EASY_LIFE = {"자동검증":"검사 기다리는 일","최종완료":"다 끝낸 일","완료보고":"끝냈다고 보고",
  "진행":"하는 중","대기":"아직 시작 전","보류":"잠깐 멈춤","실패":"안 됨","취소":"그만둠"};
/* 261216-311: 같은 파일 보유자와 다음 순서. 백로그 스냅샷의 files_raw로 바로 계산한다. */
let _fmCache = {src: null, at: 0, val: null};
function fileTokens(t) {
  return String((t && t.files_raw) || "").split(/[,;\s]+/).map(x => x.trim()).filter(Boolean)
    .map(x => x.split("/").pop());
}
function fileMaps() {
  if (_fmCache.src === S.backlog && Date.now() - _fmCache.at < 5000) return _fmCache.val;
  const holders = {}, waits = {};
  itemsOf("진행중").forEach(t => {
    const who = t.claimed_by || t.agent || "";
    if (!who) return;
    fileTokens(t).forEach(f => { (holders[f] = holders[f] || []).push({who: who, id: t.display_id || t.id || ""}); });
  });
  const list = itemsOf("대기").filter(t => t.lifecycle !== "보류").slice().sort((a, b) =>
    (Number(a.priority) || 9) - (Number(b.priority) || 9) ||
    String(a.created || "").localeCompare(String(b.created || "")));
  list.forEach(t => fileTokens(t).forEach(f => { (waits[f] = waits[f] || []).push(t); }));
  _fmCache = {src: S.backlog, at: Date.now(), val: {holders: holders, waits: waits}};
  return _fmCache.val;
}
function shortPerson(who) {
  if (!who) return "공용";
  return (ROSTER_BY_ID[who] || {}).name || agentKr(who) || ownerKr(who);
}
function sameFileLine(t) {
  if (!t || (t.where !== "대기" && t.where !== "진행중")) return "";
  const files = fileTokens(t);
  if (!files.length) return "";
  const maps = fileMaps(), holders = maps.holders, waits = maps.waits;
  const selfWho = t.claimed_by || t.agent || "";
  const selfId = t.display_id || t.id || "";
  const bits = [];
  const held = [];
  files.forEach(f => (holders[f] || []).forEach(h => {
    if (t.where === "진행중" && h.who === selfWho) return;
    if (h.id && h.id === selfId) return;
    if (!held.some(x => x.who === h.who && x.id === h.id)) held.push({who: h.who, id: h.id, file: f});
  }));
  if (held.length) {
    bits.push("같은 파일 보유 " + held.slice(0, 3).map(h => shortPerson(h.who) + (h.id ? "(" + h.id + ")" : "")).join(", ")
      + (held.length > 3 ? " 외 " + (held.length - 3) + "명" : "") + " · " + plainChatText(held[0].file));
  }
  if (t.where === "대기") {
    let order = null;
    files.forEach(f => {
      const i = (waits[f] || []).findIndex(x => x === t || (x.rel && x.rel === t.rel));
      if (i >= 0 && (order == null || i + 1 < order)) order = i + 1;
    });
    if (order != null) bits.push("파일 순번 " + order + "번째" + (held.length ? "" : " · 지금 보유자 없음"));
  } else {
    const next = [];
    files.forEach(f => (waits[f] || []).forEach(x => {
      if (!next.some(y => (y.rel || y.id) === (x.rel || x.id))) next.push(x);
    }));
    if (next.length) {
      const n = next[0];
      bits.push("다음 순서 " + shortPerson(n.claimed_by || n.agent || n.owner) + "(" + (n.display_id || n.id || "") + ")"
        + (next.length > 1 ? " 외 " + (next.length - 1) + "건" : ""));
    }
  }
  return bits.length ? `<div class="fline">${bits.map(esc).join(" · ")}</div>` : "";
}
function ticketRow(t) {
  const life = EASY_LIFE[t.lifecycle] || t.lifecycle_kr || t.status_kr || "";
  const cls = lifeClass(t.lifecycle);
  const meta = [];
  if (t.priority_kr) meta.push("우선순위 " + t.priority_kr);
  if (t.claimed_at) meta.push(fmtTs(t.claimed_at) + " 배정");
  if (t.created) meta.push(fmtTs(t.created) + " 접수");
  if (t.age) meta.push("갱신 " + t.age);
  if (t.est) meta.push("예상 " + t.est);
  if (t.verify) meta.push("검사 예정");
  if (t.lifecycle === "대기" && waitMin(t) >= 30) meta.push("30분 넘게 기다림");
  const oldw = (t.lifecycle === "대기" && waitMin(t) >= 30) ? " oldwait" : "";
  const tagList = Array.isArray(t.tags) ? t.tags.filter(Boolean) : [];
  if (t.size) meta.push("규모 " + t.size);
  return `<div class="tr${oldw}" role="button" tabindex="0" data-rel="${esc(t.rel)}" data-q="${esc(((t.display_id || t.id || "") + " " + (t.title || "") + " " + (t.owner_kr || ownerKr(t.owner)) + " " + tagList.join(" ") + " " + (t.size || "") + " " + (t.project || "")).toLowerCase())}">
    <div class="tr-top">${t.__first ? '<span class="first">이거부터 해요</span>' : ""}<span class="tid">${esc(t.display_id || t.id || "—")}</span>
      <span class="st ${cls}">${esc(life)}</span>
      <span>${esc(t.owner_kr || ownerKr(t.owner))}</span>
      ${t.agent && t.agent !== t.owner ? `<span>· ${esc(ownerKr(t.agent))} 작업칸</span>` : ""}
      ${t.legacy_id ? `<span>· ${esc(t.legacy_id)}</span>` : ""}</div>
    <div class="ttl">${esc(plainChatText(t.title || t.file || ""))}</div>
    <div class="tmeta">${meta.map(esc).join("<span>·</span>")}</div>
    ${tagList.length ? `<div class="ttags" style="display:flex;flex-wrap:wrap;gap:4px">${tagList.slice(0,8).map(x => `<span class="st">${esc(x)}</span>`).join("")}</div>` : ""}
    ${sameFileLine(t)}
    ${(t.lifecycle === "대기" && Array.isArray(t.block_kinds) && t.block_kinds.length) ? `<div class="bfrow" data-bfrow="${esc(t.id || t.display_id || "")}">${t.block_kinds.map(k => bfActOf(k) ? `<button type="button" class="btn mini bkfix" data-bf="${esc(t.id || t.display_id || "")}" data-bfkind="${esc(k)}">${esc(bfActOf(k))}</button>` : `<span class="bfnote">${esc(t.waiting_for || "")} 완료 뒤 자동으로 이어집니다</span>`).join("")}${t.blockfix_note ? `<span class="bfnote">${esc(t.blockfix_note)}</span>` : ""}</div>` : ""}
  </div>`;
}

function renderTodo() {
  const groups = todoOrder();
  allItems().forEach(t => { if (t.__first) delete t.__first; });
  const active = [];
  const rest = [];
  groups.forEach(([name, list]) => {
    if (name === "일반 대기" || name.startsWith("순서 대기")) list.forEach(t => rest.push(t));
    else list.forEach(t => active.push(t));
  });
  // 261212-160: 가장 오래 기다린 일 하나에 '이거부터 해요' — 접힌 일반 대기까지 포함해 고른다.
  const waiters = active.concat(rest).filter(t => t.lifecycle === "대기").sort((a, b) => waitMin(b) - waitMin(a));
  if (waiters.length) waiters[0].__first = true;
  const total = active.length + rest.length;
  $("todo-count").textContent = total ? `${total}건 남음` : "없음";
  if (!total) {
    $("home-todo").innerHTML = '<div class="empty">지금 처리할 작업이 없습니다. 대기·진행 모두 비어 있습니다.</div>';
    return;
  }
  const todoCap = S.expandedTodo ? active.length : 8;
  const shownActive = active.slice(0, todoCap);
  let html = shownActive.map(ticketRow).join("");
  if (active.length > shownActive.length) {
    html += `<button type="button" class="btn ghost mini" id="more-todo" style="margin-top:6px">나머지 진행·검토 ${active.length - shownActive.length}건 더 보기</button>`;
  }
  if (rest.length) {
    html += `<details style="margin-top:6px"><summary class="empty" style="cursor:pointer;text-align:left">일반·순서 대기(부분) ${rest.length}건 펼치기 ▾</summary><div class="rows" style="margin-top:6px">${rest.map(ticketRow).join("")}</div></details>`;
  }
  $("home-todo").innerHTML = html;
  const mt = $("more-todo");
  if (mt) mt.addEventListener("click", () => { S.expandedTodo = true; renderTodo(); });
}

/* ---------------- 일꾼별 최근 한 일 (261212-64) ---------------- */
function ticketOf(e) {
  const m = String((e && (e.task || e.summary)) || "").match(/(\d{6}-\d{2}|AP\d{3}|AM\d{3}|W\d{3})/i);
  return m ? m[1].toUpperCase() : "";
}
function oneLine(v, lim) {
  const s = String(v || "").replace(/\s+/g, " ").trim();
  const n = lim || 60;
  return s.length > n ? s.slice(0, n) + "…" : s;
}
// "[261212-53] 완료: ..." / "261212-53 ..."처럼 같은 티켓 번호가 두 번 나오지 않게 다듬는다.
function cleanTitle(v, id) {
  let s = String(v || "").replace(/\s+/g, " ").trim();
  s = s.replace(/^\[[^\]]{0,40}\]\s*/, "");
  s = s.replace(/^(완료|done)\s*[:：—-]+\s*/i, "");
  if (id) s = s.replace(new RegExp("^" + id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*[:：—·-]+\\s*", "i"), "");
  if (id) s = s.replace(new RegExp("^" + id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s+(?=\\S)", "i"), "");
  s = s.replace(/^완료\s*[:：—-]+\s*/i, "");
  return oneLine(s);
}
function laneKr(v) { return LANE_KR[String(v || "").toLowerCase()] || ""; }
function recentWork(who, limit) {
  limit = limit || 3;
  const w = workersList().find(x => (x.worker || "") === who);
  if (w && Array.isArray(w.recent) && w.recent.length)
    return w.recent.slice(0, limit).map(r => ({id: r.id || "", title: cleanTitle(r.title, r.id), at: r.at || ""}));
  // 서버가 아직 recent를 안 주면 화면이 가진 알림·완료함으로 직접 모은다.
  const out = [], seen = new Set();
  ((S.collab && S.collab.events) || []).forEach(e => {
    if (String(e.source || "").toLowerCase() !== who) return;
    if (!/^(done|completed)$/i.test(String(e.status || ""))) return;
    const id = ticketOf(e), key = id || String(e.task || "").slice(0, 40);
    if (seen.has(key)) return;
    seen.add(key);
    out.push({id: id, title: cleanTitle(e.task || e.summary || "", id), at: e.ts || ""});
  });
  itemsOf("완료").forEach(t => {
    if (String(t.claimed_by || "").toLowerCase() !== who) return;
    const id = t.display_id || t.id || "", key = id || t.uid;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({id: id, title: cleanTitle(t.title || t.display_name || "", id),
              at: t.reported_at || t.updated_iso || ""});
  });
  out.sort((x, y) => String(y.at || "").localeCompare(String(x.at || "")));
  return out.slice(0, limit);
}
function recentNotices(who, limit) {
  limit = limit || 3;
  const w = workersList().find(x => (x.worker || "") === who);
  if (w && Array.isArray(w.notices) && w.notices.length)
    return w.notices.slice(0, limit).map(r => ({id: r.id || "", title: cleanTitle(r.title, r.id), at: r.at || ""}));
  return ((S.collab && S.collab.events) || [])
    .filter(e => String(e.source || "").toLowerCase() === who
                 && !/watcher check/i.test(String(e.task || "")))
    .slice(0, limit)
    .map(e => ({id: ticketOf(e), title: cleanTitle(e.task || e.summary || "", ticketOf(e)), at: e.ts || ""}));
}
function recentHtml(who, isCoord, limit) {
  let list = isCoord ? recentNotices(who, limit) : recentWork(who, limit);
  let label = isCoord ? "최근 조율 알림" : (who === "hermes_2" ? "최근 한 일 · 두 자리 함께" : "최근 한 일");
  if (!isCoord && !list.length) {
    // 끝낸 티켓 기록이 없으면(피클처럼 조율만 하는 일꾼) 최근 알림으로 보여 준다.
    list = recentNotices(who, limit);
    label = who === "pickle" ? "최근 조율 알림" : "최근 알림";
  }
  if (!list.length) return `<div class="arw"><span class="lb">${label}</span><span class="none">기록 없음</span></div>`;
  const rows = list.map(r => `<div class="ri">
        ${r.id ? `<span class="id">${esc(r.id)}</span>` : ""}
        <span class="tt">${esc(r.title || "(제목 없음)")}</span>
        <span class="tm">${esc(fmtTs(r.at))}</span></div>`).join("");
  return `<div class="arw"><span class="lb">${label}</span>${rows}</div>`;
}
function hermesLaneHtml(who, w) {
  if ((who !== "hermes" && who !== "hermes_2") || !w) return "";
  const lane = String(w.lane || "").toLowerCase(), kr = laneKr(lane);
  if (!lane) return w.ticket ? `<div class="alane">지금: ${esc(w.ticket)} (일 종류 확인 중)</div>` : "";
  const when = (w.lane_from === "최근") ? "최근 일 종류" : "지금";
  const label = kr || lane;
  return `<div class="alane">${when}: ${esc(label)}(${esc(lane)})${w.ticket ? " — " + esc(w.ticket) : ""}</div>`;
}

function agentCard(who, fallback, compact, ags) {
    const a = ags.find(x => x.who === who)
           || (who === "hermes_2" ? (ags.find(x => x.who === "hermes") || {}) : {});
    const st = agentState(who);
    // 헤르메스는 자리가 2개라 2번 카드는 자기 상태 파일에 적힌 티켓만 쓴다
    // (1번 자리와 진행중 폴더를 함께 쓰므로 1번 티켓이 2번 카드에 새면 안 된다 — 261212-66).
    const act = who === "hermes_2" ? null : ((a.active || [])[0]);
    const isCoord = !!(ROSTER_BY_ID[who] && ROSTER_BY_ID[who].coord);
    const on = isWorkingState(st.state);
    const ownTicket = (st.worker && st.worker.ticket) || "";
    const task = who === "hermes_2"
      ? (ownTicket ? esc(ownTicket) : (on ? "작업 중" : "대기 중"))
      : (act && act.id
      ? `${esc(act.id)} · ${esc(act.title || "")}`
      : (who === "hermes" ? "5초 비서 · 3분 정찰 · 투자 레이더 상시 가동 중" : (a.working_what ? esc(a.working_what) : (on ? (isCoord ? "조율 중" : "작업 중") : esc(st.state || "대기 중")))));
    const taskText = st.state === "검토 중" ? `제안 검토 ${st.reviewN || 0}건 맡는 중`
      : st.state === "파일 겹침 대기" ? `파일 겹침으로 ${st.fileWaitN || 0}건 순서 대기`
      : st.state === "기록 끊김" ? task + " · 기록 끊김"
      : task;
    const actBadge = badgeHtml(st.worker, st);
    const singleBadge = actBadge || `<span class="st ${st.tone}">${esc(st.state)}</span>`;
    const s = agentStat(who);
    const stat = compact ? "" : `<div class="astats">
        <span>완료 <b>${a.done || 0}</b></span><span>보류 <b>${a.blocked || 0}</b></span>
        <span>성공률 <b>${a.success_rate != null ? a.success_rate + "%" : "미확인"}</b></span>
        <span>24h <b>${s.n24 != null ? s.n24 + "건" : "미확인"}</b></span>
        <span>평균 <b>${s.avg != null ? s.avg + "분" : "미확인"}</b></span>
        <span>통신 <b class="${st.conn === "정상" ? "ok" : "none"}">${esc(st.conn)}</b></span>
      </div>`;
    const _lim = (st.worker && st.worker.limit_text) || "";
    const limHtml = _lim ? `<div class="alim${/쉬는 중|한도/.test(_lim) ? " warn" : ""}">한도 <b>${esc(_lim)}</b></div>` : "";
    const dotCls = isWorkingState(st.state) ? "dot-ok" : (["쉬는 중", "한도 대기", "기록 끊김"].includes(st.state) ? "dot-err" : "dot-idle");
    const selCls = (S.agentFilter || "") === who ? " sel" : "";
    return `<div class="acard ${on ? "on" : ""}${selCls}" data-filter="${esc(who)}">
      <div class="ah">${agentAvatar(who, true)}<span class="dot ${dotCls}"></span><span class="nm">${esc((st.worker && st.worker.name) || a.name || fallback)}</span>${phoneTagHtml(who)}
        <span class="role">${esc(ROLE[who] || "")}</span><span class="mode">${esc(MODE[who] || "")}</span>
        ${ORG[who] ? `<span class="org org-${esc(ORG[who])}">${esc(ORG_KR[ORG[who]] || "")}</span>` : ""}
        ${singleBadge}</div>
      <div class="atask ${on ? "" : "dim"}">${taskText}</div>
      ${hermesLaneHtml(who, st.worker)}
      ${limHtml}${limitCycleHtml(who)}
      <div class="astats"><span>활동 <b>${esc(lastActAgo(a, st.worker) || lastAct(a, st.worker))}</b></span>
        <span>오늘 <b>${todayDoneOf(a, st.worker)}건</b></span>
        ${compact ? `<span>누적 <b>${a.done || 0}</b></span>` : ""}</div>
      ${stat}
      ${who === "hermes_2" ? '<div class="alane">1번 자리와 완료함 합계 공유</div>' : ""}
      ${recentHtml(who, isCoord, compact ? 1 : 3)}
    </div>`;
}

/* 소속별 빠른 거르기 (2026-12-15): 전체·지우직속·클라우드팀·휴면 한 번 눌러 보기.
   휴면은 평소 화면에서 빼 두되, 휴면 버튼을 직접 누르면 그때만 보여 준다. */
window.setAgentOrgFilter = function (v) {
  window.__agentOrgFilter = v || "";
  renderAgentsInto("agents-full", false);
};

function renderAgentsInto(elId, compact) {
  const el = $(elId);
  if (!el) return;
  const ags = agentsList();
  if (!ags.length) { el.innerHTML = '<div class="empty">에이전트 현황을 아직 받지 못했습니다.</div>'; return; }
  const counts = rosterCounts();
  if (elId === "home-agents") {
    $("home-ag-count").textContent = `작업 중 ${counts.working}명 · 검토 ${counts.reviewing}명 · 조사 ${counts.investigating}명 · 대기자 ${counts.waiting}명 · 쉬는 중 ${counts.resting}명`;
  }
  const fb = (who) => (ROSTER_BY_ID[who] || {}).name || who;
  // 2026-12-14 정본: 기능 4팀을 그대로 보여 주고, 휴면 5명은 접어서 둔다.
  // 분모는 팀 인원 전체로 센다(비활성으로 빼지 않는다).
  const TEAM_LABEL = {"휴면": "한도 초과"};
  const teamBlock = ([team, members], fold) => {
    const working = members.filter(who => isWorkingState(agentState(who).state)).length;
    const humanN = members.filter(who => agentState(who).state === "휴먼 처리").length;
    const teamName = TEAM_LABEL[team] || team;
    const head = `<h3 class="team-h">${esc(teamName)} <span class="team-n">${working}/${members.length}명 작업 중${humanN ? ` · ${humanN}명 사람 확인 필요` : ""}</span></h3>`;
    const cards = `<div class="acards">${members.map(who => agentCard(who, fb(who), compact, ags)).join("")}</div>`;
    if (fold) return `<details class="team team-fold"><summary>${head}</summary>${cards}</details>`;
    return `<div class="team">${head}${cards}</div>`;
  };
  const orgFilter = (elId === "agents-full") ? (window.__agentOrgFilter || "") : "";
  const matchOrg = (who) => {
    const p = ROSTER_BY_ID[who] || {};
    if (!orgFilter) return p.team !== "휴면";
    if (orgFilter === "휴면") return p.team === "휴면";
    return (p.org || "") === orgFilter;
  };
  let chipsHtml = "";
  if (elId === "agents-full") {
    const nOf = (v) => ROSTER_DEF.filter(p =>
      v === "" ? p.team !== "휴면" : v === "휴면" ? p.team === "휴면" : (p.org || "") === v).length;
    chipsHtml = '<div class="segbar" role="group" aria-label="소속별 거르기" style="padding:2px 0 8px">'
      + [["", "전체"], ["direct", "지우직속"], ["cloud", "클라우드팀"], ["local", "집 서버"]]
        .map(([v, label]) => {
          const on = orgFilter === v;
          return `<button type="button" class="seg${on ? " on" : ""}" aria-pressed="${on}" `
            + `onclick="setAgentOrgFilter('${v}')">${label}<span class="n">${nOf(v)}</span></button>`;
        }).join("")
      + "</div>";
  }
  const teamsHtml = Object.entries(TEAMS)
    .map(([team, members]) => [team, members.filter(matchOrg)])
    .filter(([, members]) => members.length)
    // 평소에는 팀 단위로 접어 두고, 소속으로 걸렀을 때는 바로 보이게 펼친다
    .map(([team, members]) => teamBlock([team, members], !compact && !orgFilter))
    .join("");
  el.innerHTML = chipsHtml + (teamsHtml || '<div class="empty">이 소속에 해당하는 일꾼이 없어요.</div>');
  if (elId === "agents-full") renderTeamPipeline();
}



/* ---- 261213-53: 팀 파이프라인 도식 ---- */
function teamWorking(members) {
  return members.filter(w => isWorkingState(agentState(w).state)).length;
}
function renderTeamPipeline() {
  const el = $("ag-pipe");
  if (!el) return;
  const T = Object.entries(TEAMS).filter(([t]) => t !== "휴면");
  const coord = T.find(t => t[0] === "총괄팀") || ["총괄팀", []];
  const hubs = T.filter(t => t[0] !== "총괄팀");
  const cw = teamWorking(coord[1]), ct = coord[1].length;
  const W = 340, H = 168, cx = 62, cy = H / 2;
  const rows = hubs.length || 1;
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="팀 파이프라인">`;
  // 총괄팀 허브
  svg += `<rect class="ndh" x="2" y="${cy - 26}" width="120" height="52" rx="10"/>`;
  svg += `<text class="t1" x="12" y="${cy - 7}">${esc(coord[0])}</text>`;
  svg += `<text class="t2" x="12" y="${cy + 7}">${coord[1].length}명</text>`;
  svg += `<text class="cnt" x="12" y="${cy + 21}">${cw}/${ct} 작업 중</text>`;
  const step = H / rows;
  hubs.forEach(([team, members], i) => {
    const y = step * i + step / 2;
    const w = teamWorking(members), n = members.length;
    const x2 = 205;
    svg += `<path class="fl" d="M122 ${cy} C 165 ${cy}, 168 ${y}, ${x2} ${y}"/>`;
    svg += `<circle class="pk" r="2.4"><animateMotion dur="${2.4 + i * 0.35}s" repeatCount="indefinite" path="M122 ${cy} C 165 ${cy}, 168 ${y}, ${x2} ${y}"/></circle>`;
    svg += `<rect class="nd" x="${x2}" y="${y - 19}" width="130" height="38" rx="9"/>`;
    svg += `<text class="t1" x="${x2 + 10}" y="${y - 3}">${esc(team)}</text>`;
    svg += `<text class="t2" x="${x2 + 10}" y="${y + 12}">${n}명 중</text>`;
    svg += `<text class="cnt" x="${x2 + 62}" y="${y + 12}">${w}/${n} 작업 중</text>`;
  });
  svg += `</svg>`;
  el.innerHTML = svg;
}

/* ---- 261213-53: 작업 흐름 막대 ---- */
function renderTasksFlow() {
  const el = $("tasks-flow");
  if (!el) return;
  const t = summary().tickets || {}, cp = summary().completed || {};
  const held = t.held || 0, failed = t.failed || 0;
  const stage = (cls, n, label) => `<div class="stg ${cls}"><b>${n ?? 0}</b><span>${label}</span></div>`;
  const warn = (failed || held) ? `<div class="warn">${failed ? "안 된 일 " + failed : ""}${failed && held ? " · " : ""}${held ? "보류 중 " + held + "건" : ""}</div>` : "";
  el.innerHTML = stage("", t.waiting, "시작 전") + `<span class="arw">→</span>` +
    stage("run", t.in_progress, "하는 중") + `<span class="arw">→</span>` +
    stage("ver", t.verifying, "검사 중") + `<span class="arw">→</span>` +
    stage("ok", cp.last24h ?? 0, "최근 24시간 끝냄") + warn;
}

function renderAgentsPane() {
  renderAgentsInto("agents-full", false);
  const counts = rosterCounts();
  const _bits = [
    counts.working ? `작업 중 ${counts.working}명` : "",
    counts.reviewing ? `검토 중 ${counts.reviewing}명` : "",
    counts.investigating ? `조사 중 ${counts.investigating}명` : "",
    counts.stale ? `기록 끊김 ${counts.stale}명` : "",
    counts.quota ? `한도 대기 ${counts.quota}명` : "",
    counts.fileWait ? `파일 겹침 대기 ${counts.fileWait}명` : "",
    counts.waiting ? `대기 중 ${counts.waiting}명` : "",
    counts.resting ? `쉬는 중 ${counts.resting}명` : ""
  ].filter(Boolean);
  $("ag-sum").textContent = _bits.join(" · ");
  const rosterNote = document.querySelector("#pane-agents .sub2");
  if (rosterNote) {
    rosterNote.textContent = `총괄팀 ${TEAMS["총괄팀"].length}명(제미나이 에이전트 포함) · 실행팀 ${TEAMS["실행팀"].length}명(제미나이 AUTO1·AUTO2 포함) · 지원팀 ${TEAMS["지원팀"].length}명, 모두 ${counts.registered}명입니다. 팀을 누르면 펼쳐집니다.`;
  }
  const defs = summary().definitions || {};
  const rows = ["진행", "완료보고", "자동검증", "최종완료", "보류", "실패"].map(k =>
    `<li class="line"><div class="what"><span class="st ${lifeClass(k)}">${esc(k)}</span> ${esc(defs[k] || "")}</div></li>`);
  rows.push(`<li class="line"><div class="what"><span class="st run">작업 중</span> ${esc(defs.working || "")}</div></li>`);
  rows.push(`<li class="line"><div class="what"><span class="st">미확인</span> 24시간 처리량과 평균 처리시간은 완료 보고 시각·배정 시각이 남은 작업만 계산합니다. 값이 없으면 미확인으로 둡니다.</div></li>`);
  $("ag-defs").innerHTML = rows.join("");
}

/* ---------------- 작업관리 ---------------- */
function renderTasks() {
  const sm = summary(), t = sm.tickets || {};
  $("n-tasks").textContent = (t.waiting != null) ? String(t.waiting + (t.in_progress || 0)) : "";
  $("tasks-sum").textContent = `대기 ${t.waiting ?? 0} · 진행 ${t.in_progress ?? 0} · 검사 중 ${t.verifying ?? 0} · 완료 누적 ${(sm.completed || {}).total ?? 0}`;
  /* 261222-BOARD-FIX1: 내부 식별자 설명은 화면에 띄우지 않는다 */
  const dup = (sm.ids || {}).duplicate_count;
  if (dup) { const n=$("tasks-note"); n.textContent = ""; n.style.display = "none"; }

  const q = ($("q").value || "").trim().toLowerCase();
  const f = $("f-life").value;
  const af = S.agentFilter || "";
  const todayBtn = $("f-today");
  const todayOnly = !!(todayBtn && todayBtn.getAttribute("aria-pressed") === "true");
  if (todayOnly) ensureFullDone();
  const noteEl = $("tasks-note");
  if (noteEl) {
    if (noteEl.dataset.base == null) noteEl.dataset.base = noteEl.innerHTML;
    noteEl.innerHTML = noteEl.dataset.base + (af
      ? ` · <span data-filter="${esc(af)}" style="cursor:pointer;color:var(--accent-ink);font-weight:700">${esc(ownerKr(af))} 일만 보는 중 · 눌러서 해제</span>`
      : "");
  }
  const match = (x) => {
    if (todayOnly && !isTodayItem(x)) return false;
    if (af && !(x.owner === af || x.agent === af || x.claimed_by === af)) return false;
    if (!q) return true;
    const hay = ((x.display_id || x.id || "") + " " + (x.title || "") + " " + (x.owner_kr || ownerKr(x.owner)) + " " + (x.legacy_id || "")).toLowerCase();
    return hay.indexOf(q) !== -1;
  };
  const todayN = allItems().filter(isTodayItem).length;
  const todayNum = $("f-today-n");
  if (todayNum) todayNum.textContent = todayN;
  if (todayBtn) {
    todayBtn.classList.toggle("on", todayOnly);
    todayBtn.title = "오늘 접수·완료 " + todayN + "건만 모아 봅니다 (누르면 켜고 끔)";
  }
  const doneAll = itemsOf("완료").slice().sort((a, b) => String(b.updated_iso || "").localeCompare(String(a.updated_iso || "")));
  // 261212-58: 서버가 완료를 최근 10건만 보내므로 전체 수는 done_total 로 받는다.
  const doneTotal = (S.backlog && (S.backlog.done_total || (S.backlog.counts || {})["완료"])) || doneAll.length;
  const doneShown = doneAll.slice(0, 10);

  const blocks = [];
  const failedCol = cols().find(c => /실패|보류/.test(c.key));
  const failedList = (failedCol ? failedCol.items : []).filter(x => x.lifecycle !== "보류");
  const heldList = (failedCol ? failedCol.items : []).filter(x => x.lifecycle === "보류")
    .concat(allItems().filter(x => x.lifecycle === "보류" && !(failedCol && failedCol.items.includes(x))));
  const groups = [
    ["실패", failedList.filter(match)],
    ["보류", heldList.filter(match)],
    ["진행 중", itemsOf("진행중").filter(match)],
    ["자동검증 대기", allItems().filter(x => x.lifecycle === "자동검증" && match(x))],
    ["대기", itemsOf("대기").filter(match)]
  ];
  if (f === "urgent") groups.splice(2, 3);
  else if (f && f !== "완료") { for (let i = groups.length - 1; i >= 0; i--) if (groups[i][0].indexOf(f) === -1) groups.splice(i, 1); }
  else if (f === "완료") groups.length = 0;

  const _bkf = (S.boardFilter && S.boardFilter.block) || "";
  const EASY_GRP = {"자동검증 대기":"검사 기다리는 일","진행 중":"하는 중인 일","대기":(_bkf ? ("대기 · " + _bkf + "만") : "아직 시작 전"),"실패":"안 된 일","보류":"잠깐 멈춘 일"};
  const TASK_PREVIEW_CAPS = {"실패":8,"보류":8,"자동검증 대기":8,"진행 중":8,"대기":8};
  const expGrps = S.expandedTaskGroups || (S.expandedTaskGroups = {});
  groups.forEach(([name, list]) => {
    if (!list.length) return;
    const cap = (!q && !f && !expGrps[name]) ? (TASK_PREVIEW_CAPS[name] || 8) : list.length;
    const shown = list.slice(0, cap);
    const moreBtn = (list.length > shown.length)
      ? `<button type="button" class="btn ghost mini grp-more" data-grp="${esc(name)}" style="margin-top:8px">나머지 ${list.length - shown.length}건 더 보기</button>`
      : "";
    blocks.push(`<div class="grp"><h3>${esc(EASY_GRP[name] || name)} <b>${list.length}</b></h3><div class="rows">${shown.map(ticketRow).join("")}</div>${moreBtn}</div>`);
  });

  if (!f) {
    const qd = doneShown.filter(match);
    const qdShow = (!q && !expGrps["최근완료"]) ? qd.slice(0, 5) : qd;
    blocks.push(`<div class="grp"><h3>최근에 끝낸 일 <b>${qd.length}</b> <span>· 전체 ${doneTotal}건</span></h3>
      <div class="rows" id="done-rows">${qdShow.map(ticketRow).join("") || '<div class="empty">검색과 맞는 완료 항목이 없습니다.</div>'}</div>
      ${doneTotal > qdShow.length ? '<button type="button" class="btn ghost mini" id="more-done" style="margin-top:8px">완료 전체 보기</button>' : ""}
      </div>`);
  } else if (f === "완료") {
    ensureFullDone();
    const qd = doneAll.filter(match);
    blocks.push(`<div class="grp"><h3>완료 <b>${doneTotal}</b></h3><div class="rows">${qd.slice(0, 30).map(ticketRow).join("")}</div>
      ${doneTotal > qd.length ? `<div class="empty">최근 ${qd.length}건만 표시합니다. 검색으로 좁혀 보세요.</div>` : ""}</div>`);
  }

  renderTasksFlow();
  $("tasks-groups").innerHTML = blocks.join("") || '<div class="empty">조건에 맞는 작업이 없습니다.</div>';
  $("tasks-groups").querySelectorAll(".grp-more").forEach(btn => {
    btn.addEventListener("click", () => {
      expGrps[btn.dataset.grp] = true;
      renderTasks();
    });
  });
  const md = $("more-done");
  if (md) md.addEventListener("click", async () => {
    // 261212-58: 서버가 완료를 10건만 보내므로, 전체 보기는 ?all=1 로 한 번 받아 40건까지 편다.
    md.disabled = true;
    md.textContent = "완료 목록 불러오는 중…";
    let list = doneAll;
    if (S.backlog && S.backlog.done_truncated) {
      try {
        const r = await fetch("/api/backlog?all=1", {cache: "no-store"});
        const d = await r.json();
        if (d && d.columns) {
          S.backlog = d;
          _doneFullAsked = true;
          dirty.home = dirty.agents = dirty.log = true;
          list = itemsOf("완료").slice().sort((a, b) => String(b.updated_iso || "").localeCompare(String(a.updated_iso || "")));
        }
      } catch (e) { /* 아래에서 지금 가진 목록으로라도 편다 */ }
    }
    const rows = $("done-rows");
    if (rows) rows.innerHTML = list.slice(0, 40).map(ticketRow).join("");
    md.textContent = list.length > 40 ? "완료 40건 표시 중 · 더 좁히려면 검색" : "완료 " + list.length + "건 표시 중";
    md.disabled = true;
  });
  renderMuse();
}

function renderMuse() {
  const d = S.backlog || {};
  const items = d.muse_prompts || [];
  const sec = $("muse-sec");
  if (!items.length) { sec.style.display = "none"; return; }
  sec.style.display = "";
  $("muse-count").textContent = items.length + "건";
  $("muse").innerHTML = items.map((it, i) => `
    <li class="line"><div class="what"><span class="who">${esc(it.id || "M")}</span> · ${esc(it.title || "")}</div>
      <div class="meta">${esc(it.priority_kr || "")} · ${(it.prompt_len || 0).toLocaleString()}자</div>
      <div style="margin-top:6px"><button type="button" class="btn mini" data-muse="${i}">복사</button></div></li>`).join("");
}

/* ---------------- 작업기록 ---------------- */

function replyBox(e){
  const id=esc(e.id||e.thread_id||"");
  const to=esc(e.source||"any");
  const task=esc(String(e.task||"답장").slice(0,120));
  return `<div class="reply-flow" style="margin-top:8px"><button type="button" class="btn mini reply-open" data-reply-to="${to}" data-reply-task="${task}" data-reply-thread="${id}">답장</button><div class="reply-form" hidden style="margin-top:8px"><textarea class="reply-text" rows="3" style="width:100%" placeholder="답장을 적어 주세요"></textarea><div style="margin-top:6px;display:flex;gap:6px"><button type="button" class="btn mini reply-send">보내기</button><button type="button" class="btn ghost mini reply-cancel">취소</button><span class="reply-msg meta"></span></div></div></div>`;
}
document.addEventListener("click",async(ev)=>{
  const open=ev.target.closest(".reply-open");
  if(open){const box=open.parentElement.querySelector(".reply-form"); if(box){box.hidden=!box.hidden; const ta=box.querySelector(".reply-text"); if(ta&&!box.hidden)ta.focus();} return;}
  const cancel=ev.target.closest(".reply-cancel");
  if(cancel){cancel.closest(".reply-form").hidden=true; return;}
  const send=ev.target.closest(".reply-send");
  if(!send)return;
  const flow=send.closest(".reply-flow"); const btn=flow.querySelector(".reply-open"); const ta=flow.querySelector(".reply-text"); const msg=flow.querySelector(".reply-msg");
  const text=(ta.value||"").trim(); if(!text){msg.textContent="내용을 적어 주세요"; return;}
  send.disabled=true; msg.textContent="보내는 중…";
  try{
    const r=await fetch("/api/events/reply",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,to:btn.dataset.replyTo,task:btn.dataset.replyTask,thread_id:btn.dataset.replyThread})});
    const d=await r.json();
    if(!d.ok) throw new Error(d.error||"실패");
    msg.textContent=d.ticket?("답장 보냈어요 · 티켓 "+d.ticket):"답장 보냈어요";
    ta.value="";
  }catch(e){msg.textContent="실패: "+e.message;}
  send.disabled=false;
});

function renderEventsInto(elId, limit) {
  const el = $(elId);
  if (!el) return;
  const evs = dedupChatMessages((S.collab && S.collab.events) || []).slice(0, limit || 40);
  const bad = evs.filter(e => ["failed", "error", "blocked", "warn"].includes(String(e.status || "").toLowerCase())).length;
  if (elId === "home-events") $("home-ev-count").textContent = `${evs.length}건 · 실패 ${bad}건`;
  el.innerHTML = evs.length ? evs.map(e => {
    const to = e.to ? ` › ${ownerKr(e.to)}` : "";
    return `<li class="line">
      <div class="what"><span class="tm">${esc((hhmmss(e.ts) || "").slice(0, 5))}</span><span class="st ${statusClass(e.status)}">${esc(statusKr(e.status))}</span>
        <span class="who">${esc(ownerKr(e.source))}</span>${esc(to)} · ${esc(plainChatText(e.task || "제목 없음"))}</div>
      ${e.summary ? `<div class="sum">${esc(plainChatText(String(e.summary)).slice(0, 260))}</div>` : ""}
      <div class="meta">${esc(ago(e.ts))}${e.ts ? " · " + esc(fmtTs(e.ts)) : ""}</div>${replyBox(e)}
    </li>`;
  }).join("") : '<li class="empty">아직 기록된 연락이 없습니다.</li>';
}

function renderLog() {
  ensureFullDone();
  const evs = dedupChatMessages((S.collab && S.collab.events) || []);
  $("log-sum").textContent = evs.length ? `최근 ${evs.length}건` : "";
  const f = $("f-log").value;
  const list = evs.filter(e => {
    const st = String(e.status || "").toLowerCase();
    if (!f) return true;
    if (f === "done") return st === "done" || st === "completed";
    if (f === "run") return st === "running" || st === "doing";
    return ["failed", "error", "blocked", "warn"].includes(st);
  });
  renderEventsInto("log-events", 0);
  const ul = $("log-events");
  ul.innerHTML = list.length ? list.map(e => {
    const to = e.to ? ` › ${ownerKr(e.to)}` : "";
    return `<li class="line">
      <div class="what"><span class="tm">${esc((hhmmss(e.ts) || "").slice(0, 5))}</span><span class="st ${statusClass(e.status)}">${esc(statusKr(e.status))}</span>
        <span class="who">${esc(ownerKr(e.source))}</span>${esc(to)} · ${esc(plainChatText(e.task || "제목 없음"))}</div>
      ${e.summary ? `<div class="sum">${esc(plainChatText(String(e.summary)).slice(0, 400))}</div>` : ""}
      <div class="meta">${esc(ago(e.ts))}${e.ts ? " · " + esc(fmtTs(e.ts)) : ""}</div>${replyBox(e)}
      <details><summary>자세히</summary><pre class="raw">${esc(JSON.stringify(e, null, 2))}</pre></details>
    </li>`;
  }).join("") : '<li class="empty">조건에 맞는 기록이 없습니다.</li>';

  const done = itemsOf("완료").slice().sort((a, b) => String(b.updated_iso || "").localeCompare(String(a.updated_iso || "")));
  $("log-done-count").textContent = `전체 ${(S.backlog && (S.backlog.done_total || (S.backlog.counts || {})["완료"])) || done.length}건 · 최근 20건 표시`;
  $("log-done").innerHTML = done.length ? done.slice(0, 20).map(ticketRow).join("") : '<div class="empty">완료 이력이 없습니다.</div>';
}

/* ---------------- 시스템 ---------------- */
function twGb(v) {
  if (v == null || isNaN(v)) return "–";
  return v >= 1024 ? (v / 1024).toFixed(2) + "TB" : Math.round(v) + "GB";
}

function renderSystemInto(elId, compact) {
  const el = $(elId);
  if (!el) return;
  const o = (S.collab && S.collab.ops) || {};
  const sys = (S.collab && S.collab.system) || {};
  const bridge = (S.collab && S.collab.bridge) || {};
  const tms = (S.collab && S.collab.timers) || [];
  const tmFail = tms.filter(t => /fail/i.test(String(t.result || t.last_status || ""))).length;
  const counts = rosterCounts();
  const connected = counts.working + counts.waiting;
  const sm = counts;
  if (elId === "home-sys") {
    $("home-sys-at").textContent = o.measured_at ? `측정 ${fmtTs(o.measured_at)} (${ago(o.measured_at)})` : "";
  } else if (elId === "sys-grid") {
    $("sys-at").textContent = o.measured_at ? `측정 ${fmtTs(o.measured_at)} (${ago(o.measured_at)})` : "";
  }

  const server = `<div class="sc"><h4>서버 <span class="st ${(o.failed_units ? "err" : "ok")}">${o.failed_units ? "실패 " + o.failed_units : "정상"}</span></h4>
    <div class="kv"><span>CPU 부하</span><b class="${o.load1 >= 8 ? "err" : (o.load1 >= 4 ? "warn" : "")}">${esc(o.load1 ?? "–")} / ${esc(o.load5 ?? "–")} / ${esc(o.load15 ?? "–")}</b></div>
    <div class="kv"><span>여유 RAM</span><b>${esc(o.mem_avail_gb ?? "–")}GB</b></div>
    <div class="kv"><span>N100 디스크</span><b>${esc(twGb(o.root_free_gb))} 여유</b></div>
    ${sys.uptime_h != null ? `<div class="kv"><span>가동</span><b>${Math.round(sys.uptime_h / 24)}일</b></div>` : ""}
  </div>`;
  const nas = `<div class="sc"><h4>NAS <span class="st ${(o.nas_10tb_ok && o.nas_4tb_ok) ? "ok" : "err"}">${(o.nas_10tb_ok && o.nas_4tb_ok) ? "연결됨" : "확인 필요"}</span></h4>
    <div class="kv"><span>10TB 여유</span><b class="${(o.nas_10tb_free_gb != null && o.nas_10tb_free_gb < 150) ? "warn" : ""}">${esc(twGb(o.nas_10tb_free_gb))}</b></div>
    <div class="kv"><span>4TB 여유</span><b>${esc(twGb(o.nas_4tb_free_gb))}</b></div>
    ${o.backup ? `<div class="kv"><span>최근 백업</span><b>${esc(o.backup.age_h)}시간 전 · ${esc(o.backup.count)}개</b></div>` : ""}
  </div>`;
  const gw = `<div class="sc"><h4>게이트웨이 <span class="st ${bridge.ok ? "ok" : "err"}">${bridge.ok ? "응답 " + bridge.ms + "ms" : "응답 없음"}</span></h4>
    <div class="kv"><span>연결 에이전트</span><b>${connected}/${counts.registered}명</b></div>
    <div class="kv"><span>작업 중</span><b>${counts.working}명</b></div>
    <div class="kv"><span>최근 연락</span><b>${esc(((S.collab && S.collab.events) || [])[0] ? ago(S.collab.events[0].ts) : "–")}</b></div>
  </div>`;
  const auto = `<div class="sc"><h4>자동 예약 <span class="st ${tmFail ? "warn" : "ok"}">${tms.length - tmFail}개 정상</span></h4>
    <div class="kv"><span>등록</span><b>${tms.length}개</b></div>
    <div class="kv"><span>실패</span><b class="${tmFail ? "warn" : ""}">${tmFail}개</b></div>
    ${tms[0] ? `<div class="kv"><span>다음 실행</span><b>${esc(tms[0].next || "–")}</b></div>
    <div class="kv"><span>최근 실행</span><b>${esc(tms[0].last || "–")}</b></div>` : ""}
  </div>`;
  const work = `<div class="sc"><h4>작업 <span class="st">${(summary().ids || {}).duplicate_count ? "ID 중복 " + summary().ids.duplicate_count + "쌍" : "ID 정상"}</span></h4>
    <div class="kv"><span>대기</span><b>${esc(((summary()).tickets || {}).waiting ?? 0)}</b></div>
    <div class="kv"><span>진행</span><b>${esc(((summary()).tickets || {}).in_progress ?? 0)}</b></div>
    <div class="kv"><span>자동 검증</span><b>${esc(((summary()).tickets || {}).verifying ?? 0)}</b></div>
    <div class="kv"><span>최종 완료(24h)</span><b>${esc(((summary()).completed || {}).last24h ?? 0)}</b></div>
  </div>`;
  const data = `<div class="sc"><h4>수집 상태</h4>
    <div class="kv"><span>작업 폴더</span><b class="${((S.backlog || {}).measure || {}).stale ? "warn" : ""}">${esc((((S.backlog || {}).measure || {}).age_s) ?? "–")}초 전</b></div>
    <div class="kv"><span>운영 지표</span><b class="${(o.snapshot_age_s > 600) ? "warn" : ""}">${esc(o.snapshot_age_s ?? "–")}초 전</b></div>
    <div class="kv"><span>지표 출처</span><b>${esc((o.source || "").split("/").pop() || "–")}</b></div>
  </div>`;

  // 261219-475 ④: 배포 전 UI 검문 최근 판정·배포 시각 1줄(상태판 표시).
  const dp = (S.collab && S.collab.deploy) || {};
  const dpLast = dp.last || {};
  const deploy = `<div class="sc"><h4>배포 전 검문 <span class="st ${dpLast.status === "PASS" ? "ok" : (dpLast.status ? "warn" : "")}">${dpLast.status ? esc(dpLast.status) : "기록 없음"}</span></h4>
    <div class="kv"><span>최근 앱</span><b>${esc(dpLast.app || "–")}</b></div>
    <div class="kv"><span>검문 시각</span><b>${dpLast.ts_str ? esc(dpLast.ts_str) + " (" + ago(dpLast.ts_str) + ")" : "–"}</b></div>
    <div class="kv"><span>판정 기록</span><b>${esc(Object.keys(dp.apps || {}).length)}개 앱</b></div>
  </div>`;

  el.innerHTML = compact ? [server, nas, gw].join("") : [server, nas, gw, auto, work, data, deploy].join("");
}

function renderSystem() {
  renderSystemInto("sys-grid", false);
  const o = (S.collab && S.collab.ops) || {};
  $("sys-at").textContent = o.measured_at ? `측정 ${fmtTs(o.measured_at)} (${ago(o.measured_at)})` : "";
  renderRestartButtons();

  const jobs = (S.collab && S.collab.jobs) || [];
  const fail = jobs.filter(j => j.status === "failed" || j.status === "error").length;
  $("job-count").textContent = `${jobs.length}건 · 실패 ${fail}건`;
  $("jobs").innerHTML = jobs.length ? jobs.map(j => `
    <li class="line"><div class="what"><span class="st ${statusClass(j.status)}">${esc(statusKr(j.status))}</span>
      ${esc(humanizeCmd(j.cmd))}</div>
      ${j.cmd ? `<details><summary>상세</summary><pre class="raw">${esc(String(j.cmd).slice(0, 400))}</pre></details>` : ""}
      <div class="meta">${esc(j.elapsed_ms ?? "-")}ms · ${esc(ago(j.finished_at || j.started_at))}</div>
    </li>`).join("") : '<li class="empty">최근 실행 기록이 없습니다.</li>';

  const rows = [];
  if (o.ocr_total) rows.push(`<li class="line"><div class="what"><span class="st run">글자 인식</span>
      ${esc(o.ocr_done)} / ${esc(o.ocr_total)} <span class="st">${esc(o.ocr_pct)}%</span> <span class="st">남음 ${esc(o.ocr_remaining)}</span></div></li>`);
  if (o.news_raw_unprocessed != null) rows.push(`<li class="line"><div class="what"><span class="st">뉴스</span>
      정리 전 자료 ${esc(o.news_raw_unprocessed)}건 · 줄 선 작업 ${esc(o.news_queue_pending ?? "-")}</div>
      <div class="meta">${o.pushgateway && o.pushgateway.ok ? "지표 전송 정상" : "지표 전송 실패"} · ${esc(o.snapshot_age_s ?? 0)}초 전 값</div></li>`);
  if (o.backup) rows.push(`<li class="line"><div class="what"><span class="st ${o.backup.age_h > 30 ? "err" : "ok"}">백업</span>
      ${esc(o.backup.name)}</div><div class="meta">${esc(o.backup.size_mb)}MB · ${esc(o.backup.mtime)} (${esc(o.backup.age_h)}시간 전) · 보관 ${esc(o.backup.count)}개</div></li>`);
  $("ops-count").textContent = fmtTs(o.measured_at);
  $("ops").innerHTML = rows.join("") || '<li class="empty">운영 지표가 없습니다.</li>';
}

/* ---------------- 통계 ---------------- */
function renderStats() {
  const sm = summary(), lc = sm.lifecycle_kr || {}, t = sm.tickets || {}, cp = sm.completed || {};
  const bn = sm.bottleneck || {};
  const rbRate = bn.rollback_rate != null ? bn.rollback_rate + "%" : "미확인";
  const fpRate = bn.first_pass_verify_rate != null ? bn.first_pass_verify_rate + "%" : "미확인";
  const edRate = bn.early_discard_rate != null ? bn.early_discard_rate + "%" : "미확인";
  const rbCls = (bn.rollback_rate || 0) > 15 ? "err" : ((bn.rollback_rate || 0) > 5 ? "warn" : "ok");
  const fpCls = (bn.first_pass_verify_rate || 0) >= 80 ? "ok" : ((bn.first_pass_verify_rate || 0) >= 50 ? "warn" : "err");
  const order = ["대기", "배정", "진행", "완료보고", "자동검증", "최종완료", "보류", "실패"];
  const max = Math.max(1, ...order.map(k => lc[k] || 0));
  const bars = order.map(k => {
    const v = lc[k] || 0;
    return `<div class="kv"><span>${esc(k)}</span><b>${v}</b></div>
      <div style="height:3px;background:var(--panel2);border-radius:2px;overflow:hidden;margin:0 0 6px">
        <div style="height:100%;width:${Math.round(v / max * 100)}%;background:${k === "실패" ? "var(--err)" : (k === "최종완료" ? "var(--ok)" : (k === "진행" || k === "자동검증" ? "var(--run)" : "var(--accent)"))}"></div></div>`;
  }).join("");
  $("home-stats").innerHTML = `
    <div class="sc"><h4>생명주기 분포</h4>${bars}</div>
    <div class="sc"><h4>완료 구분</h4>
      <div class="kv"><span>누적 완료</span><b>${esc(cp.total ?? 0)}건</b></div>
      <div class="kv"><span>최근 24시간</span><b class="ok">${esc(cp.last24h ?? 0)}건</b></div>
      <div class="kv"><span>최종 완료(검증 통과)</span><b>${esc(t.final_done ?? lc["최종완료"] ?? 0)}건</b></div>
      <div class="kv"><span>완료 보고(검증 전)</span><b class="warn">${esc(t.reported ?? lc["완료보고"] ?? 0)}건</b></div>
    </div>
    <div class="sc"><h4>×10 병목 지표</h4>
      <div class="kv"><span>롤백률</span><b class="${rbCls}">${esc(rbRate)} (${esc(bn.rollback_count ?? 0)}/${esc(bn.rollback_total ?? 0)})</b></div>
      <div class="kv"><span>1차 자동검증 통과율</span><b class="${fpCls}">${esc(fpRate)} (${esc(bn.first_pass_verify_count ?? 0)}/${esc(bn.first_pass_verify_total ?? 0)})</b></div>
      <div class="kv"><span>조기폐기율</span><b>${esc(edRate)} (${esc(bn.early_discard_count ?? 0)}/${esc(bn.early_discard_total ?? 0)})</b></div>
      <div class="kv"><span>선점 전 폐기</span><b>${esc(bn.early_discard_unclaimed ?? 0)}건</b></div>
    </div>
    <div class="sc"><h4>오늘의 처리</h4>
      <div class="kv"><span>전체 티켓</span><b>${esc(t.total ?? 0)}</b></div>
      <div class="kv"><span>진행 중</span><b>${esc(t.in_progress ?? 0)}</b></div>
      <div class="kv"><span>대기</span><b>${esc(t.waiting ?? 0)}</b></div>
      <div class="kv"><span>측정</span><b>${esc(fmtTs(sm.measured_at))}</b></div>
    </div>`;
}

/* ---------------- 서비스 재시작 ---------------- */
const SERVICES = [["jiwoo_hermes_bot", "게이트웨이"],
                  ["hermes-antigravity-bot.service", "안티G1"],
                  ["hermes-antigravity2-bot.service", "안티G2"],
                  ["hermes-antigravity3-bot.service", "안티G3"],
                  ["hermes-antigravity4-bot.service", "안티G4"],
                  ["hermes-codex-bot.service", "코덱스"]];
let rsBusy = false;
function renderRestartButtons() {
  const box = $("rs-row");
  if (!box || box.dataset.ready === "1") return;
  box.innerHTML = '<span class="lbl">서비스</span>' + SERVICES.map(p =>
    `<button type="button" class="btn mini" data-bot="${esc(p[0])}">${esc(p[1])}</button>`).join("");
  box.dataset.ready = "1";
}
async function restartService(btn, botId) {
  if (rsBusy) return;
  const label = btn.textContent;
  if (!confirm(label + " 서비스를 재시작할까요?")) return;
  rsBusy = true; btn.disabled = true; btn.textContent = "재시작 중…";
  try {
    const r = await fetch("/api/bots/restart?bot_id=" + encodeURIComponent(botId), {cache:"no-store"});
    const d = await r.json();
    toast(d.message || (d.status === "success" ? label + " 재시작 완료" : label + " 재시작 실패"));
  } catch (e) {
    toast(label + " 재시작 실패: " + e);
  } finally {
    rsBusy = false; btn.disabled = false; btn.textContent = label;
    setTimeout(() => loadStatus(), 2500);
  }
}

/* ---------------- 이벤트 위임 ---------------- */
document.addEventListener("click", (e) => {
  const afEl = e.target.closest("[data-filter]");
  if (afEl) {
    const w = afEl.dataset.filter;
    S.agentFilter = (S.agentFilter === w) ? "" : w;
    dirty.tasks = true; dirty.home = true; dirty.agents = true;
    renderPane(current);
    toast(S.agentFilter ? ownerKr(w) + " 일만 봅니다" : "필터를 풀었습니다");
    return;
  }
  const bfb = e.target.closest("[data-bf]");
  if (bfb) { blockFixClick(bfb); return; }
  const row = e.target.closest(".tr");
  if (row && row.dataset.rel) { openTicket(row.dataset.rel); return; }
  const bot = e.target.closest("[data-bot]");
  if (bot) { restartService(bot, bot.dataset.bot); return; }
  const muse = e.target.closest("[data-muse]");
  if (muse) { copyMuse(Number(muse.dataset.muse)); return; }
  if (e.target.closest("#copy-all")) { copyBundle(); return; }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    const row = e.target.closest && e.target.closest(".tr");
    if (row && row.dataset.rel) { e.preventDefault(); openTicket(row.dataset.rel); }
  }
  if (e.key === "Escape") closeTicket();
});
let _libTimer = null;
let _libSeq = 0;
const LIB_SRC_KR = { nas_docs: "NAS 자료", nas_files: "NAS 파일", investigation: "조사기록", tickets: "티켓" };

async function openPassage(url, title) {
  if (!url) return;
  const sheet = $("ticket-sheet");
  sheet.classList.add("show");
  $("tk-title").textContent = title || "원문 출처";
  $("tk-badges").innerHTML = '<span class="st run">읽기 전용 출처</span>';
  $("tk-tabs").style.display = "none";
  $("tk-body").innerHTML = '<div class="sheet-loading">원문 passage를 불러오는 중입니다…</div>';
  try {
    const r = await fetch(url, { cache: "no-store" });
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.error || ("HTTP " + r.status));
    $("tk-title").textContent = (d.name || title || "원문") + " · " + (d.heading || "");
    $("tk-badges").innerHTML = `<span class="st run">L${d.line}-${d.end_line}</span><span class="st">${esc(d.mtime || "")}</span><span class="st">${d.size || 0}B</span>`;
    const rows = (d.context_lines || []).map(cl => {
      const bg = cl.highlight ? "background:rgba(217,119,87,.16);border-left:3px solid #D97757;padding-left:6px;font-weight:500;" : "opacity:.78;padding-left:9px;";
      return `<div style="display:flex;gap:8px;font-family:ui-monospace,monospace;font-size:12px;line-height:1.55;${bg}"><span style="min-width:34px;color:#8b8271;user-select:none">${cl.line}</span><span style="white-space:pre-wrap;word-break:break-word">${esc(cl.text)}</span></div>`;
    }).join("");
    $("tk-body").innerHTML = `<div class="sheet-note">${esc(d.path)}</div><div style="margin-top:8px;border:1px solid var(--line,#e2ddd2);border-radius:8px;padding:8px;overflow-x:auto">${rows}</div>`;
    $("tk-body").scrollTop = 0;
  } catch (e) {
    $("tk-body").innerHTML = `<div class="errtext">${esc(e.message || e)}</div>`;
  }
}

function runLibrarianSearch(rawQ) {
  const box = $("librarian-box");
  if (!box) return;
  const q = (rawQ || "").trim();
  if (q.length < 2) { box.style.display = "none"; box.innerHTML = ""; return; }
  clearTimeout(_libTimer);
  const seq = ++_libSeq;
  _libTimer = setTimeout(async () => {
    box.style.display = "";
    box.innerHTML = '<div class="sub2">NAS 자료·티켓 의미 검색 중…</div>';
    try {
      const r = await fetch("/api/search?q=" + encodeURIComponent(q) + "&limit=6", { cache: "no-store" });
      const d = await r.json();
      if (seq !== _libSeq) return;
      const items = d.passages || [];
      if (!items.length) {
        box.innerHTML = '<div class="sub2">일치하는 NAS 자료 원문 passage가 없습니다.</div>';
        return;
      }
      const cards = items.map(it => {
        const srcKr = LIB_SRC_KR[it.source] || it.source || "자료";
        const snip = String(it.passage || "").replace(/\s+/g, " ").slice(0, 170);
        return `<div class="tr" style="cursor:pointer" data-passage-url="${esc(it.passage_url)}" data-passage-title="${esc(it.title || "")}">
          <div class="tr-top"><span class="st ok">${esc(srcKr)}</span><span class="tid">L${it.start_line}-${it.end_line}</span><span>${esc(it.heading || "")}</span></div>
          <div class="ttl">${esc(it.title || it.rel_path || "")}</div>
          <div class="tmeta">${esc(snip)}${snip.length >= 170 ? "…" : ""}</div>
          <div class="fline">출처 열기 · ${esc(it.rel_path || "")}</div>
        </div>`;
      }).join("");
      box.innerHTML = `<div class="sub2" style="margin-bottom:6px">개인 사서 출처 검색 ${items.length}건 (누르면 원문 passage가 열립니다)</div><div class="rows">${cards}</div>`;
    } catch (e) {
      if (seq === _libSeq) box.innerHTML = `<div class="errtext">사서 검색 오류: ${esc(e.message || e)}</div>`;
    }
  }, 260);
}

document.addEventListener("click", (e) => {
  const pEl = e.target.closest("[data-passage-url]");
  if (pEl) {
    e.preventDefault();
    openPassage(pEl.dataset.passageUrl, pEl.dataset.passageTitle || "원문 출처");
  }
});

$("q").addEventListener("input", () => { dirty.tasks = true; renderTasks(); runLibrarianSearch($("q").value); });
$("f-life").addEventListener("change", () => { dirty.tasks = true; renderTasks(); });
$("f-today").addEventListener("click", () => {
  const b = $("f-today");
  b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true");
  dirty.tasks = true; renderTasks();
});
$("f-log").addEventListener("change", () => { dirty.log = true; renderLog(); });

/* ---------------- 복사 ---------------- */
async function copyText(text) {
  if (!text) { toast("복사할 내용이 없습니다"); return false; }
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      toast("복사했습니다. 뮤즈 채팅창에 붙여넣으세요");
      return true;
    }
  } catch (e) { /* fallback */ }
  const ta = document.createElement("textarea");
  ta.value = text; ta.setAttribute("readonly", "");
  ta.style.position = "fixed"; ta.style.top = "-1000px";
  document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, ta.value.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  toast(ok ? "복사했습니다. 뮤즈 채팅창에 붙여넣으세요" : "복사가 막혔습니다. 길게 눌러 직접 복사해 주세요");
  return ok;
}
function copyMuse(i) {
  const it = ((S.backlog || {}).muse_prompts || [])[i];
  if (!it) return;
  copyText(`# [${it.id || "M"}] ${it.title || ""}\n\n${it.prompt || ""}`);
}
function copyBundle() {
  copyText((S.backlog || {}).muse_bundle || "");
}

/* ---------------- 티켓 · 결과물 뷰어 ---------------- */
let tkData = null;
function mdInline(s) {
  return esc(s).replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
function mdRender(src) {
  const lines = String(src || "").split("\n");
  let html = "", inList = false, inCode = false, codeBuf = "";
  const flushList = () => { if (inList) { html += "</ul>"; inList = false; } };
  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i];
    if (/^```/.test(ln)) {
      if (!inCode) { flushList(); inCode = true; codeBuf = ""; }
      else { html += "<pre><code>" + esc(codeBuf) + "</code></pre>"; inCode = false; }
      continue;
    }
    if (inCode) { codeBuf += ln + "\n"; continue; }
    if (/^\|.*\|$/.test(ln.trim()) && i + 1 < lines.length && /^\|[\s:|-]+\|$/.test(lines[i + 1].trim())) {
      flushList();
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const head = cells(ln); i += 2; let rows = "";
      while (i < lines.length && /^\|.*\|$/.test(lines[i].trim())) { rows += "<tr>" + cells(lines[i]).map(c => "<td>" + mdInline(c) + "</td>").join("") + "</tr>"; i++; }
      i--; html += "<table><thead><tr>" + head.map(c => "<th>" + mdInline(c) + "</th>").join("") + "</tr></thead><tbody>" + rows + "</tbody></table>";
      continue;
    }
    let m;
    if (m = ln.match(/^###\s+(.*)/)) { flushList(); html += "<h3>" + mdInline(m[1]) + "</h3>"; }
    else if (m = ln.match(/^##\s+(.*)/)) { flushList(); html += "<h2>" + mdInline(m[1]) + "</h2>"; }
    else if (m = ln.match(/^#\s+(.*)/)) { flushList(); html += "<h1>" + mdInline(m[1]) + "</h1>"; }
    else if (m = ln.match(/^>\s?(.*)/)) { flushList(); html += "<blockquote>" + mdInline(m[1]) + "</blockquote>"; }
    else if (m = ln.match(/^\s*[-*]\s+(.*)/)) { if (!inList) { html += "<ul>"; inList = true; } html += "<li>" + mdInline(m[1]) + "</li>"; }
    else if (/^---+$/.test(ln.trim())) { flushList(); html += "<hr>"; }
    else if (ln.trim()) { flushList(); html += "<p>" + mdInline(ln) + "</p>"; }
    else flushList();
  }
  if (inCode) html += "<pre><code>" + esc(codeBuf) + "</code></pre>";
  flushList();
  return html;
}
function closeTicket() {
  const s = $("ticket-sheet");
  if (s) s.classList.remove("show");
}
function pickDoc(i) {
  if (!tkData) return;
  document.querySelectorAll("#tk-tabs .dtab").forEach((b, idx) => b.classList.toggle("active", idx === i));
  const body = $("tk-body");
  const d = tkData;
  if (i === 0) {
    const meta = d.meta || {};
    const rows = [
      ["담당", ownerKr(meta.owner)], ["상태", meta.status || "-"], ["우선순위", meta.priority || "-"],
      ["완료", meta.completed_at ? fmtTs(meta.completed_at) : "-"]
    ].filter(r => r[1] && r[1] !== "-");
    const assets = Array.isArray(d.asset_links) ? d.asset_links : [];
    const assetHtml = assets.length ? `<div class="sheet-note" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px"><b>자산 링크:</b> ${assets.map(a => {
      if (a.stale || !a.ok) {
        return `<span class="st fail" title="끊긴 링크: ${esc(a.path || "")}">${esc(a.kind)} · ${esc(a.label)} (낡음 · 끊긴 링크)</span>`;
      }
      if (a.kind === "앱 화면") {
        return `<a class="btn ghost mini" href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.kind)} · ${esc(a.label)}</a>`;
      }
      return `<button type="button" class="btn ghost mini" data-passage-url="${esc(a.url)}" data-passage-title="${esc(a.label)}">${esc(a.kind)} · ${esc(a.label)}</button>`;
    }).join("")}</div>` : "";
    body.innerHTML =
      `<div class="sheet-note">${esc(d.path)} · ${Math.round((d.size || 0) / 1024 * 10) / 10}KB</div>` +
      (rows.length ? `<div class="sheet-note">${rows.map(r => esc(r[0]) + ": " + esc(r[1])).join(" · ")}</div>` : "") +
      (meta.verify_cmd ? `<div class="sheet-note">검증: <code>${esc(meta.verify_cmd)}</code></div>` : "") +
      assetHtml +
      mdRender(d.body || d.markdown || "(본문 없음)");
    body.scrollTop = 0;
    return;
  }
  const v = (d.deliverables || [])[i - 1];
  if (!v) { body.innerHTML = '<div class="sheet-loading">결과물 정보가 없습니다.</div>'; return; }
  if (!v.ok) {
    body.innerHTML = `<div class="sheet-note">결과물을 읽지 못했습니다 (아직 없거나 열 수 없는 경로)</div><pre>${esc(v.path)}</pre>`;
    body.scrollTop = 0;
    return;
  }
  body.innerHTML = `<div class="sheet-note">${esc(v.path)} · ${v.size || 0}B · ${esc(v.mtime || "")}</div>` + mdRender(v.text || "(빈 문서)");
  body.scrollTop = 0;
}
async function openTicket(rel) {
  if (!rel) { toast("티켓 경로를 읽지 못했습니다"); return; }
  const sheet = $("ticket-sheet");
  sheet.classList.add("show");
  $("tk-title").textContent = "불러오는 중…";
  $("tk-badges").innerHTML = "";
  $("tk-tabs").style.display = "none";
  $("tk-body").innerHTML = '<div class="sheet-loading">티켓을 불러오는 중입니다…</div>';
  try {
    const r = await fetch("/api/ticket?path=" + encodeURIComponent(rel), {cache:"no-store"});
    const d = await r.json();
    if (!r.ok || d.ok === false) throw new Error(d.error || ("HTTP " + r.status));
    tkData = d;
    const m = d.meta || {};
    const badges = [];
    if (m.id) badges.push(`<span class="st run">${esc(m.id)}</span>`);
    if (m.status) badges.push(`<span class="st ${statusClass(m.status)}">${esc(statusKr(m.status))}</span>`);
    if (m.owner) badges.push(`<span class="st">${esc(ownerKr(m.owner))}</span>`);
    if (m.completed_at) badges.push(`<span class="st ok">완료 ${esc(fmtTs(m.completed_at))}</span>`);
    $("tk-badges").innerHTML = badges.join("");
    $("tk-title").textContent = (d.name || "티켓").replace(/\.md$/i, "");
    const tabs = [{label:"티켓 본문", miss:false}].concat(
      (d.deliverables || []).map(v => ({label:(v.ok ? "" : "없음 · ") + v.name, miss:!v.ok})));
    $("tk-tabs").style.display = tabs.length > 1 ? "flex" : "none";
    $("tk-tabs").innerHTML = tabs.map((t, i) =>
      `<button type="button" class="dtab${i === 0 ? " active" : ""}${t.miss ? " miss" : ""}" data-doc="${i}">${esc(t.label)}</button>`).join("");
    pickDoc(0);
  } catch (e) {
    $("tk-title").textContent = "티켓을 열지 못했습니다";
    $("tk-body").innerHTML = `<div class="errtext">${esc(e.message || e)}</div>`;
  }
}
$("tk-tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-doc]");
  if (b) pickDoc(Number(b.dataset.doc));
});

/* ---------------- 대화 시각화·한글화 (261212-316) ---------------- */
const CH = { data: null, filter: "", at: 0, showAll: false, hidden: 0 };
async function loadChat() {
  try {
    /* 2026-12-15 키링2: 전체 보기일 때는 상한도 늘린다(120건에 걸려 접기/펴기가 같아 보이던 문제) */
    const _lim = CH.showAll ? 400 : 120;
    const r = await fetch("/api/agent-chat?limit=" + _lim + (CH.showAll ? "&all=1" : ""), {cache:"no-store"});
    const d = await r.json();
    if (!d.ok) { $("ch-list").innerHTML = `<div class="errtext">${esc(d.error || "대화를 불러오지 못했어요")}</div>`; return; }
    /* 2026-12-15 키링2: 전체 보기일 때는 화면 쪽 잡음 필터도 끈다. 안 그러면 '전체 보기'를 눌러도 안 보인다. */
    const _clean = CH.showAll ? (d.messages || []) : (d.messages || []).filter(m => !isInternalNoise(m));
    d.messages = dedupChatMessages(_clean);
    CH.hidden = d.hidden_count || 0;
    /* 2026-12-14 (261214-213) 새로 온 쪽지만 골라낸다 — 처음 불러올 때는 표시하지 않는다 */
    const _prev = CH.knownKeys;
    const _nowKeys = new Set(d.messages.map(chReadKey).filter(Boolean));
    CH.newIds = new Set();
    if (_prev && _prev.size) {
      _nowKeys.forEach(k => { if (!_prev.has(k)) CH.newIds.add(k); });
    }
    CH.knownKeys = _nowKeys;
    if (CH.data && !dataChanged("chat", {m: d.messages, h: CH.hidden, all: CH.showAll})) { CH.at = Date.now(); return; }
    CH.data = d; CH.at = Date.now();
    dirty.chat = false;
    renderChat();
    chMarkRead(d.messages);   /* 화면에 올린 쪽지는 읽음으로 남긴다 */
  } catch (e) {
    $("ch-list").innerHTML = `<div class="errtext">대화 연결 실패 (이전 값 유지)</div>`;
  }
}
const CH_PAL = ["#D97757","#2F5D8C","#2D6A4F","#A9722E","#7B5EA7","#B4482E","#3F7D8C","#8C6B2F","#5B6E8C","#8C4A6B"];
function chColor(i){ return CH_PAL[i % CH_PAL.length]; }
function chTicketId(m){
  const s = String((m && (m.task || m.summary)) || "");
  const x = s.match(/\b(\d{6}-\d+)\b/);
  return x ? x[1] : "";
}
function chStats(msgs){
  const sent = {}, recv = {}, pair = {}, last = {};
  msgs.filter(m => !isInternalNoise(m)).forEach(m => {
    const s = m.source || "unknown";
    const t = (m.to && m.to !== m.source) ? m.to : "";
    sent[s] = (sent[s] || 0) + 1;
    if (t) { recv[t] = (recv[t] || 0) + 1; const k = s + "→" + t; pair[k] = (pair[k] || 0) + 1; }
    const st = String(m.status || "");
    if (!last[s] || st === "failed" || st === "blocked") last[s] = st || last[s] || "";
  });
  return { sent, recv, pair, last };
}
function chStatusTone(st){
  const s = String(st || "");
  if (s === "failed" || s === "blocked" || s === "error") return "var(--err)";
  if (s === "done" || s === "completed") return "var(--ok)";
  if (s === "running" || s === "doing") return "var(--run)";
  return "";
}
let CH_GRAPH_TEAM = true;
function toggleChGraphMode(){
  CH_GRAPH_TEAM = !CH_GRAPH_TEAM;
  const btn = document.getElementById("ch-graph-mode");
  if (btn) btn.textContent = CH_GRAPH_TEAM ? "팀별 보기" : "개인별 보기";
  if (typeof renderChat === "function") renderChat();
}
function agentTeam(n){
  const k = String(n || "").toLowerCase();
  if (["pickle","pickle_4","muse","muse_2","gemini","gemini_2","gemini_agent","coord_duty","coordinator_watch"].includes(k)) return "총괄팀";
  if (["keyring","keyring_2","keyring_3","keyring_4","keyring_5","pickle_3","pickle_2"].includes(k)) return "실행팀";
  if (["hermes","hermes_2","cue","queing_2","queing"].includes(k)) return "지원팀";
  return "시스템·감시";
}
function chGraph(msgs){
  if (!CH_GRAPH_TEAM) return chGraphIndividual(msgs);
  const tScore = {"총괄팀":0,"실행팀":0,"지원팀":0,"시스템·감시":0};
  const tPair = {};
  (msgs || []).forEach(m => {
    const a = String(m.source || "").toLowerCase(), b = String(m.to || "").toLowerCase();
    if (!a || a === "unknown" || a === "all" || a === "any") return;
    const ta = agentTeam(a);
    tScore[ta] = (tScore[ta] || 0) + 1;
    if (b && b !== "unknown" && b !== "all" && b !== "any") {
      const tb = agentTeam(b);
      tScore[tb] = (tScore[tb] || 0) + 1;
      if (ta !== tb) {
        const pk = [ta, tb].sort().join("↔");
        tPair[pk] = (tPair[pk] || 0) + 1;
      }
    }
  });
  const nodes = ["총괄팀","실행팀","지원팀","시스템·감시"].filter(t => tScore[t] > 0);
  if (!nodes.length) return "";
  const W = 360, H = 290, cx = W / 2, cy = H / 2, R = 94;
  const colors = {"총괄팀":"#15803D","실행팀":"#1D4ED8","지원팀":"#6D28D9","시스템·감시":"#475569"};
  const subs = {"총괄팀":"피클1·피클2·뮤즈1·뮤즈2·제미나이","실행팀":"키링1·2·3·4·5·피클3·4","지원팀":"헤르메스·2·큐잉·큐잉2","시스템·감시":"감시·복구·야간"};
  const pos = {};
  nodes.forEach((n, i) => {
    const ang = (-Math.PI / 2) + (2 * Math.PI * i / nodes.length);
    pos[n] = [cx + R * Math.cos(ang), cy + R * Math.sin(ang)];
  });
  const maxPair = Math.max(1, ...Object.values(tPair));
  const maxScore = Math.max(1, ...nodes.map(n => tScore[n]));
  const lines = ['<style>@keyframes flowDash{to{stroke-dashoffset:-24}}.chflow{stroke-dasharray:4 4;animation:flowDash 1.6s linear infinite}</style>'];
  Object.keys(tPair).forEach((k, idx) => {
    const [a, b] = k.split("↔");
    if (!pos[a] || !pos[b]) return;
    const c = tPair[k];
    const w = 1.0 + 1.5 * (c / maxPair);
    const op = 0.28 + 0.42 * (c / maxPair);
    const x1 = pos[a][0], y1 = pos[a][1], x2 = pos[b][0], y2 = pos[b][1];
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    const qx = mx + (cx - mx) * 0.22, qy = my + (cy - my) * 0.22;
    const d = 'M'+x1.toFixed(1)+' '+y1.toFixed(1)+' Q'+qx.toFixed(1)+' '+qy.toFixed(1)+' '+x2.toFixed(1)+' '+y2.toFixed(1);
    const pid = 'tp'+idx;
    const dur = Math.max(1.2, 3.0 - 1.5 * (c / maxPair)).toFixed(2);
    lines.push('<path id="'+pid+'" d="'+d+'" fill="none" stroke="'+colors[a]+'" stroke-width="'+w.toFixed(2)+'" stroke-opacity="'+op.toFixed(2)+'" class="chflow" stroke-linecap="round"/>');
    lines.push('<circle r="2.4" fill="'+colors[a]+'" fill-opacity=".9"><animateMotion dur="'+dur+'s" repeatCount="indefinite"><mpath href="#'+pid+'"/></animateMotion></circle>');
    const lx = (x1 + 2*qx + x2)/4, ly = (y1 + 2*qy + y2)/4;
    lines.push('<rect x="'+(lx-10).toFixed(1)+'" y="'+(ly-7).toFixed(1)+'" width="20" height="13" rx="6" fill="#fff" fill-opacity=".9" stroke="#E6E2D8" stroke-width=".7"/>');
    lines.push('<text x="'+lx.toFixed(1)+'" y="'+(ly+2.5).toFixed(1)+'" text-anchor="middle" font-size="8.5" font-weight="600" fill="#57534E">'+c+'</text>');
  });
  const dots = nodes.map(n => {
    const [x, y] = pos[n];
    const r = 12 + 7 * (tScore[n] / maxScore);
    const dx = x - cx, dy = y - cy;
    const lx = Math.min(W - 46, Math.max(46, x + (Math.abs(dx) < 15 ? 0 : (dx > 0 ? r + 24 : -(r + 24)))));
    const ly = Math.min(H - 20, Math.max(14, dy <= 0 ? (y - r - 16) : (y + r + 14)));
    return '<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="'+r.toFixed(1)+'" fill="'+colors[n]+'" fill-opacity="1" stroke="#FFFFFF" stroke-width="1.6"/>' +
      '<text x="'+x.toFixed(1)+'" y="'+(y+4).toFixed(1)+'" text-anchor="middle" font-size="11" font-weight="800" fill="#FFFFFF" stroke="rgba(0,0,0,0.32)" stroke-width="2" paint-order="stroke fill">'+tScore[n]+'</text>' +
      '<text x="'+lx.toFixed(1)+'" y="'+ly.toFixed(1)+'" text-anchor="middle" font-size="11" font-weight="700">'+esc(n)+'</text>' +
      '<text x="'+lx.toFixed(1)+'" y="'+(ly+11).toFixed(1)+'" text-anchor="middle" font-size="9" fill="#78716C">'+esc(subs[n])+'</text>';
  });
  const legend = nodes.map(n => '<span><i style="background:'+colors[n]+'"></i>'+esc(n)+' '+tScore[n]+'마디</span>').join("");
  return '<svg class="chmap" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="팀 단위 대화 도식">'+lines.join("")+dots.join("")+'</svg>' +
    '<div class="chlegend">'+legend+'</div>' +
    '<div class="chlegend" style="margin-top:4px">원 안 숫자 = 팀 말 수 · 선 숫자 = 팀 간 오간 말 수</div>';
}
function chGraphIndividual(msgs){

  const st = chStats(msgs);
  const score = {};
  Object.keys(st.sent).forEach(n => score[n] = (score[n] || 0) + st.sent[n]);
  Object.keys(st.recv).forEach(n => score[n] = (score[n] || 0) + st.recv[n]);
  const nodes = Object.keys(score).filter(n => n !== "unknown" && n !== "all" && n !== "any" && score[n] > 0)
    .sort((a, b) => score[b] - score[a]).slice(0, 9);
  if (!nodes.length) return "";
  const W = 360, H = 312, cx = W / 2, cy = H / 2, R = 100;
  const pos = {};
  nodes.forEach((n, i) => {
    const ang = (-Math.PI / 2) + (2 * Math.PI * i / nodes.length);
    pos[n] = [cx + R * Math.cos(ang), cy + R * Math.sin(ang)];
  });
  const maxPair = Math.max(1, ...Object.values(st.pair));
  const maxScore = Math.max(1, ...nodes.map(n => score[n]));
  const lines = [];
  Object.keys(st.pair).forEach(k => {
    const [a, b] = k.split("→");
    if (!pos[a] || !pos[b] || a === "all" || b === "all") return;
    const c = st.pair[k];
    const w = 0.8 + 4.4 * (c / maxPair);
    const op = 0.25 + 0.6 * (c / maxPair);
    lines.push(`<line x1="${pos[a][0].toFixed(1)}" y1="${pos[a][1].toFixed(1)}" x2="${pos[b][0].toFixed(1)}" y2="${pos[b][1].toFixed(1)}" stroke="${chColor(nodes.indexOf(a))}" stroke-width="${w.toFixed(2)}" stroke-opacity="${op.toFixed(2)}" stroke-linecap="round"/>`);
  });
  const dots = nodes.map((n, i) => {
    const [x, y] = pos[n];
    const r = 6 + 7 * (score[n] / maxScore);
    const tone = chStatusTone(st.last[n]);
    const ring = tone ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(r + 2.6).toFixed(1)}" fill="none" stroke="${tone}" stroke-width="2"/>` : "";
    const label = agentKr(n);
    const lx = Math.min(W - 24, Math.max(24, cx + (x - cx) * 1.26));
    const ly = Math.min(H - 6, Math.max(12, cy + (y - cy) * 1.26));
    return ring + `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}" fill="${chColor(i)}" fill-opacity=".92"/>` +
      `<text x="${lx.toFixed(1)}" y="${(ly + 3).toFixed(1)}" text-anchor="middle"${n === "jiwoo" ? ' class="you"' : ""}>${esc(label)}</text>`;
  });
  const legend = nodes.slice(0, 6).map((n, i) => `<span><i style="background:${chColor(i)}"></i>${esc(agentKr(n))} ${score[n]}마디</span>`).join("");
  return `<svg class="chmap" viewBox="0 0 ${W} ${H}" role="img" aria-label="에이전트끼리 말을 주고받은 관계 그림">${lines.join("")}${dots.join("")}</svg>` +
    `<div class="chlegend">${legend}</div>` +
    `<div class="chlegend" style="margin-top:4px">동그라미 크기 = 말 수 · 선 굵기 = 주고받은 양 · <i style="background:var(--ok)"></i>좋은 마무리 · <i style="background:var(--err)"></i>문제 있음</div>`;
}
function chBars(msgs){
  const st = chStats(msgs);
  const rows = Object.keys(st.sent).filter(n => n !== "unknown" && n !== "all" && n !== "any").map(n => [n, st.sent[n]])
    .sort((a, b) => b[1] - a[1]).slice(0, 10);
  if (!rows.length) return "";
  const max = Math.max(...rows.map(r => r[1]));
  return rows.map((r, i) => {
    const pct = Math.max(3, Math.round(100 * r[1] / max));
    return `<div class="chbar"><span class="nm" title="${esc(agentKr(r[0]))}">${esc(agentKr(r[0]))}</span>` +
      `<span class="tk"><i style="width:${pct}%;background:${chColor(i)}"></i></span><span class="v">${r[1]}</span></div>`;
  }).join("");
}
function chTimeline(msgs){
  if (!msgs.length) return "";
  const buckets = {}, order = [];
  msgs.filter(m => !isInternalNoise(m)).forEach(m => {
    const t = Date.parse(m.ts);
    if (isNaN(t)) return;
    const d = new Date(t);
    const k = `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(Math.floor(d.getMinutes() / 10) * 10)}`;
    if (!(k in buckets)) { buckets[k] = 0; order.push(k); }
    buckets[k]++;
  });
  const keys = order.slice(-12);
  if (!keys.length) return "";
  const max = Math.max(...keys.map(k => buckets[k]));
  return keys.map(k => {
    const c = buckets[k];
    const h = c ? Math.max(5, Math.round(56 * c / max)) : 2;
    return `<div class="col${c ? "" : " zero"}" title="${esc(k)} · ${c}마디"><i style="height:${h}px"></i><b>${esc(k.split(" ")[1])}</b></div>`;
  }).join("");
}
function chGroupTitle(v, id){
  let t = String(v || "").replace(/\s+/g, " ").trim();
  if (!id) return t || "티켓 번호 없는 말";
  // 앞머리에 붙은 티켓 번호가 제목에도 또 보이면 겹쳐 보이니 한 번만 남깁니다.
  t = t.replace(/^auto(?:_chain)?[_:]\s*/, "");
  const i = id.replace(/[-]/g, "\\$&");
  t = t.replace(new RegExp("^\\[?\\s*" + i + "(?:\\s*[/,·]\\s*\\d+)*\\s*\\]?\\s*[:·-]?\\s*"), "");
  t = t.replace(/^완료[:\s]+/, "");
  t = t.replace(/_/g, " ").trim();
  if (!t) return "제목 없는 말";
  if (t.length > 90) t = t.slice(0, 90) + "…";
  return t;
}
function chEmptySvg(){
  return `<svg viewBox="0 0 120 70" role="img" aria-label="아직 대화가 없음"><circle cx="26" cy="24" r="10" fill="#E6E2D8"/><circle cx="94" cy="24" r="10" fill="#E6E2D8"/>` +
    `<path d="M38 26 H80" stroke="#E6E2D8" stroke-width="2" stroke-dasharray="4 4"/><rect x="34" y="44" width="52" height="16" rx="8" fill="#F3F1EA"/></svg>`;
}
function renderChatViz(){
  const msgs = (CH.data && CH.data.messages) || [];
  const shownAll = msgs;
  const g = chGraph(shownAll);
  $("ch-map").innerHTML = g || `<div class="chempty">${chEmptySvg()}<span>아직 주고받은 말이 없어 그림을 그릴 수 없어요.</span></div>`;
  $("ch-map-cnt").textContent = g ? `최근 ${shownAll.length}마디 기준` : "";
  const b = chBars(shownAll);
  $("ch-bars").innerHTML = b || `<div class="chempty">${chEmptySvg()}<span>아직 말한 사람이 없어요.</span></div>`;
  $("ch-bar-cnt").textContent = b ? "말한 수 많은 순" : "";
  const tl = chTimeline(shownAll);
  $("ch-tl").innerHTML = tl || `<div class="chempty" style="padding:12px">아직 시간별로 셀 말이 없어요.</div>`;
  $("ch-tl-cnt").textContent = tl ? "시간대별 말 수" : "";
}
function displayIdOf(raw) {
  if (!raw) return "";
  const it = allItems().find(x => x.id === raw || x.display_id === raw);
  return (it && it.display_id) ? it.display_id : raw;
}
function cleanMsgBody(s) {
  s = String(s || "").replace(/(#\d+)\s*\(\1\)/g, "$1");
  let t = String(s || "").trim();
  t = t.replace(/^[가-힣A-Za-z0-9_]+\s*(?:->|→)\s*[가-힣A-Za-z0-9_]+\s*:\s*/, "");
  t = t.replace(/\b2612\d{2}-\d{2,3}\b/g, (m) => displayIdOf(m));
  return t;
}

/* 2026-12-14 (261214-213) 긴급도 3단계 — 서버 레코드의 level 을 먼저 믿고, 없으면 status 로 판정한다.
   now: 지금 깨워야 하는 것(실패·멈춤·긴급) · next: 곧 볼 것(진행·배정) · digest: 모아 보는 것(알림·메모) */
function chLevelOf(m) {
  const raw = String((m && m.level) || "").toLowerCase();
  if (raw === "now" || raw === "next" || raw === "digest") return raw;
  const st = String((m && m.status) || "").toLowerCase();
  if (["failed", "blocked", "error", "urgent", "alert"].includes(st)) return "now";
  if (["running", "doing", "assigned", "queued", "review", "verify"].includes(st)) return "next";
  return "digest";
}
const CH_LEVEL_META = {
  now:    { label: "지금", cls: "lv-now" },
  next:   { label: "다음", cls: "lv-next" },
  digest: { label: "모아보기", cls: "lv-digest" }
};
function chLevelBadge(m) {
  const lv = chLevelOf(m);
  const meta = CH_LEVEL_META[lv] || CH_LEVEL_META.digest;
  if (lv === "digest") return "";   /* 모아보기는 표시하지 않는다(대부분이라 소음이 된다) */
  return `<span class="ch-lev ${meta.cls}" title="긴급도: ${meta.label}">${meta.label}</span>`;
}
/* 읽음 표시용 열쇠 — 스레드가 있으면 스레드, 없으면 글 id */
function chReadKey(m) {
  return String((m && (m.thread_id || m.id)) || "");
}
function chLoadReadMap() {
  try { return JSON.parse(localStorage.getItem("kr_chat_read") || "{}") || {}; }
  catch (e) { return {}; }
}
function chSaveReadMap(map) {
  try {
    const keys = Object.keys(map);
    if (keys.length > 400) {   /* 오래된 열쇠는 버린다 */
      keys.sort((a, b) => (map[a] || 0) - (map[b] || 0));
      keys.slice(0, keys.length - 400).forEach(k => { delete map[k]; });
    }
    localStorage.setItem("kr_chat_read", JSON.stringify(map));
  } catch (e) {}
}
/* 지금 화면에 보이는 쪽지까지 '읽음'으로 남긴다 */
function chMarkRead(msgs) {
  if (!msgs || !msgs.length) return;
  const map = chLoadReadMap();
  const now = Date.now();
  msgs.forEach(m => {
    const k = chReadKey(m);
    if (k && !map[k]) map[k] = now;
  });
  chSaveReadMap(map);
}
function chIsUnread(m) {
  const k = chReadKey(m);
  if (!k) return false;
  const map = chLoadReadMap();
  return !map[k];
}
function chMsgHtml(m){
  const _toNames2 = (m.to_list && m.to_list.length) ? m.to_list.map(agentKr).join(", ") : agentKr(m.to);
  const to = m.to && m.to !== m.source ? `<span class="arrow">→</span><span class="to">${esc(_toNames2)}</span>` : "";
  const cleanTask = plainChatText(cleanMsgBody(m.task || ""));
  const cleanSum = plainChatText(cleanMsgBody(m.summary || ""));
  const tk = cleanTask && cleanTask !== cleanSum ? `<div class="tk">📌 ${esc(cleanTask)}</div>` : "";
  const mine = m.source === "jiwoo" ? " mine" : (["bridge-rescue","nightly_qa","queue_watcher","queue_board","hermes","svc_alert"].includes(String(m.source||"").toLowerCase()) ? " sys" : " bot");
  const _short = cleanSum.split(/\s*·\s*(?:수정한 곳|확인 결과):/)[0].trim();
  const _firstEnd = _short.search(/[.!?]\s|\n/);
  const _lead = (_firstEnd > 12 ? _short.slice(0, _firstEnd + 1) : _short) || cleanSum;
  const _needTog = cleanSum !== _lead;
  const _bodyHtml = _needTog
    ? `<div class="body">${esc(_lead)}<details style="margin-top:4px;font-size:.75rem;color:var(--muted)"><summary style="cursor:pointer;user-select:none;color:var(--accent,#7c3aed)">상세 설명 보기</summary><div style="margin-top:4px;line-height:1.45;color:var(--text)">${esc(cleanSum)}</div></details></div>`
    : `<div class="body">${esc(cleanSum)}</div>`;
  /* 2026-12-14 지우님 지시: 알림만 보내지 말고 원래 글에 답장하고 답을 받아 이어지게 한다. */
  const _rid = esc(m.id || m.thread_id || "");
  const _isReply = !!(m.thread_id && m.id && m.thread_id !== m.id);
  const _back = _isReply ? `<span class="ch-back-link" title="원래 글에 이어 붙은 답장">↩ 이어지는 답장</span>` : "";
  const _receipt = m.source === "jiwoo" ? `<div class="ch-receipt">${(m.read_by && m.read_by.length) ? "읽음 " + m.read_by.length + "명 (" + esc(m.read_by.map(agentKr).join(", ")) + ")" : "아직 읽음 기록 없음"} · ${(m.reply_count || 0) ? "답장 " + m.reply_count + "건" : "아직 답장 없음"}</div>` : "";
  const _replyUi = "";  /* 2026-12-15 지우님 지시: 답장 버튼 제거, 대화는 말 보내기로 이어 간다 */
  const _lev = chLevelBadge(m);
  const _key = chReadKey(m);
  const _isNew = !!(CH.newIds && _key && CH.newIds.has(_key));
  const _newTag = _isNew ? `<span class="ch-new-tag">새 쪽지</span>` : "";
  return `<div class="cmsg${mine}${_isReply ? " is-reply" : ""}${_isNew ? " ch-new" : ""}${_lev ? " has-lev" : ""}"><div class="ch">${agentAvatar(m.source)}<span class="from">${esc(agentKr(m.source))}</span>${to}${_lev}` +
    `<span class="tm">${esc(fmtTs(m.ts))}</span>${_newTag}${_back}</div>${_bodyHtml}${tk}${_receipt}${_replyUi}</div>`;
}
function chipAgents(agents){
  // 등록 명단(20명) 순서대로, 말이 없는 사람은 빼고, 명단 밖에서 말한 사람은 뒤에 붙입니다.
  const byName = {};
  agents.forEach(a => { if (a && a.name) byName[a.name] = a; });
  const roster = ROSTER.map(([n]) => n);
  const out = roster.filter(n => byName[n]).map(n => byName[n]);
  // 명단(20명) 외 내부 시스템 봇(대기열 감시·서비스 알림·다리 복구 등)은 필터 칩에서 숨김
  return out;
}
function renderChat() {
  const d = CH.data;
  if (!d) { if (!CH.at) loadChat(); return; }
  const agents = d.agents || [];
  const running = new Set(d.running || []);
  const _toSel = $("ch-to");
  if (_toSel && _toSel.dataset.filled === "1") {
    const _known = Array.from(_toSel.options).map(o => o.value);
    if (agents.some(a => a.name && !_known.includes(a.name) && a.name !== "jiwoo")) _toSel.dataset.filled = "0";
  }
  const msgs = d.messages || [];
  $("ch-at").textContent = d.read_at ? `읽은 시각 ${hhmmss(d.read_at)}` : "";
  /* 2026-12-14 (261214-213) 긴급도별 개수를 머리에 보여 준다 — 지금 볼 것부터 눈에 들어오게 */
  const _lvCnt = { now: 0, next: 0, digest: 0 };
  msgs.forEach(m => { _lvCnt[chLevelOf(m)] += 1; });
  const _lvTxt = (_lvCnt.now ? ` · <b class="lv-now">지금 ${_lvCnt.now}</b>` : "") +
                 (_lvCnt.next ? ` · <b class="lv-next">다음 ${_lvCnt.next}</b>` : "");
  $("ch-sum").innerHTML = `${msgs.length}개 · 일하는 중 ${rosterCounts().working}명 · 등록 ${ROSTER.length}명${_lvTxt}`;
  /* 2026-12-15 키링2: 숨긴 알림이 있으면 '전체 보기' 버튼을 띄운다. 기록은 그대로 있고 화면만 편다. */
  const _btnBox = $("ch-fold");
  if (_btnBox) {
    const _n = CH.hidden || 0;
    if (CH.showAll) {
      _btnBox.innerHTML = `<button type="button" class="chfoldbtn on" data-chfold="0">전체 보는 중 · 접기</button>`;
      _btnBox.style.display = "";
    } else if (_n > 0) {
      _btnBox.innerHTML = `<button type="button" class="chfoldbtn" data-chfold="1">자동 알림 ${_n}건 접힘 · 전체 보기</button>`;
      _btnBox.style.display = "";
    } else {
      _btnBox.innerHTML = ""; _btnBox.style.display = "none";
    }
  }
  /* 읽던 자리를 잃지 않게 한다 — 새 쪽지가 와도 화면이 튀지 않는다 */
  const _listEl = $("ch-list");
  const _scrollTop = _listEl ? window.scrollY : 0;
  const _atBottom = _listEl ? (window.innerHeight + window.scrollY >= document.body.scrollHeight - 120) : true;
  /* 2026-12-14 (261214-213) 이 화면에는 #n-chat 요소가 없다. 없는데 만지면 예외로 renderChat 이 죽고,
     loadChat 의 catch 가 '대화 연결 실패'로 보여 대화 탭이 통째로 비었다. 있는 것만 만진다. */
  const _nChat = $("n-chat");
  if (_nChat) _nChat.textContent = msgs.length ? "" : "";
  const rows = [`<button type="button" class="chrow${CH.filter === "" ? " on" : ""}" data-agent="">전체 <span class="dot${running.size ? " run" : ""}"></span></button>`]
    .concat(chipAgents(agents).map(a => `<button type="button" class="chrow${CH.filter === a.name ? " on" : ""}" data-agent="${esc(a.name)}">${esc(agentKr(a.name))}<span class="dot${isWorkingState(agentState(a.name).state) ? " run" : ""}"></span></button>`));
  $("ch-agents").innerHTML = rows.join("");
  const back = $("ch-back");
  if (back) back.style.display = CH.filter ? "block" : "none";
  fillChatTo();
  renderChatViz();
  const shown = CH.filter ? msgs.filter(m => m.source === CH.filter || m.to === CH.filter) : msgs;
  if (!shown.length) {
    $("ch-list").innerHTML = `<div class="chempty">${chEmptySvg()}<span><b>아직 보여 줄 대화가 없어요.</b><br>에이전트가 서로 말을 주고받으면 여기에 바로 쌓입니다.</span></div>`;
    return;
  }
  const list = shown.slice().reverse();
  if (!CH.mode) CH.mode = "timeline";
  const modeBar = `<div style="display:flex;align-items:center;margin-bottom:8px;gap:8px">` +
    `<span style="font-size:.74rem;color:var(--muted)">표시 방식</span>` +
    `<div class="chmode"><button type="button" class="${CH.mode==="timeline"?"on":""}" data-chmode="timeline">최신 대화순</button>` +
    `<button type="button" class="${CH.mode==="topic"?"on":""}" data-chmode="topic">주제별 묶기</button></div></div>`;
  if (CH.filter || CH.mode === "timeline") {
    /* 2026-12-14: 같은 스레드(thread_id)의 말은 한 묶음으로, 답장은 원글 아래에 붙여 보여 준다. */
    /* 순서와 상관없이 thread_id 로 먼저 묶는다(최신순이라 답장이 원글보다 먼저 올 수 있다). */
    const groups = [], byKey = {};
    list.forEach(m => {
      const key = m.thread_id || m.id || ("_k" + (m.ts || "") + (m.source || ""));
      const isReply = !!(m.thread_id && m.id && m.thread_id !== m.id);
      if (!byKey[key]) { byKey[key] = { root: isReply ? null : m, replies: [] }; groups.push(byKey[key]); }
      const g = byKey[key];
      if (isReply) g.replies.push(m);
      else if (!g.root) g.root = m;
    });
    groups.forEach(g => { if (!g.root && g.replies.length) { g.root = g.replies.shift(); g.orphan = true; } });
    groups.sort((a, b) => {
      const ta = Date.parse((a.root || {}).ts || "") || 0, tb = Date.parse((b.root || {}).ts || "") || 0;
      return tb - ta;
    });
    /* 2026-12-15 (261215-39): 기본 화면은 최근 50건까지만. 전체 보기면 300까지 편다. */
    const _cap = CH.showAll ? 300 : 50;
    const html = groups.slice(0, _cap).map(g => {
      if (!g.root) return "";
      if (!g.replies.length) return g.orphan
        ? `<div class="ch-thread"><div class="ch-thread-head">💬 원글이 화면 밖에 있는 답장</div>${chMsgHtml(g.root)}</div>`
        : chMsgHtml(g.root);
      /* 2026-12-15 (261215-39): 스레드는 1줄로 접고 눌러야 펼쳐진다 */
      const _last = g.replies[0] || g.root;
      const _lastOne = plainChatText(cleanMsgBody(_last.summary || _last.task || "")).split("\n")[0].slice(0, 60);
      return `<details class="ch-thread"><summary class="ch-thread-head">💬 주고받은 대화 <b>${g.replies.length + 1}</b>마디 · ${esc(agentKr(_last.source))}: ${esc(_lastOne)} <span class="tm">${esc(fmtTs(_last.ts))}</span></summary>` +
        chMsgHtml(g.root) +
        `<div class="ch-thread-replies">${g.replies.slice().reverse().map(chMsgHtml).join("")}</div></details>`;
    }).join("");
    $("ch-list").innerHTML = (CH.filter ? "" : modeBar) + html;
    chRestoreScroll(_scrollTop, _atBottom);
    return;
  }
  const groups = new Map();
  list.forEach(m => {
    const id = chTicketId(m);
    const k = id || "__none";
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(m);
  });
  const keys = Array.from(groups.keys()).sort((a, b) => {
    if (a === "__none") return 1;
    if (b === "__none") return -1;
    return b.localeCompare(a);
  });
  $("ch-list").innerHTML = modeBar + keys.map((k, idx) => {
    const g = groups.get(k);
    const newest = g[0] || {};
    const dispId = k === "__none" ? "일반" : displayIdOf(k);
    const title = k === "__none" ? "일반 대화·알림" : chGroupTitle(cleanMsgBody(newest.task || newest.summary || ""), k);
    const open = idx < 3 || k === "__none" ? " open" : "";
    return `<details class="chgrp"${open}><summary><span class="tid">${esc(dispId)}</span>` +
      `<span class="gt">${esc(oneLine(title, 70))}</span><span class="gn">${g.length}마디 · ${esc(fmtTs(newest.ts))}</span></summary>` +
      `${g.map(chMsgHtml).join("")}</details>`;
  }).join("");
  chRestoreScroll(_scrollTop, _atBottom);
}
/* 새 쪽지가 와도 보던 자리를 지킨다. 맨 아래를 보고 있었으면 맨 아래로 따라간다. */
function chRestoreScroll(top, atBottom) {
  requestAnimationFrame(() => {
    if (atBottom) window.scrollTo(0, document.body.scrollHeight);
    else if (top) window.scrollTo(0, top);
  });
}
function agentKr(n) {
  const k = String(n || "").trim().toLowerCase();
  const m = {jiwoo:"지우님", coord_team:"총괄팀", dev_team:"실행팀", support_team:"지원팀", task_team:"실행팀", keyring:"키링1", keyring_2:"키링2", keyring_3:"키링3", pickle:"피클1", pickle_2:"피클4", pickle_3:"피클3",
             hermes:"헤르메스", hermes_2:"헤르메스2", hermes_worker:"헤르메스 일꾼", muse:"뮤즈1", cue:"큐잉", queing:"큐잉",
             gemini:"제미나이", gemini_agent:"제미나이 에이전트",gemini_auto:"제미나이 AUTO1", gemini_auto_2:"제미나이 AUTO2", gemini_2:"제미나이2", gemini_3:"제미나이3", gemini_4:"제미나이4", gemini_5:"제미나이5",
              keyring_4:"키링4", keyring_5:"키링5", pickle_4:"피클2", muse_2:"뮤즈2", queing_2:"큐잉2", muse_3:"뮤즈3", queuing_3:"큐잉3",
              queue_renotify:"다시 알림", proposal_nag:"제안 알림", "조율팀":"총괄팀",
              queue_auto_verify:"자동 검증",
             idle_work:"자동 일꾼", autochain:"자동 연쇄", "muse-autochain":"뮤즈 자동연쇄", queue_board:"작업판",
             coord_duty:"조율 당번", queue_watcher:"대기열 감시", "bridge-rescue":"다리 복구", svc_alert:"서비스 알림",
             coordinator_watch:"조율 감시", nightly_qa:"야간 점검", all:"전체", any:"공용", unknown:"시스템"};
  if (m[k]) return m[k];
  const fam={keyring:"키링",pickle:"피클",muse:"뮤즈",hermes:"헤르메스",gemini:"제미나이",queing:"큐잉",queuing:"큐잉",cue:"큐잉"};
  const mm=k.match(/^(keyring|pickle|muse|hermes|gemini|queing|queuing|cue)[_-]?(\d+)?(?:[_-](\d+))?$/);
  if(mm) return fam[mm[1]]+(mm[2]||"")+(mm[3]?"-"+mm[3]:"");
  return String(n||"?").replace(/_/g," ");
}
function agentAvatar(n, lg) {
  const k = String(n || "").trim().toLowerCase();
  let ic = "🤖", cls = "avt-sy";
  if (k.startsWith("pickle")) { ic = "🥒"; cls = "avt-pk"; }
  else if (k.startsWith("keyring")) { ic = "🔑"; cls = "avt-kr"; }
  else if (k.startsWith("hermes")) { ic = "⚡"; cls = "avt-hm"; }
  else if (k.startsWith("muse")) { ic = "🎵"; cls = "avt-ms"; }
  else if (k === "cue") { ic = "🎯"; cls = "avt-cu"; }
  else if (k.startsWith("gemini")) { ic = "✨"; cls = "avt-gm"; }
  else if (k === "coord_duty" || k === "coordinator_watch") { ic = "🤝"; cls = "avt-ms"; }
  else if (k === "jiwoo") { ic = "👤"; cls = "avt-jw"; }
  else if (["nightly_qa","bridge-rescue","queue_watcher","queue_board","svc_alert","autochain"].includes(k)) { ic = "🛡️"; cls = "avt-sy"; }
  return `<span class="avt${lg ? " lg" : ""} ${cls}" aria-hidden="true">${ic}</span>`;
}
/* 2026-12-15 키링2: 접힘 버튼 */
document.addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("[data-chfold]");
  if (!b) return;
  CH.showAll = b.getAttribute("data-chfold") === "1";
  CH.at = 0;
  loadChat();
});
$("ch-agents").addEventListener("click", (e) => {
  const b = e.target.closest("[data-agent]");
  if (!b) return;
  CH.filter = b.dataset.agent || "";
  renderChat();
});
$("ch-back").addEventListener("click", () => { CH.filter = ""; renderChat(); });

/* 답장 열기·취소·보내기 (2026-12-14 양방향 대화) */
$("ch-list").addEventListener("click", async (e) => {
  const openBtn = e.target.closest(".ch-reply-open");
  if (openBtn) {
    const box = openBtn.parentElement.querySelector(".ch-reply-form");
    if (box) { box.hidden = !box.hidden; if (!box.hidden) { const ta = box.querySelector(".ch-reply-text"); if (ta) ta.focus(); } }
    return;
  }
  const cancelBtn = e.target.closest(".ch-reply-cancel");
  if (cancelBtn) { const f = cancelBtn.closest(".ch-reply-form"); if (f) f.hidden = true; return; }
  const sendBtn = e.target.closest(".ch-reply-send");
  if (!sendBtn) return;
  const wrap = sendBtn.closest(".ch-reply");
  const open = wrap.querySelector(".ch-reply-open");
  const ta = wrap.querySelector(".ch-reply-text");
  const msg = wrap.querySelector(".ch-reply-msg");
  const text = (ta.value || "").trim();
  if (!text) { msg.textContent = "답장을 적어 주세요"; ta.focus(); return; }
  sendBtn.disabled = true; msg.textContent = "보내는 중…";
  try {
    const r = await fetch("/api/events/reply", {
      method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, to: open.dataset.rto || "any",
        task: open.dataset.rtask || "답장", thread_id: open.dataset.rthread || open.dataset.rid })
    });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "실패");
    msg.textContent = d.ticket ? ("답장 보냈어요 · 티켓 " + d.ticket) : "답장 보냈어요";
    ta.value = "";
    setTimeout(() => { loadChat(); }, 600);
  } catch (err) {
    msg.textContent = "실패: " + (err.message || err);
  } finally { sendBtn.disabled = false; }
});

/* ---------------- 대화 보내기 (261212-197) ---------------- */
function fillChatTo() {
  const sel = $("ch-to");
  if (!sel || sel.dataset.filled === "1") return;
  const names = ROSTER.map(([id]) => id);
  const opts = [`<option value="all">전체에게</option>`,
      `<option value="총괄팀">총괄팀에게</option>`,
      `<option value="실행팀">실행팀에게</option>`,
      `<option value="지원팀">지원팀에게</option>`]
    .concat(names.filter(n => !/^gemini(_[2-5])?$/.test(n)).map(n => `<option value="${esc(n)}">${esc(agentKr(n))}에게</option>`));
  sel.innerHTML = opts.join("");
  sel.dataset.filled = "1";
}
$("ch-list").addEventListener("click", (e) => {
  const b = e.target.closest("[data-chmode]");
  if (!b) return;
  CH.mode = b.dataset.chmode;
  renderChat();
});
async function sendChat(ev) {
  ev.preventDefault();
  const input = $("ch-input"), sel = $("ch-to"), btn = $("ch-send");
  const text = (input.value || "").trim();
  if (!text) { input.focus(); return; }
  btn.disabled = true;
  const label = btn.textContent;
  btn.textContent = "보내는 중";
  try {
    const r = await fetch("/api/agent-chat", {
      method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text, to: sel ? sel.value : "all", level: ($("ch-level") ? $("ch-level").value : "next")})
    });
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.error || ("HTTP " + r.status));
    input.value = "";
    toast(d.delivered === false ? "기록만 남았어요. 받는 쪽 깨우기는 실패했어요" : "보냈어요. 읽음과 답장이 이 대화에 표시됩니다");
    await loadChat();
  } catch (e) {
    toast("보내지 못했어요: " + (e.message || e));
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
}
$("ch-form").addEventListener("submit", sendChat);


/* ---------------- 공지게시판 (2026-12-14 지우님 지시) ---------------- */
const NT = { data: null, at: 0 };
async function loadNotices() {
  try {
    const r = await fetch("/api/notices", { cache: "no-store" });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "공지를 불러오지 못했어요");
    NT.data = d; NT.at = Date.now();
    dirty.notices = false;
    renderNotices();
  } catch (e) {
    const el = $("nt-list");
    if (el) el.innerHTML = `<div class="errtext">공지를 불러오지 못했어요 (${esc(e.message || e)})</div>`;
  }
}
function stageChip(p) {
  const cls = ["s0", "s1", "s2", "s3"][p.stage] || "s0";
  const mark = ["·", "✓", "✓✓", "★"][p.stage] || "·";
  // 공지 뒤에 그 사람이 실제로 남긴 일 기록 수. 말이 아니라 행동으로 보이게 한다.
  const acts = Number(p.acts || 0);
  const actBadge = acts ? ` <em class="nt-act" title="${esc(p.act_line || "")}${p.act_at ? " · " + esc(p.act_at) : ""}">일 ${acts}</em>` : "";
  const tip = p.note ? ` title="${esc(p.note)}"` : "";
  return `<span class="nt-chip ${cls}"${tip}>${esc(p.who)} <b>${mark}</b>${actBadge}</span>`;
}
function renderNoticeBoard(list) {
  if (!list || !list.length) return "";
  const reqList = list.filter(b => b.required);
  const anyReq = reqList.length > 0;
  const totalPpl = reqList.reduce((a, b) => a + (b.expected || 0), 0);
  const donePpl = reqList.reduce((a, b) => a + ((b.counts || {}).applied || 0), 0);
  const seenPpl = reqList.reduce((a, b) => a + ((b.counts || {}).read || 0), 0);
  const headSub = anyReq
    ? `${reqList.length}건 · 확인 기록 ${seenPpl}명 / 반영 ${donePpl}명 (대상 ${totalPpl}명) · 확인 기록을 남기는 사람이 적어 낮게 보입니다`
    : '알면 되는 공지예요 · 확인 요구 없음';
  return `<div class="nt-board-head">공지 전파 <span class="nt-head-sub">${esc(headSub)}</span></div>` +
    list.slice(0, 6).map((b, idx) => {
      const c = b.counts || {};
      const pct = n => b.expected ? Math.round((n / b.expected) * 100) : 0;
      const people = (b.people || []).slice().sort((x, y) => y.stage - x.stage);
      return `<article class="nt-bc">
        <div class="nt-bc-head">
          <span class="nt-bc-title">${esc(b.title || "")}${
            b.required
              ? `<em class="nt-kind req" title="${b.ticket_id ? "백로그 티켓 " + esc(b.ticket_id) + " 로도 들어갔어요" : "반영이 필요한 공지"}">필수${b.ticket_id ? " · 티켓 " + esc(b.ticket_id) : ""}</em>`
              : `<em class="nt-kind note" title="알면 되는 공지예요. 확인 요구 없음">참고</em>`
          }</span>
          <span class="nt-bc-meta">${esc((b.to || ""))} · ${b.expected}명 · ${esc((b.sent_at || "").slice(5, 16).replace("T", " "))}</span>
        </div>
        ${b.required ? (() => {
          // 2026-12-14 지우 님 "디자인 더 이쁘게" → 빈 막대 3줄 대신 한 줄 띠 + 숫자
          const N = b.expected || 1;
          const w1 = pct(c.read || 0), w2 = pct(c.understood || 0), w3 = pct(c.applied || 0);
          return `<div class="nt-prog">
            <div class="nt-track" role="img" aria-label="읽음 ${c.read||0} 이해 ${c.understood||0} 조치 ${c.applied||0} / ${N}명">
              <i class="p1" style="width:${w1}%"></i>
              <i class="p2" style="width:${w2}%"></i>
              <i class="p3" style="width:${w3}%"></i>
            </div>
            <div class="nt-prog-nums">
              <span class="n1">읽음 <b>${c.read || 0}</b></span>
              <span class="n2">이해 <b>${c.understood || 0}</b></span>
              <span class="n3">조치 <b>${c.applied || 0}</b></span>
              <span class="nt-of">/ ${b.expected}명</span>
            </div>
          </div>`;
        })() : ""}
        ${(() => {
          // 2026-12-14 지우 님: "제미나이는 제외하고 팀 단위로 아이콘 만들어줘, 체크표시만"
          // → 개인 이름은 감추고 팀별 아이콘 + 확인 표시만. 휴면(제미나이)은 뺀다.
          const TEAM_ICON = { "총괄팀": "◎", "실행팀": "▶", "지원팀": "◆" };
          const rows = ["총괄팀", "실행팀", "지원팀"].map(team => {
            const members = (TEAMS[team] || []);
            const mine = people.filter(p => members.includes(p.who));
            const done = mine.filter(p => (p.stage || 0) >= 3).length;
            const seen = mine.filter(p => (p.stage || 0) >= 1).length;
            const total = mine.length;
            if (!total) return "";
            const full = done === total;
            const cls = full ? "full" : (seen ? "part" : "none");
            const mark = full ? "✓" : (seen ? "✓" : "");
            return `<span class="nt-team ${cls}" title="${esc(team)} · 확인 ${seen}/${total}명${done ? ` · 조치 ${done}명` : ""}">
                      <i class="nt-ti">${TEAM_ICON[team] || "○"}</i>
                      <b>${esc(team.replace("팀",""))}</b>
                      <em>${mark}</em>
                    </span>`;
          }).filter(Boolean);
          return `<div class="nt-teams">${rows.join("")}</div>`;
        })()}
        ${(c.applied || 0) === 0 && people.some(p => p.acts) && !idx
          ? `<div class="nt-hint">답장은 0건이지만, 그 뒤로 실제로 일한 사람은 <b>${people.filter(p => p.acts).length}명</b>이에요.</div>`
          : ""}
      </article>`;
    }).join("");
}
function renderNotices() {
  const el = $("nt-list");
  if (!el) return;
  const d = NT.data;
  if (!d) { if (!NT.at) loadNotices(); return; }
  const rows = d.notices || [];
  $("nt-sum").textContent = `${rows.length}건 · ${d.read_at ? d.read_at.slice(11, 16) : ""} 기준`;

  const boardHtml = renderNoticeBoard(d.broadcasts || []);
  const boardEl = $("nt-board");
  if (boardEl) boardEl.innerHTML = boardHtml;

  if (!rows.length) {
    el.innerHTML = '<div class="empty">아직 올라온 공지가 없어요. 위 칸에서 첫 공지를 써 보세요.</div>';
    return;
  }
  el.innerHTML = rows.map(n => `
    <article class="nt-card${n.board ? " is-board" : ""}">
      <div class="nt-head"><span class="nt-badge">${n.board ? "게시판" : "팀 공지"}</span>
        <span class="nt-date">${esc((n.ts || "").replace("T", " ").slice(5, 16))}</span></div>
      <h3>${esc(n.title)}</h3>
      ${n.preview ? `<p class="nt-body">${esc(n.preview)}</p>` : ""}
      <div class="nt-file">${esc(n.file)}</div>
    </article>`).join("");
}
async function sendNotice(ev) {
  ev.preventDefault();
  const tEl = $("nt-title"), bEl = $("nt-text"), btn = $("nt-send"), msg = $("nt-msg");
  const title = (tEl.value || "").trim(), text = (bEl.value || "").trim();
  if (!title) { msg.textContent = "제목을 적어 주세요"; tEl.focus(); return; }
  if (!text) { msg.textContent = "내용을 적어 주세요"; bEl.focus(); return; }
  btn.disabled = true; msg.textContent = "올리는 중…";
  try {
    const r = await fetch("/api/notices", {
      method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, text })
    });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "실패");
    tEl.value = ""; bEl.value = ""; msg.textContent = "공지를 올렸어요";
    toast("공지를 올렸어요");
    await loadNotices();
  } catch (e) {
    msg.textContent = "올리지 못했어요: " + (e.message || e);
  } finally { btn.disabled = false; }
}

/* ---------------- 조사기록 (2026-12-14) ---------------- */
const RS = { data: null, at: 0 };
async function loadResearch() {
  try {
    const r = await fetch("/api/research", { cache: "no-store" });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "조사기록을 불러오지 못했어요");
    RS.data = d; RS.at = Date.now();
    renderResearch();
  } catch (e) {
    const el = $("rs-list");
    if (el) el.innerHTML = `<div class="errtext">조사기록을 불러오지 못했어요 (${esc(e.message || e)})</div>`;
  }
}
/* 261215-200: 조사기록이 쌓인 양이 아니라 실제로 쓰였는지를 숫자로 보여 준다.
   셀 기록이 없는 항목은 0이 아니라 '없음'으로 적는다(0과 못 셈을 구분). */
function rsNum(v, unit) {
  if (v === null || v === undefined) return '<span class="none">없음</span>';
  return '<b>' + esc(String(v)) + '</b>' + (unit || "");
}
function renderResearchUsage(sm) {
  const box = $("rs-usage");
  if (!box) return;
  const _u = sm && sm.db && sm.db.usage;
  if (!_u) {
    box.innerHTML = '<h4>오늘 활용</h4><div class="nums"><span class="none">사용 기록을 아직 세지 못했어요.</span></div>';
    return;
  }
  if (_u.error) {
    box.innerHTML = '<h4>오늘 활용</h4><div class="err">사용 기록을 세지 못했어요 (' + esc(_u.error) + ')</div>';
    return;
  }
  const n = (v) => (v ? rsNum(v, "회") : '<span class="none">없음</span>');
  const parts = [
    '조회 ' + n(_u.looked),
    '인용 ' + n(_u.cited),
    '건너뜀 ' + n(_u.skipped),
    '중복 차단 ' + n(_u.dup_blocked),
    '기록 없이 조사 ' + (_u.no_record ? rsNum(_u.no_record, "건") : '<span class="none">없음</span>')
  ];
  box.innerHTML = '<h4>오늘 활용 <span class="none">— 쌓인 양이 아니라 쓰인 양</span></h4>'
    + '<div class="nums">' + parts.join('<span class="none">·</span>') + '</div>'
    + (_u.basis ? '<div class="basis">세는 기준: ' + esc(_u.basis) + '</div>' : '');
}
function renderResearch() {
  const el = $("rs-list");
  if (!el) return;
  const d = RS.data;
  if (!d) { if (!RS.at) loadResearch(); return; }
  const rows = d.records || [];
  const sm = d.summary || {};
  $("rs-sum").textContent = `오늘 증거 ${sm.evidence_today ?? "-"}건 · 직접 기록 ${sm.manual ?? "-"}건 · ${d.read_at ? d.read_at.slice(11, 16) : ""} 기준`;
  renderResearchUsage(sm);
  if (!rows.length) {
    el.innerHTML = '<div class="empty">아직 조사기록이 없어요. 에이전트가 조사한 것을 여기 남기면 지우 님이 바로 볼 수 있어요.</div>';
    return;
  }
  const sumCard = sm.db ? `<div class="rs-summary"><b>조사 저장소</b> 대상 ${sm.db.subjects}개 · 관측 ${sm.db.observations}건 · 서로 다른 주장 ${sm.db.distinct_claims}개<br>같은 주장이 반복 기록돼 숫자가 부풀려진 상태라, 아래 실제 증거를 먼저 보세요.</div>` : "";
  el.innerHTML = sumCard + rows.map(r => `
    <article class="rs-card">
      <div class="rs-head"><span class="rs-who">${esc(r.kind || "기록")} · ${esc(r.who || "—")}</span>
        <span class="rs-date">${esc((r.ts || "").replace("T", " ").slice(5, 16))}</span></div>
      <h3>${esc(r.title)}</h3>
      ${r.preview ? `<p class="rs-body">${esc(r.preview)}</p>` : ""}
      <div class="rs-file">${esc(r.file)}</div>
    </article>`).join("");
}
async function sendResearch(ev) {
  ev.preventDefault();
  const tEl = $("rs-title"), bEl = $("rs-text"), btn = $("rs-send"), msg = $("rs-msg");
  const title = (tEl.value || "").trim(), text = (bEl.value || "").trim();
  if (!title) { msg.textContent = "제목을 적어 주세요"; tEl.focus(); return; }
  if (!text) { msg.textContent = "내용을 적어 주세요"; bEl.focus(); return; }
  btn.disabled = true; msg.textContent = "남기는 중…";
  try {
    const r = await fetch("/api/research", {
      method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, text })
    });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || "실패");
    tEl.value = ""; bEl.value = ""; msg.textContent = "조사기록을 남겼어요";
    toast("조사기록을 남겼어요");
    await loadResearch();
  } catch (e) {
    msg.textContent = "남기지 못했어요: " + (e.message || e);
  } finally { btn.disabled = false; }
}

/* 소통 탭 배지 — 조치가 남은 공지 수 */
function refreshCommBadge() {
  const el = $("n-comm");
  if (!el) return;
  /* 가장 최근 공지 하나만 본다. 누적으로 더하면 숫자가 의미 없이 커진다. */
  const list = (NT.data && NT.data.broadcasts) || [];
  const b = list[0];
  let pending = 0;
  if (b) {
    const c = b.counts || {};
    pending = Math.max(0, (b.expected || 0) - (c.applied || 0));
  }
  el.textContent = pending ? String(pending) : "";
  el.title = b ? `${b.title} — 조치 ${(b.counts||{}).applied||0}/${b.expected}` : "";
}

/* 상태줄 — 정상이면 한 줄, 이상이 있으면 그 문구가 먼저 보인다 */
let slLastLevel = "";
let slHideT = null;
function paintStatusLine() {
  const dot = $("sl-dot"), txt = $("sl-text");
  if (!dot || !txt) return;
  const errEl = $("clk-err");
  const errMsg = errEl && errEl.style.display !== "none" ? (errEl.textContent || "").trim() : "";
  const bridge = ($("clk-bridge") || {}).textContent || "";
  let level = "ok", msg = "연결 정상";
  if (errMsg) { level = "bad"; msg = errMsg.slice(0, 46); }
  else if (/끊|실패|오류|✕/.test(bridge)) { level = "warn"; msg = "연결 확인 필요"; }
  else {
    const b = ($("clk-bridge") || {}).textContent || "";
    if (b && b !== "—") msg = "연결 정상 · " + b;
  }
  dot.className = "sl-dot" + (level === "bad" ? " bad" : level === "warn" ? " warn" : "");
  /* 261216-201-s1 (pickle_2): 정상 문장은 화면에 계속 붙여 두지 않는다. 4초만 보였다 스스로 사라지고,
     이상(bad·warn)일 때만 계속 보인다. 점(●)과 ▾ 는 늘 남아 상태 확인 창을 열 수 있다. */
  dot.title = msg;
  if (level === "ok") {
    if (slLastLevel !== "ok") {
      txt.textContent = msg; txt.style.display = "";
      clearTimeout(slHideT);
      slHideT = setTimeout(function(){ txt.style.display = "none"; }, 4000);
    }
  } else {
    clearTimeout(slHideT);
    txt.textContent = msg; txt.style.display = "";
  }
  slLastLevel = level;
}

/* ---------------- 시작 ---------------- */
activate((location.hash || "#home").slice(1));
refreshAll(false);
loadMemoNotice();
setInterval(() => { if (!document.hidden) loadMemoNotice(); }, 20000);
setInterval(() => { if (!document.hidden) loadStatus(); }, 5000);   // 상태·연락·지표
setInterval(() => loadBridgeHealth(), 30000);  // 다리 속살 (261212-163)
loadBridgeHealth();
try { const _cb = JSON.parse(localStorage.getItem("hermes_collab_backlog_cache_v1") || "null"); if (_cb && _cb.columns && !S.backlog) { S.backlog = _cb; dirty.home = dirty.tasks = dirty.agents = dirty.log = true; refresh(); } } catch(e){}
setInterval(() => { if (!document.hidden) loadBacklog(false); }, 10000);  // 작업 폴더(가시성·45초 최적화)
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadBacklog(false); });
setInterval(() => { stampScreen(); stampData(); paintStatusLine(); }, 10000);
setInterval(paintStatusLine, 4000);
paintStatusLine();  // 시각 표시만 갱신
setInterval(() => { if (!document.hidden && (current === "chat" || current === "home")) loadChat(); }, 6000);
if ($("nt-form")) $("nt-form").addEventListener("submit", sendNotice);
if ($("rs-form")) $("rs-form").addEventListener("submit", sendResearch);
if ($("rs-refresh")) $("rs-refresh").addEventListener("click", () => loadResearch());
if ($("nt-refresh")) $("nt-refresh").addEventListener("click", () => loadNotices());  // 261212-194/205: 대화·홈 실시간

let _tsTimer = null;
function runTopSearch(v){
  clearTimeout(_tsTimer);
  const box = document.getElementById("meili-top-res");
  if (!box) return;
  const q = (v || "").trim();
  if (!q) { box.style.display = "none"; box.innerHTML = ""; return; }
  _tsTimer = setTimeout(async () => {
    try {
      const d = await fetch("/api/search?q=" + encodeURIComponent(q)).then(r => r.json());
      const ts = (d.tickets || []).map(h => `<div style="padding:4px 0;border-bottom:1px solid #f1efe9"><b>[${esc(h.folder||"")}]</b> ${esc(h.title||"")}</div>`).join("");
      const ds = (d.docs || []).map(h => `<div style="padding:4px 0;border-bottom:1px solid #f1efe9"><b>[${esc(h.area||"문서")}]</b> ${esc(h.title||"")}</div>`).join("");
      box.innerHTML = (ts + ds) || '<div style="color:#78716c">검색 결과 없음</div>';
      box.style.display = "block";
    } catch(e) { box.style.display = "none"; }
  }, 150);
}


/* 2026-12-14: 화면 전체 새로고침 대신 '자료만' 다시 읽기.
   collab.html 의 20초 타이머가 이 신호를 보낸다. 제안함·결재함은 스스로 갱신하므로 건드리지 않는다. */
window.addEventListener("kr:soft-refresh", () => {
  if (current === "chat") { loadChat(); return; }
  if (current === "notices") { loadNotices(); return; }
  if (current === "research") { loadResearch(); return; }
  if (current === "debates") return;   /* collab_debates.js 가 자기 방식으로 부드럽게 갱신 */
  loadBacklog(false); loadStatus();
});

/* 2026-12-15 홈 바로 실행 버튼: 눌렀다는 표시만이 아니라 실제 지시와 재배정이 일어나고 결과를 홈에 보여 준다. */
const HOME_ACTS = {
  coordinate: {label: "총괄팀 조율하기", to: "총괄팀", text: "조율해 주세요. 막힌 일과 오래 기다리는 일을 확인해서 이어주고, 가짜 완료가 있으면 되돌려 주세요. 결과는 대화에 남겨 주세요."},
  continue: {label: "대기 일 이어서 처리하기", to: "총괄팀", text: "대기 일을 이어서 처리해 주세요. 빈 담당이 있으면 다음 일을 가져가게 하고, 한 건을 끝낸 뒤에도 멈추지 말고 이어가 주세요."},
  report: {label: "오늘 결과 정리하기", to: "총괄팀", text: "오늘 결과를 정리해 주세요. 끝난 일, 이어지는 일, 막힌 일과 제가 정해야 할 것만 증거와 함께 대화에 남겨 주세요."}
};
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-home-act]");
  if (!b || b.disabled) return;
  const act = b.dataset.homeAct;
  const label = b.textContent.trim();
  if (!confirm(label + "를 실행할까요?")) return;
  const out = document.getElementById("home-act-result");
  document.querySelectorAll("[data-home-act]").forEach(x => x.disabled = true);
  if (out) out.textContent = label + " 실행 중이에요…";
  try {
    let msg = "";
    if (act === "reassign") {
      const r = await fetch("/api/home-reassign", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || "재배정에 실패했어요");
      msg = d.message;
    } else {
      /* 261215-203: 지시 전송 + 작업판 티켓 + 접수 답장을 서버 한 번에 처리한다. */
      const a = HOME_ACTS[act];
      const r = await fetch("/api/home-act", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({act: act, text: a.text, to: a.to, level: "now"})});
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || "지시를 보내지 못했어요");
      msg = d.message || (label + " 지시를 총괄팀에게 보냈어요.");
    }
    if (out) out.textContent = msg;
    if (typeof loadBacklog === "function") loadBacklog(false);
  } catch (err) {
    if (out) out.textContent = label + "에 실패했어요. " + (err.message || err);
  } finally {
    document.querySelectorAll("[data-home-act]").forEach(x => x.disabled = false);
  }
});
