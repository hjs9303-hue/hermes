#!/usr/bin/env python3
"""운영 환경 사전 확인 스크립트.
코드 수정 전 실행하여 환경 불일치를 조기에 발견.
"""
import os
import sys
from pathlib import Path

REQUIRED = {
    'HERMES_HOME': str(Path.home() / '.hermes'),
    'PYTHONPATH': str(Path.home() / '.hermes'),
}

def check_env() -> dict:
    result = {}
    for key, expected in REQUIRED.items():
        actual = os.environ.get(key, '')
        result[key] = {
            'expected': expected,
            'actual': actual,
            'ok': actual == expected,
        }
    return result

def check_deps() -> dict:
    result = {}
    for mod in ['httpx', 'psycopg2']:
        try:
            __import__(mod)
            result[mod] = 'ok'
        except ImportError:
            result[mod] = 'missing'
    # PIL은 선택적 (이미지 분석에 사용 가능하지만 필수는 아님)
    try:
        __import__('PIL')
        result['PIL'] = 'ok'
    except ImportError:
        result['PIL'] = 'missing (optional)'
    return result

def check_proxy() -> dict:
    url = os.environ.get('HERMES_LLM_PROXY_URL', 'http://localhost:18081/v1/chat/completions')
    return {'proxy_url': url}

def check_asset_mapper() -> dict:
    try:
        sys.path.insert(0, '/home/fred9303/.hermes/libs/core')
        from asset_mapper import AssetMapper, TICKER_MAP
        return {'status': 'ok', 'tickers': len(TICKER_MAP)}
    except Exception as e:
        return {'status': 'error', 'msg': str(e)}

if __name__ == '__main__':
    import json
    report = {
        'env': check_env(),
        'deps': check_deps(),
        'proxy': check_proxy(),
        'asset_mapper': check_asset_mapper(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # 실패 시 exit 1
    failed = [
        k for k, v in report.get('env', {}).items() if not v.get('ok')
    ] + [
        k for k, v in report.get('deps', {}).items()
        if v != 'ok' and '(optional)' not in v
    ] + [
        k for k, v in report.get('asset_mapper', {}).items()
        if k == 'status' and v != 'ok'
    ]
    if failed:
        print(f'FAIL: {failed}', file=sys.stderr)
        sys.exit(1)
    print('PASS')
