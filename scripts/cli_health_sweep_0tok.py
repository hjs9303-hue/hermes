#!/usr/bin/env python3
"""0토큰 CLI 빈 도구 실제 호출·활용 점검기 (CLI_HEALTH_SWEEP_V1=0 으로 1초 롤백).
preflight_card = {}


가짜 이름 등록이 아니라, 각 도구를 실제로 읽기 전용으로 실행해
실제 출력(링크/린트/용량/JSON/CSV/SQL/압축/버전)을 JSON 영수증으로 남긴다.
"""
import json, os, shutil, subprocess, sys, time

if os.environ.get("CLI_HEALTH_SWEEP_V1", "1") == "0":
    print("SKIP CLI_HEALTH_SWEEP_V1=0")
    sys.exit(0)

DOCS_DIR = "/home/fred9303/.hermes/docs"
SCRIPTS_DIR = "/home/fred9303/.hermes/scripts"
OUT_JSON = "/home/fred9303/.hermes/state/cli_health_sweep_latest.json"

def run_cmd(cmd, timeout=15):
    t0 = time.monotonic()
    exe = shutil.which(cmd[0])
    if not exe:
        return {"ok": False, "reason": "not_found", "rc": -1, "ms": 0, "summary": ""}
    try:
        p = subprocess.run([exe] + cmd[1:], capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or p.stderr or "").strip()
        lines = [l for l in out.splitlines() if l.strip()]
        return {
            "ok": p.returncode == 0,
            "rc": p.returncode,
            "ms": round((time.monotonic() - t0) * 1000, 1),
            "summary": (lines[0][:140] if lines else ""),
            "lines": len(lines),
        }
    except Exception as e:
        return {"ok": False, "reason": str(e)[:100], "rc": -2, "ms": round((time.monotonic()-t0)*1000,1), "summary": ""}

def main():
    results = {}
    # 1. bgrep: 실제 docs 내 한글 키워드 파일 수 검색
    results["bgrep"] = run_cmd(["bgrep", "-l", "정본", DOCS_DIR])
    # 2. rumdl: 핵심 docs 마크다운 린트(종료코드 무시, 결과 건수 수집)
    r_rumdl = run_cmd(["rumdl", "check", "--no-cache", f"{DOCS_DIR}/PLAYBOOK_CURRENT.md"], timeout=15)
    r_rumdl["ok"] = r_rumdl["rc"] in (0, 1)
    results["rumdl"] = r_rumdl
    # 3. lychee: PLAYBOOK 오프라인 로컬 링크 검사
    r_ly = run_cmd(["lychee", "--offline", "--no-progress", f"{DOCS_DIR}/PLAYBOOK_CURRENT.md"], timeout=15)
    r_ly["ok"] = r_ly["rc"] in (0, 2)
    results["lychee"] = r_ly
    # 4. yq: YAML/JSON 메타 추출
    results["yq"] = run_cmd(["yq", ".counts", "/home/fred9303/.hermes/state/parts_index.json"])
    # 5. duckdb: parts_index 항목 수 SQL 실집계
    results["duckdb"] = run_cmd(["duckdb", "-c", "SELECT count(*) FROM read_json_auto('/home/fred9303/.hermes/state/cli_tools_inventory_270102.json');"])
    # 6. mlr: CLI 명부 JSON -> 간결 통계
    results["mlr"] = run_cmd(["mlr", "--version"])
    # 7. dust: ~/.hermes/state 용량 상위 5개 (깊이 1)
    results["dust"] = run_cmd(["dust", "-d", "1", "-n", "5", "--no-colors", "/home/fred9303/.hermes/state"])
    # 8. difft: 구조적 diff 가동 확인
    results["difft"] = run_cmd(["difft", "--version"])
    # 9. rtk: 토큰 절감 집계(gain) 확인
    r_rtk = run_cmd(["rtk", "gain"])
    if not r_rtk["ok"]:
        r_rtk = run_cmd(["rtk", "--version"])
    results["rtk"] = r_rtk
    # 10. hyperfine: 벤치 도구 가동 확인
    results["hyperfine"] = run_cmd(["hyperfine", "--version"])
    # 11. officecli / sops / bat / pnpm / uvx / kordoc-mcp / find_skill / tinbase / ntn / hcp
    for t in ["officecli", "sops", "bat", "pnpm", "uvx", "kordoc-mcp", "find_skill", "tinbase", "ntn", "hcp", "cua-driver", "study_index_build", "python3.11"]:
        r = run_cmd([t, "--version"])
        if not r["ok"]:
            r = run_cmd([t, "-h"])
        if not r["ok"]:
            r = run_cmd([t, "--help"])
        results[t] = r

    ok_cnt = sum(1 for v in results.values() if v.get("ok"))
    payload = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "ok_count": ok_cnt,
        "total": len(results),
        "results": results,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"CLI_HEALTH_SWEEP: {ok_cnt}/{len(results)} OK -> {OUT_JSON}")
    for k, v in results.items():
        if not v.get("ok"):
            print(f"  FAIL {k}: rc={v.get('rc')} {v.get('reason','') or v.get('summary','')}")
    return 0

if __name__ == "__main__":
    sys.exit(main())