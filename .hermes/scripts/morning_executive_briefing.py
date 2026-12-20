#!/usr/bin/env python3
"""
morning_executive_briefing.py — Daily 08:30 Hermes Executive Morning Briefing.
Sends a consolidated morning report to Telegram and keeps a copy on the NAS
pickle mailbox (/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/브리핑/YYYY-MM-DD_모닝브리핑.txt)
so Pickle can read it out in the morning.

Usage:
  python3 morning_executive_briefing.py            # build + save + send Telegram
  python3 morning_executive_briefing.py --no-send  # build + save only (dry run)
"""

import html as html_lib
import json
import logging
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS_DIR = HERMES_HOME / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

logger = logging.getLogger("morning_briefing")

NAS_ROOT = Path("/mnt/nas_10tb/hermes")
NAS_BRIEFING_DIR = NAS_ROOT / "04_에이전트_협업" / "03_보고서_리서치" / "브리핑"
# 2026-12-16 키링2 (261216-78): 토큰 정본은 ~/.hermes/.env 하나. 옛 사본 경로 상수는 지웠다.
BRIDGE_EVENTS_URL = "http://127.0.0.1:8090/events"



def _fetch_channel_3lines(conn, hours: int = 24, limit: int = 3) -> list[str]:
    channels = [
        ("자산제곱", ["assets_x2"]),
        ("차분남", ["chavoonnam", "3431183638"]),
        ("코봉", ["cobong_edu", "cobong_brother", "cobongbro7"]),
        ("지텐", ["jiten", "jiten_edu"]),
    ]
    noise = re.compile(
        r"(광고문의|레퍼럴|가입링크|가입\s*이벤트|만원챌린지|전용\s*링크|파트너스\s*코드|"
        r"리마인드|익절하세요|교육방 알림톡|CVD 구매|Powered by Material|"
        r"무료입장|선착순|타점방|코봉단은 했습니다|손절은?\s*(아직\s*)?0번|시드\s*\d+\s*%)"
    )
    picked = []
    with conn.cursor() as cur:
        for ch_name, unames in channels:
            cur.execute(
                "SELECT content, created_at FROM raw_messages WHERE channel_username = ANY(%s) AND created_at > now() - (%s || ' hours')::interval ORDER BY created_at DESC LIMIT 20",
                (unames, str(hours)),
            )
            for content, created in cur.fetchall():
                txt = re.sub(r"\s+", " ", (content or "")).strip()
                txt_no_url = re.sub(r"https?://\S+", "", txt).strip()
                if len(txt_no_url) < 40 or noise.search(txt):
                    continue
                snippet = txt_no_url[:80].rstrip(" ,·") + ("…" if len(txt_no_url) > 80 else "")
                picked.append((created, ch_name, snippet))
                break
    picked.sort(key=lambda x: x[0], reverse=True)
    return [f"• <b>[{ch}]</b> {html_lib.escape(sn)}" for _, ch, sn in picked[:limit]]


def _load_today_price_levels() -> list[str]:
    brief_json = NAS_ROOT / "02_투자_자산" / "브리프" / "latest.json"
    if not brief_json.is_file():
        return []
    try:
        data = json.loads(brief_json.read_text(encoding="utf-8"))
        out = []
        for row in (data.get("rows") or [])[:6]:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) >= 5:
                out.append(f"• <b>{html_lib.escape(cells[0])}</b> {html_lib.escape(cells[1])} (지지/저항: {html_lib.escape(cells[4])})")
        return out
    except Exception:
        return []


def build_briefing() -> str:
    from system_status_snapshot import get_system_metrics, get_service_status
    from telegram_commands import handle as handle_tqqq

    now_date = time.strftime("%Y년 %m월 %d일 (%a)")
    sys_m = get_system_metrics()
    svc_s = get_service_status()

    # Health evaluation
    overall_ok = (len(svc_s["failed_units"]) == 0) and (sys_m["nas_mounted"]) and svc_s["proxy_ok"]
    badge = "🟢 최상 (All Clean)" if overall_ok else "⚠️ 일부 주의 필요"

    nas_txt = f"정상 (여유 {sys_m['nas_free_tb']} TB)" if sys_m["nas_mounted"] else "❌ 마운트 끊김!"
    proxy_txt = f"정상 ({svc_s['nvidia_keys']}개 키)" if svc_s["proxy_ok"] else "❌ 비정상"

    lines = [
        f"☀️ <b>[Hermes 모닝 익제큐티브 브리핑]</b>",
        f"📅 {now_date}",
        f"컨디션: <b>{badge}</b>",
        "",
        "📊 <b>시스템 인프라</b>",
        f"• 서버 리소스: CPU {sys_m['cpu_pct']}% | RAM {sys_m['mem_used_gb']}G/{sys_m['mem_total_gb']}G ({sys_m['mem_pct']}%)",
        f"• 로컬 SSD: 여유 {sys_m['disk_free_gb']} GB ({100 - sys_m['disk_pct']:.1f}% 남음)",
        f"• 10TB NAS: {nas_txt}",
        "",
        "🤖 <b>에이전트 & 서비스</b>",
        f"• 텔레그램 봇: {svc_s['active_bots_count']}/{svc_s['total_bots_count']}대 정상 가동",
        f"• LLM 프록시: {proxy_txt}",
        f"• 실패 서비스: {'0건 (이상 무)' if not svc_s['failed_units'] else '🚨 ' + ', '.join(svc_s['failed_units'])}",
    ]

    # Add TQQQ snippet if available
    try:
        tqqq_res = handle_tqqq("/tqqq")
        if tqqq_res and "알 수 없는" not in tqqq_res:
            lines.append("")
            lines.append("📈 <b>투자 시그널 요약</b>")
            for tline in tqqq_res.splitlines():
                if tline.startswith("["):
                    continue
                lines.append(f"• {tline}")
    except Exception:
        pass

    # Add Google News latest headlines if available
    try:
        import psycopg2
        db_env = {}
        env_path = HERMES_HOME / "runtime/config/db5434.env"
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                for eline in f:
                    eline = eline.strip()
                    if eline and not eline.startswith("#") and "=" in eline:
                        k, v = eline.split("=", 1)
                        db_env[k] = v
        conn = psycopg2.connect(
            host=db_env.get("DB_HOST", "127.0.0.1"),
            port=db_env.get("DB_PORT", "5434"),
            dbname=db_env.get("DB_NAME", "hermes"),
            user=db_env.get("DB_USER", "hermes"),
            password=db_env.get("DB_PASSWORD", "")
        )
        with conn.cursor() as cur:
            cur.execute("""
                SELECT e.summary, rn.url
                FROM events e 
                JOIN raw_news rn ON rn.id::text = e.source_id 
                WHERE rn.source_type = 'google_news'
                  AND e.is_fact IS TRUE
                  AND coalesce(e.confidence, 0) >= 0.75
                  AND e.summary NOT LIKE '%의혹%'
                  AND e.summary NOT LIKE '%스파이%'
                  AND e.summary NOT LIKE '%혼외%'
                ORDER BY e.id DESC LIMIT 3;
            """)
            grows = cur.fetchall()
            if grows:
                lines.append("")
                lines.append("🌐 <b>외신 & 증시 핵심 헤드라인</b>")
                for gr in grows:
                    summary_text = html_lib.escape(html_lib.unescape(gr[0]), quote=False)
                    url = gr[1]
                    if url and (url.startswith("http://") or url.startswith("https://")):
                        lines.append(f'• {summary_text} (<a href="{html_lib.escape(url)}">원문</a>)')
                    else:
                        lines.append(f"• {summary_text}")
        try:
            ch3 = _fetch_channel_3lines(conn)
            if ch3:
                lines.append("")
                lines.append("📡 <b>지난 24시간 4대 채널 핵심 3줄</b>")
                lines.extend(ch3)
        except Exception:
            pass
        conn.close()
    except Exception:
        pass

    try:
        lv_lines = _load_today_price_levels()
        if lv_lines:
            lines.append("")
            lines.append("🎯 <b>오늘 체크할 가격대 (6종목)</b>")
            lines.extend(lv_lines)
    except Exception:
        pass

    # 261217-9904: 구조 건강검진(X-ray) 요약 — 아침 브리핑에 2~3줄로 보인다
    try:
        _xp = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/구조_건강검진_오늘.md")
        if _xp.is_file():
            _xt = _xp.read_text(encoding="utf-8", errors="replace").splitlines()
            _rows = [l for l in _xt if l.startswith("| ①") or l.startswith("| ②") or l.startswith("| ③") or l.startswith("| ④")]
            if _rows:
                lines.append("")
                lines.append("🩻 <b>구조 건강검진 오늘</b>")
                for _r in _rows:
                    _c = [x.strip() for x in _r.strip().strip("|").split("|")]
                    if len(_c) >= 2:
                        lines.append("• %s: %s" % (_c[0], _c[1]))
    except Exception:
        pass

    lines.append("")
    lines.append("💡 <i>상세 상태: <code>/status</code> | 무한매수: <code>/infinite</code> | VR: <code>/vr</code></i>")

    return "\n".join(lines)


def briefing_to_text(briefing: str) -> str:
    """텔레그램 HTML 브리핑을 사람과 피클이 그대로 읽을 수 있는 평문으로 바꾼다."""
    text = re.sub(r'<a href="([^"]+)">([^<]*)</a>', lambda m: f"{m.group(2)}({m.group(1)})", briefing)
    text = re.sub(r"</?(b|i|code|pre|u|s|strong|em)>", "", text)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html_lib.unescape(text)


def save_to_nas(briefing: str, day: str | None = None) -> Path | None:
    """NAS 피클 우편함에 오늘자 브리핑 사본을 남긴다 (txt=평문, html=텔레그램 원문)."""
    day = day or time.strftime("%Y-%m-%d")
    if not os.path.ismount(str(NAS_ROOT.parent)):
        # NAS가 안 붙어 있으면 로컬 디스크에 조용히 쓰지 않는다
        logger.warning("NAS(%s)가 마운트되어 있지 않아 브리핑 사본 저장을 건너뜀", NAS_ROOT.parent)
        return None
    try:
        NAS_BRIEFING_DIR.mkdir(parents=True, exist_ok=True)
        target = NAS_BRIEFING_DIR / f"{day}_모닝브리핑.txt"
        target.write_text(briefing_to_text(briefing).rstrip() + "\n", encoding="utf-8")
        target.with_suffix(".html").write_text(briefing.rstrip() + "\n", encoding="utf-8")
        logger.info("NAS 브리핑 저장 완료: %s", target)
        return target
    except Exception as e:
        logger.warning("NAS 브리핑 저장 실패: %s", e)
        return None


def _bridge_token() -> str | None:
    # 2026-12-16 키링2 (261216-78): 토큰은 ~/.hermes/.env 한 곳에서만 읽는다.
    # 옛 pickle_bridge.env 사본은 값이 갈려 사고를 냈다.
    try:
        from hermes_secrets import bridge_token as _bt
        return _bt()
    except Exception as e:
        logger.warning("브리지 토큰을 읽지 못했습니다: %s", e)
        return os.environ.get("PICKLE_BRIDGE_TOKEN")


def record_event(path: Path | None, day: str, sent: bool) -> None:
    """피클·키링이 같이 읽는 브리지 /events에 이번 브리핑 실행을 남긴다 (실패해도 무시)."""
    token = _bridge_token()
    if not token:
        logger.info("PICKLE_BRIDGE_TOKEN 없음 -> /events 기록 생략")
        return
    try:
        rel = str(path.relative_to(NAS_ROOT)) if path else ""
    except Exception:
        rel = str(path) if path else ""
    payload = {
        "source": "hermes",
        "task": f"모닝 브리핑 {day}",
        "status": "done" if path else "failed",
        "summary": ("08:30 모닝 브리핑 생성 + 텔레그램 " + ("발송" if sent else "미발송(--no-send)") +
                    " + NAS 04_에이전트_협업/03_보고서_리서치/브리핑 저장"),
        "files": [rel] if rel else [],
    }
    try:
        req = urllib.request.Request(
            BRIDGE_EVENTS_URL,
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=5) as f:
            f.read(200)
        logger.info("/events 기록 완료")
    except Exception as e:
        logger.warning("/events 기록 실패(무시): %s", e)


def main(argv=None) -> int:
    import subprocess
    argv = sys.argv[1:] if argv is None else argv
    no_send = "--no-send" in argv
    day = time.strftime("%Y-%m-%d")

    briefing = build_briefing()
    print(briefing)

    saved = save_to_nas(briefing, day)
    record_event(saved, day, sent=not no_send)

    if no_send:
        logger.info("--no-send: 텔레그램 발송 생략")
    else:
        alert_script = SCRIPTS_DIR / "send_telegram_alert.py"
        subprocess.run([sys.executable, str(alert_script), briefing], capture_output=True, text=True, timeout=15)

    # Auto-complete daily briefing quest and update monthly growth snapshot in Life RPG
    try:
        from services.runtime.dashboard.server import _fitness_connection
        from services.runtime.dashboard import life_rpg
        conn = _fitness_connection()
        try:
            life_rpg.init_rpg_schema(conn)
            life_rpg.auto_complete_quests_by_metric(conn, "briefing")
            life_rpg.record_growth_snapshot_monthly(conn)
        finally:
            conn.close()
    except Exception as e:
        logger.warning("Life RPG briefing quest / snapshot auto-update skipped: %s", e)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
