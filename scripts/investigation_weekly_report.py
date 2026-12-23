#!/usr/bin/env python3
"""Generate a human-readable weekly investigation efficiency report."""
import json
from pathlib import Path
from investigation_metrics_report import summarize

HOME = Path(__file__).resolve().parents[1]
REPORT = HOME / 'runtime/metrics/investigation_weekly_report.md'


def main() -> int:
    data = summarize()
    rate = data.get('lookup_hit_rate')
    rate_text = '측정 불가' if rate is None else f'{rate * 100:.1f}%'
    lines = [
        '# Hermes 조사지도 주간 운영 리포트',
        '',
        f"- 기준 시각: {data['generated_at']}",
        f"- 분석 기간: 최근 {data['window_days']}일",
        f"- 전체 기록: {data['rows']}건",
        f"- 실제 조사 요청: {data['active_requests']}건",
        f"- 조사지도 검색 성공: {data['hit_requests']}건",
        f"- 조사지도 활용률: {rate_text}",
        f"- 재사용 후보 문서: {data['selected_documents']}개",
        f"- 후보 문서량: {data['document_bytes']} bytes",
        f"- 저활용 경고: {'있음' if data['low_usage_warning'] else '없음'}",
        '',
        '## 운영 판단',
        '',
        '- 원시 사용자 요청과 문서 본문은 저장하지 않는다.',
        '- 활용률이 낮으면 다음 유지보수에서 봇별 조사 경로를 점검한다.',
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(str(REPORT))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
