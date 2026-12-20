#!/usr/bin/env python3
"""NVIDIA 모델 목록 자동 동기화 스크립트"""
import json
import os
import sys
import yaml
from pathlib import Path
from datetime import datetime

# Hermes profile 경로
PROFILE_DIR = Path.home() / ".hermes" / "profiles" / "jiwoo_hermes_bot"
BOT_CONFIG = Path.home() / ".hermes" / "resources" / "config" / "bots" / "jiwoo_hermes_bot.yaml"
CACHE_FILE = PROFILE_DIR / "provider_models_cache.json"

# 사용할 NVIDIA 모델 후보 (우선순위 순)
NVIDIA_CANDIDATES = [
    "google/gemma-4-31b-it",
    "meta/llama-3.2-11b-vision-instruct",
    "deepseek-ai/deepseek-v4-flash-0731",
    "google/gemma-3-12b-it",
    "google/gemma-3-4b-it",
]

def load_nvidia_models():
    """NVIDIA provider_models_cache.json에서 모델 목록 로드"""
    if not CACHE_FILE.exists():
        print(f"❌ 캐시 파일 없음: {CACHE_FILE}")
        return []
    
    with open(CACHE_FILE, 'r') as f:
        data = json.load(f)
    
    nvidia_models = []
    if 'nvidia' in data and 'models' in data['nvidia']:
        raw = data['nvidia']['models']
        if isinstance(raw, list):
            for m in raw:
                if isinstance(m, str):
                    nvidia_models.append(m)
                elif isinstance(m, dict):
                    nvidia_models.append(m.get('id') or m.get('model') or '')
            nvidia_models = [m for m in nvidia_models if m]
    
    return nvidia_models

def verify_models(available_models):
    """현재 MOA reference_models가 실제로 사용 가능한지 검증"""
    issues = []
    
    for path in [PROFILE_DIR / "config.yaml", BOT_CONFIG]:
        if not path.exists():
            continue
        
        with open(path, 'r') as f:
            config = yaml.safe_load(f)
        
        moa = config.get('moa', {})
        refs = moa.get('reference_models', [])
        
        for ref in refs:
            if ref.get('provider') == 'nvidia':
                model_id = ref.get('model', '')
                # 모델 ID 정규화 (google/ 제거)
                model_short = model_id.split('/')[-1] if '/' in model_id else model_id
                
                # 사용 가능한 모델 목록에서 확인
                found = any(
                    model_short in avail or avail in model_short
                    for avail in available_models
                )
                
                if not found:
                    issues.append({
                        'file': str(path),
                        'model': model_id,
                        'status': 'MISSING'
                    })
    
    return issues

def sync_models(available_models):
    """사용 가능한 모델로 자동 교체"""
    changes = []
    
    for path in [PROFILE_DIR / "config.yaml", BOT_CONFIG]:
        if not path.exists():
            continue
        
        with open(path, 'r') as f:
            config = yaml.safe_load(f)
        
        moa = config.get('moa', {})
        refs = moa.get('reference_models', [])
        
        new_refs = []
        replaced = False
        
        for ref in refs:
            if ref.get('provider') == 'nvidia':
                model_id = ref.get('model', '')
                model_short = model_id.split('/')[-1] if '/' in model_id else model_id
                
                # 사용 가능한 모델인지 확인
                found_idx = None
                for i, candidate in enumerate(NVIDIA_CANDIDATES):
                    candidate_short = candidate.split('/')[-1]
                    if candidate_short == model_short or candidate == model_id:
                        found_idx = i
                        break
                
                if found_idx is not None:
                    # 현재 모델이 후보 목록에 있으면 사용 가능한지 확인
                    if any(
                        NVIDIA_CANDIDATES[found_idx].split('/')[-1] in avail or avail in NVIDIA_CANDIDATES[found_idx].split('/')[-1]
                        for avail in available_models
                    ):
                        new_refs.append(ref)
                    else:
                        # 다음 사용 가능한 모델 찾기
                        for candidate in NVIDIA_CANDIDATES[found_idx:]:
                            candidate_short = candidate.split('/')[-1]
                            if any(
                                candidate_short in avail or avail in candidate_short
                                for avail in available_models
                            ):
                                new_refs.append({
                                    'enabled': ref.get('enabled', True),
                                    'model': candidate,
                                    'provider': 'nvidia'
                                })
                                changes.append({
                                    'file': str(path),
                                    'old': model_id,
                                    'new': candidate,
                                    'reason': 'MISSING -> replaced'
                                })
                                replaced = True
                                break
                        else:
                            # 후보 모델이 모두 없으면 원래 유지
                            new_refs.append(ref)
                else:
                    # 후보 목록에 없는 모델이면 그대로 유지
                    new_refs.append(ref)
            else:
                new_refs.append(ref)
        
        if replaced:
            config['moa']['reference_models'] = new_refs
            if 'presets' in config.get('moa', {}) and 'default' in config['moa']['presets']:
                config['moa']['presets']['default']['reference_models'] = new_refs
            
            with open(path, 'w') as f:
                yaml.dump(config, f, default_flow_style=False, allow_unicode=True)
    
    return changes

def main():
    print("🔍 NVIDIA 모델 동기화 검사 시작...")
    print(f"   시간: {datetime.now().isoformat()}")
    
    # 1. 사용 가능한 모델 목록 로드
    available = load_nvidia_models()
    if not available:
        print("❌ 사용 가능한 NVIDIA 모델 목록을 불러올 수 없습니다.")
        print("   provider_models_cache.json을 확인하세요.")
        sys.exit(1)
    
    print(f"✅ 사용 가능한 NVIDIA 모델: {len(available)}개")
    
    # 2. 모델 검증
    issues = verify_models(available)
    if issues:
        print(f"\n⚠️  {len(issues)}개의 모델이 누락되었습니다:")
        for issue in issues:
            print(f"   - {issue['file']}: {issue['model']} ({issue['status']})")
        
        # 3. 자동 교체
        print("\n🔄 사용 가능한 모델로 자동 교체 중...")
        changes = sync_models(available)
        
        if changes:
            print(f"✅ {len(changes)}개 모델 교체 완료:")
            for change in changes:
                print(f"   - {change['file']}")
                print(f"     {change['old']} → {change['new']}")
        else:
            print("ℹ️  교체할 모델이 없습니다.")
    else:
        print("✅ 모든 NVIDIA 모델이 정상적으로 사용 가능합니다.")
    
    print("\n✅ 검사 완료")

if __name__ == "__main__":
    main()
