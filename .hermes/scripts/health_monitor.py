#!/usr/bin/env python3
"""주기적 헬스체크 & 알림 데몬"""
import requests
import time
import json
import sys
sys.path.insert(0, "/home/fred9303/.hermes")
from libs.core.notification import send_alert, LEVEL_OPS, LEVEL_CRITICAL
from datetime import datetime, timezone, timedelta

DASHBOARD_URL = "http://127.0.0.1:8082"

def check_dashboard():
    try:
        r = requests.get(f"{DASHBOARD_URL}/health", timeout=5)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except Exception as e:
        return False

def check_bots_health():
    try:
        r = requests.get(f"{DASHBOARD_URL}/api/bots/health", timeout=10)
        data = r.json()
        if data.get("status") != "success":
            return False, ["API 오류"]
        
        unhealthy = []
        for svc_id, info in data.get("bridges", {}).items():
            if not info.get("active"):
                unhealthy.append(f"{info['name']} 중지됨")
            if info.get("memory_mb", 0) > 2048:
                unhealthy.append(f"{info['name']} 메모리 높음 ({info['memory_mb']}MB)")
            if info.get("cpu_percent", 0) > 80:
                unhealthy.append(f"{info['name']} CPU 높음 ({info['cpu_percent']:.1f}%)")
        
        if not data.get("gateway", {}).get("active"):
            unhealthy.append("게이트웨이 중지됨")
            
        return len(unhealthy) == 0, unhealthy
    except Exception as e:
        return False, [str(e)]

def check_quota():
    try:
        r = requests.get(f"{DASHBOARD_URL}/api/bots/quota", timeout=10)
        data = r.json()
        if data.get("status") != "success":
            return False, ["API 오류"]
        
        alerts = []
        for name, info in data.get("bots", {}).items():
            if info.get("status") in ("warning", "critical", "cooldown"):
                pct = info["week"]["pct_used"]
                alerts.append(f"{name}: 주간 {pct:.1f}% ({info['status']})")
        return len(alerts) == 0, alerts
    except Exception as e:
        return False, [str(e)]

def main():
    print(f"[{datetime.now()}] 헬스체크 모니터 시작 (텔레그램 알림 연동)")
    last_alert = {}
    
    # 시작 알림
    send_alert(LEVEL_OPS, "health", "🟢 헤르메스 헬스체크 모니터 시작됨")
    
    while True:
        try:
            # 1. 대시보드 생존 확인
            if not check_dashboard():
                send_alert(LEVEL_CRITICAL, "health", "🚨 대시보드 응답 없음!")
            
            # 2. 봇 헬스체크
            healthy, issues = check_bots_health()
            if not healthy:
                for issue in issues:
                    key = f"bot_{issue}"
                    if key not in last_alert or (datetime.now() - last_alert[key]).seconds > 3600:
                        send_alert(LEVEL_OPS, "health", f"⚠️ 봇 이슈: {issue}")
                        last_alert[key] = datetime.now()
            
            # 3. 쿼터 체크
            healthy, alerts = check_quota()
            if not healthy:
                for alert in alerts:
                    key = f"quota_{alert}"
                    if key not in last_alert or (datetime.now() - last_alert[key]).seconds > 7200:
                        send_alert(LEVEL_OPS, "health", f"📊 쿼터 알림: {alert}")
                        last_alert[key] = datetime.now()
            
        except Exception as e:
            print(f"모니터 에러: {e}")
            send_alert(LEVEL_CRITICAL, "health", f"💥 헬스체크 모니터 예외: {e}")
        
        time.sleep(300)  # 5분마다

if __name__ == "__main__":
    main()