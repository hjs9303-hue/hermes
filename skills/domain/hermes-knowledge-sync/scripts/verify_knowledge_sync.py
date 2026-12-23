import sys, os

HERMES = "/home/fred9303/.hermes"
sys.path.insert(0, os.path.join(HERMES, "hermes-agent"))
sys.path.insert(0, HERMES)

print("V3-1: 패치 파일 문법 (py_compile)")
import py_compile
for f in ["hermes-agent/agent/system_prompt.py", "hermes-agent/agent/prompt_builder.py",
          "hermes-agent/run_agent.py", "governance/policy/authority_policy/identity_policy.py"]:
    p = os.path.join(HERMES, f)
    try:
        py_compile.compile(p, doraise=True)
        print(f"  [ERROR][PASS]  {f}")
    except py_compile.PyCompileError as e:
        print(f"  [FAIL][FAIL][FAIL][FAIL] {f}: {e}")
        sys.exit(1)

print("\nV3-2: 로더 실제 동작")
from agent.prompt_builder import load_knowledge_index_md
body = load_knowledge_index_md()
assert body and "INDEX" in body, "로더 반환 실패"
print(f"  [ERROR][PASS]  반환 {len(body)} bytes")

print("\nV3-3: run_agent re-export")
import run_agent
assert hasattr(run_agent, "load_knowledge_index_md"), "re-export 누락"
print(f"  [ERROR][PASS]  run_agent 연결 ({len(run_agent.load_knowledge_index_md() or '')} bytes)")

print("\nV3-4: 가드 쓰기 허용")
from governance.policy.authority_policy.actors import Actor
from governance.policy.authority_policy.identity_policy import check_scope
for actor, sub in [(Actor.GPT12, "LESSON"), (Actor.INVESTING, "DECISION"),
                   (Actor.REVIEWER, "DESIGN"), (Actor.GPT4, "VERIFY")]:
    ok, why = check_scope(actor, f"governance/knowledge/{sub}/test.md")
    print(f"  {actor.value:10s} {sub:10s}: {'[FAIL][FAIL][FAIL][ERROR][WARN]' if ok else 'D[ERROR][WARN]Y'} ({why})")
    assert ok, f"{actor.value} 차단됨 — 가드 확인 필요"

print("\nV3-5: 주입 코드 존재")
src = open(os.path.join(HERMES, "hermes-agent/agent/system_prompt.py"), encoding="utf-8").read()
assert "stable_parts.insert(2, _knowledge_index)" in src
print("  [ERROR][PASS]  insert(2) 존재")

print("\n[[FAIL][FAIL][FAIL] V3 [PASS][FAIL][PASS][PASS]]")
