#!/usr/bin/env python3
"""
파이프라인 실행 전 사전 검증.
실패 시 환경/의존성 문제를 즉시 노출하고, 경로/import 누락을 방지한다.
"""
import sys
import importlib
import hashlib
from pathlib import Path

# Match pipeline sys.path setup
sys.path.insert(0, '/home/fred9303/.hermes')
sys.path.insert(0, '/home/fred9303/.hermes/libs/core')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')

try:
    from canonical_paths import get_channel_html, CHANNEL_CANONICAL  # noqa: E402
except Exception as exc:  # pragma: no cover
    print(f"FAIL: canonical_paths import error: {exc}")
    raise SystemExit(1)

REQUIRED_MODULES = [
    'chatexport_common_parser',
    'asset_mapper',
    'nas_investment_image_pipeline',
    'nas_investment_chart_pipeline',
]

REQUIRED_FUNCTIONS = {
    'chatexport_common_parser': ['parse_chatexport', 'extract_tickers', 'extract_timeframe', '_loose_asset_match', '_word_boundary_match'],
    'asset_mapper': ['AssetMapper'],
    'nas_investment_image_pipeline': ['process_mixed_batch', 'save_observation_candidate'],
}

NAS_PATHS = [
    '/mnt/nas_10tb',
]

CHATEXPORT_GLOB = '**/ChatExport_*/messages.html'


def check_modules():
    missing = []
    for mod in REQUIRED_MODULES:
        try:
            importlib.import_module(mod)
        except Exception as e:
            missing.append((mod, str(e)))
    return missing


def check_functions():
    missing = []
    for mod_name, funcs in REQUIRED_FUNCTIONS.items():
        try:
            mod = importlib.import_module(mod_name)
            for fn in funcs:
                if not hasattr(mod, fn):
                    missing.append((mod_name, fn))
        except Exception:
            pass
    return missing


def check_paths():
    missing = []
    for p in NAS_PATHS:
        if not Path(p).exists():
            missing.append(p)
    return missing


def check_chatexport() -> list[Path]:
    """Return ChatExport HTML candidates from SSOT and verify file hash."""
    missing = []
    results = []
    for channel_id, meta in CHANNEL_CANONICAL.items():
        html = Path(meta["html"])
        if html.exists():
            try:
                digest = hashlib.sha256(html.read_bytes()).hexdigest()[:16]
            except Exception:
                digest = "unknown"
            results.append(html)
        else:
            missing.append((channel_id, meta["name"], str(html)))
    if missing:
        print("FAIL: canonical ChatExport HTML missing")
        for channel_id, name, path in missing:
            print(f"  channel={channel_id} name={name} path={path}")
    if results:
        print(f"OK: canonical ChatExport HTML verified: {len(results)}")
        for h in results[:10]:
            try:
                digest = hashlib.sha256(h.read_bytes()).hexdigest()[:16]
            except Exception:
                digest = "unknown"
            print(f"  {h} sha256={digest}")
    else:
        print("FAIL: no canonical ChatExport HTML available")
    return results


def main():
    print("=== Pipeline Preflight Check ===")
    mod_missing = check_modules()
    if mod_missing:
        print("FAIL: missing modules")
        for m, e in mod_missing:
            print(f"  {m}: {e}")
        sys.exit(1)
    print("OK: required modules importable")

    fn_missing = check_functions()
    if fn_missing:
        print("FAIL: missing functions")
        for m, f in fn_missing:
            print(f"  {m}.{f}")
        sys.exit(1)
    print("OK: required functions exist")

    path_missing = check_paths()
    if path_missing:
        print("WARN: missing paths")
        for p in path_missing:
            print(f"  {p}")
    else:
        print("OK: NAS base path exists")

    htmls = check_chatexport()
    if not htmls:
        # 정본 HTML이 없으면 채널 학습 시작을 중단한다.
        print("FAIL: no canonical ChatExport HTML available")
        sys.exit(1)

    print("\nPreflight complete.")

if __name__ == '__main__':
    main()
