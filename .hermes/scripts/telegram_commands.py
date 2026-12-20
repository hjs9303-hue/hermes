#!/usr/bin/env python3
"""
telegram_commands.py — Telegram 인터랙션 명령 핸들러.
지원:
  /status, /health - 서버 리소스, 봇, NAS 마운트 종합 진단
  /proxy           - LLM 프록시 및 API 키 건강도
  /clean           - 좀비 프로세스 및 stale 소켓/임시파일 정리
  /tqqq, /tqqq why, /tqqq history - 투자봇 판단
  /help            - 지원 명령어 목록
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

DECISIONS_DIR = Path(__file__).resolve().parent / "investment_decisions"
SCRIPTS_DIR = Path(__file__).resolve().parent


def _latest(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not data:
            return None
        return sorted(data, key=lambda x: x.get("datetime", ""), reverse=True)[0]
    except Exception:
        return None


def handle(command: str) -> str:
    cmd = command.strip().lower()

    if cmd in ("/status", "/health"):
        sys.path.insert(0, str(SCRIPTS_DIR))
        from system_status_snapshot import format_markdown_report
        return format_markdown_report()

    if cmd == "/proxy":
        import urllib.request
        try:
            with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=3) as r:
                data = json.loads(r.read())
                nv = data.get("nvidia", {})
                return (
                    f"🔌 <b>[LLM Proxy 상태]</b>\n"
                    f"• 상태: {'✅ 정상 (HEALTHY)' if nv.get('healthy') else '❌ 비정상'}\n"
                    f"• 활성 키: {nv.get('keys', 0)}개 등록\n"
                    f"• 진행 중 요청: {nv.get('in_flight', 0)}건\n"
                    f"• 429 쿨다운 키: {nv.get('keys_in_cooldown', 0)}건\n"
                    f"• 대기 큐: {nv.get('queue_depth', 0)}건"
                )
        except Exception as exc:
            return f"❌ Proxy 접속 실패: {exc}"

    if cmd == "/clean":
        clean_script = SCRIPTS_DIR / "autorun_zombie_cleanup.sh"
        try:
            res = subprocess.run(["bash", str(clean_script)], capture_output=True, text=True, timeout=15)
            log_file = Path.home() / ".hermes" / "logs" / "zombie_cleanup.log"
            last_line = ""
            if log_file.exists():
                lines = log_file.read_text().splitlines()
                if lines:
                    last_line = lines[-1]
            return f"🧹 <b>[시스템 청소 완료]</b>\n{last_line or res.stdout.strip() or '정상 완료'}"
        except Exception as exc:
            return f"❌ 청소 실행 실패: {exc}"

    if cmd == "/help":
        return (
            "📌 <b>[Hermes 지원 명령어 목록]</b>\n\n"
            "• <code>/status</code>, <code>/health</code> : 서버, 11개 봇, NAS 마운트 종합 진단\n"
            "• <code>/proxy</code> : LLM 프록시 및 API 키 상태 확인\n"
            "• <code>/clean</code> : 좀비 프로세스 및 임시 파일 청소\n"
            "• <code>/tqqq</code> : TQQQ 오늘 상태 및 시그널 종합\n"
            "• <code>/infinite</code> : 무한매수 V4 단독 현황\n"
            "• <code>/vr</code> : VR 리밸런싱 단독 시그널\n"
            "• <code>/tqqq why</code> : TQQQ 판단 이유\n"
            "• <code>/tqqq history</code> : 최근 판단 결과 이력"
        )

    market = _latest(DECISIONS_DIR / "market.json")
    infinite = _latest(DECISIONS_DIR / "infinite_buy.json")
    vr = _latest(DECISIONS_DIR / "vr_signal.json")

    if cmd in ("/infinite", "/무한매수"):
        if not infinite:
            return "무한매수 최근 판단 데이터가 없습니다."
        inf_judge = infinite.get("judgment")
        inf_t = infinite.get("T")
        inf_star = infinite.get("star_pct")
        if not inf_judge or inf_t is None or inf_star is None:
            raw_inf = (infinite.get("extra") or {}).get("raw", "")
            if raw_inf:
                import re
                m_j = re.search(r"종합 판단:\s*([^\n]+)", raw_inf)
                m_t = re.search(r"T:\s*([^\n]+)", raw_inf)
                m_s = re.search(r"별%:\s*([^\n]+)", raw_inf)
                if not inf_judge and m_j:
                    inf_judge = m_j.group(1).strip()
                if inf_t is None and m_t:
                    inf_t = m_t.group(1).strip()
                if inf_star is None and m_s:
                    inf_star = m_s.group(1).strip()
        star_str = f"{inf_star}%" if inf_star is not None and not str(inf_star).endswith("%") else (str(inf_star) if inf_star is not None else "-")
        reason = infinite.get("reason", "-")
        date_str = infinite.get("date", "-")
        return (
            f"📈 [무한매수 V4 현황]\n"
            f"• 기준일: {date_str}\n"
            f"• 판단: {inf_judge or '확인 필요'}\n"
            f"• 진행 차수: T={inf_t if inf_t is not None else '-'}\n"
            f"• 별 기준: {star_str}\n"
            f"• 사유: {reason}\n\n"
            f"💡 상세 시뮬레이션 및 분할 계산:\n"
            f"대시보드(포트 8082) 투자연구소 → [무한매수 V4]"
        )

    if cmd in ("/vr", "/리밸런싱"):
        if not vr:
            return "VR 리밸런싱 최근 판단 데이터가 없습니다."
        vr_judge = vr.get("judgment")
        vr_v = vr.get("V")
        if not vr_judge or vr_v is None:
            raw_vr = (vr.get("extra") or {}).get("raw", "")
            if raw_vr:
                import re
                m_vj = re.search(r"종합 판단:\s*([^\n]+)", raw_vr)
                m_v = re.search(r"V:\s*([^\s]+)", raw_vr)
                if not vr_judge and m_vj:
                    vr_judge = m_vj.group(1).strip()
                if vr_v is None and m_v:
                    vr_v = m_v.group(1).strip()
        reason = vr.get("reason", "-")
        date_str = vr.get("date", "-")
        return (
            f"⚖️ [VR 리밸런싱 현황]\n"
            f"• 기준일: {date_str}\n"
            f"• 시그널: {vr_judge or '확인 필요'}\n"
            f"• 현재 V값: {vr_v if vr_v is not None else '-'}\n"
            f"• 사유: {reason}\n\n"
            f"💡 TQQQ·SOXL 수량별 리밸런싱 계산:\n"
            f"대시보드(포트 8082) 투자연구소 → [VR 리밸런싱]"
        )

    if cmd == "/tqqq":
        lines = ["[TQQQ 오늘 상태]"]
        if market:
            m_judge = market.get("judgment")
            m_score = (market.get("scores") or {}).get("total")
            if m_judge:
                score_str = f" ({m_score}점)" if m_score is not None else ""
                lines.append(f"일반: {m_judge}{score_str}")

        if infinite:
            inf_judge = infinite.get("judgment")
            inf_t = infinite.get("T")
            inf_star = infinite.get("star_pct")
            # fallback to extra.raw if top-level fields are missing
            if not inf_judge or inf_t is None or inf_star is None:
                raw_inf = (infinite.get("extra") or {}).get("raw", "")
                if raw_inf:
                    import re
                    m_j = re.search(r"종합 판단:\s*([^\n]+)", raw_inf)
                    m_t = re.search(r"T:\s*([^\n]+)", raw_inf)
                    m_s = re.search(r"별%:\s*([^\n]+)", raw_inf)
                    if not inf_judge and m_j:
                        inf_judge = m_j.group(1).strip()
                    if inf_t is None and m_t:
                        inf_t = m_t.group(1).strip()
                    if inf_star is None and m_s:
                        inf_star = m_s.group(1).strip()

            parts = []
            if inf_t is not None:
                parts.append(f"T={inf_t}")
            if inf_star is not None:
                star_str = f"{inf_star}%" if not str(inf_star).endswith("%") else str(inf_star)
                parts.append(f"별%={star_str}")
            detail_str = f" / {' / '.join(parts)}" if parts else ""
            if inf_judge:
                lines.append(f"무한매수: {inf_judge}{detail_str}")

        if vr:
            vr_judge = vr.get("judgment")
            vr_v = vr.get("V")
            if not vr_judge or vr_v is None:
                raw_vr = (vr.get("extra") or {}).get("raw", "")
                if raw_vr:
                    import re
                    m_vj = re.search(r"종합 판단:\s*([^\n]+)", raw_vr)
                    m_v = re.search(r"V:\s*([^\s]+)", raw_vr)
                    if not vr_judge and m_vj:
                        vr_judge = m_vj.group(1).strip()
                    if vr_v is None and m_v:
                        vr_v = m_v.group(1).strip()

            v_str = f" / V={vr_v}" if vr_v is not None else ""
            if vr_judge:
                lines.append(f"VR: {vr_judge}{v_str}")

        return "\n".join(lines)

    if cmd == "/tqqq why":
        lines = ["[판단 이유]"]
        if market:
            lines.append(f"일반: {market.get('reason')}")
        if infinite:
            lines.append(f"무한매수: {infinite.get('reason')}")
        if vr:
            lines.append(f"VR: {vr.get('reason')}")
        return "\n".join(lines)

    if cmd == "/tqqq history":
        lines = ["[최근 판단 결과]"]
        for name, path in [("일반", DECISIONS_DIR / "market.json"), ("무한매수", DECISIONS_DIR / "infinite_buy.json"), ("VR", DECISIONS_DIR / "vr_signal.json")]:
            data = []
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            lines.append(f"{name}:")
            for item in data[-3:]:
                lines.append(f"  {item.get('date')} / {item.get('judgment')}")
        return "\n".join(lines)

    return f"알 수 없는 명령: {command}\n/help 를 입력해 지원 명령어를 확인하세요."


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "/status"
    print(handle(cmd))
