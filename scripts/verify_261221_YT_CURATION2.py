#!/usr/bin/env python3
import json, subprocess, sys, os
sys.path.insert(0, '/home/fred9303/.hermes/scripts')
import importlib
ysf = importlib.import_module('yt_signal_filter')

# 1) 셀프테스트: 필터 판정 5건
g = dict(ysf.DEFAULT_GLOBAL)
ax = {"required_signal_keywords": ysf.DEFAULT_AXIS_SIGNALS["invest_pension_chart"]}
ch = {"cat": "투자"}
cases = [
    ({"title": "TQQQ 무한매수 VR 리밸런싱 전략", "duration_sec": 900}, True),
    ({"title": "오늘 브이로그", "duration_sec": 900}, False),
    ({"title": "짧은 쇼츠", "duration_sec": 40, "is_short": True}, False),
    ({"title": "3시간 라이브", "duration_sec": 10800}, False),
    ({"title": "그냥 잡담", "duration_sec": 900}, False),
]
for v, want in cases:
    ok, why = ysf.evaluate_video_zero_token(v, ch, ax, g, [])
    assert ok == want, (v["title"], ok, why)
print("SELFTEST 5/5 OK")

# 2) 롤백 스위치
assert ysf.curation_v2_enabled() is True
os.environ["YT_CURATION_V2"] = "0"
assert ysf.curation_v2_enabled() is False
del os.environ["YT_CURATION_V2"]
print("ROLLBACK_SWITCH OK")

# 3) yt_rss_watch 연동 확인
src = open('/home/fred9303/.hermes/scripts/yt_rss_watch.py', encoding='utf-8').read()
assert 'yt_signal_filter' in src and 'filter_dropped_count' in src
print("RSS_HOOK OK")

# 4) 4분류 정본 + 배당도사 제외 + 채널 ID 보정
core = json.load(open('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_watch_channels_core.json', encoding='utf-8'))
cats = {x.get('cat') for x in core}
for need in ('투자', '공부', 'AI·테크', '시사·독서'):
    assert need in cats, need
assert not any('배당도사' in x.get('title','') for x in core)
by = {x.get('title'): x for x in core}
assert by['게으른개미의 잃지 않는 가치투자'].get('channel_id') == 'UCq1NtszLYJ6t1vEmkOINVvg'
assert by['닥치고공기업'].get('channel_id') == 'UChNXgmO-XL3GJDr_QlAxYjg'
print("CORE 4CAT OK", len(core))
print("YT_CURATION2_VERIFY_PASS")
