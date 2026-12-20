"""
RunnerPipeline — 16단계 파이프라인 프레임워크

사이클이 끝나면 상태를 JSON으로 저장해서 다음 사이클에서 이어받습니다.
"""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from engine.stages.stage import Stage


class RunnerPipeline:
    def __init__(self, stages: List[Stage], policy_path: str = ""):
        """
        Args:
            stages: Stage 인스턴스 리스트 (순서대로 실행)
            policy_path: 정책 YAML 경로
        """
        self.stages = sorted(stages, key=lambda s: s.order)
        self.policy_path = policy_path
        self.results: List[Dict[str, Any]] = []
        self.current_cycle: int = 0
        self.simulate: bool = False
        self.aborted: bool = False
        self.started_at: Optional[str] = None
        self.completed_at: Optional[str] = None

    def load_policy(self) -> Dict[str, Any]:
        """정책 YAML 로드"""
        if not self.policy_path or not os.path.exists(self.policy_path):
            return {}
        try:
            import yaml

            with open(self.policy_path) as f:
                return yaml.safe_load(f) or {}
        except ImportError:
            # yaml이 없으면 환경변수/JSON으로 대체
            return {}
        except Exception as e:
            return {"load_error": str(e)}

    def run(self, initial_data: Any = None, cycle: int = 1, simulate: bool = False) -> Dict[str, Any]:
        """
        파이프라인 실행

        Args:
            initial_data: Step 1에 넘을 초기 데이터
            cycle: 사이클 번호
            simulate: 시뮬레이션 모드

        Returns:
            파이프라인 최종 결과
        """
        self.current_cycle = cycle
        self.simulate = simulate
        self.aborted = False
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.results = []

        data = initial_data

        for stage in self.stages:
            if self.aborted:
                break

            # L3인 경우 정책 판단에서 사용자 에스컬레이션 처리
            result = stage.run(data, simulate=simulate)
            self.results.append(result)

            if result["status"] == "failed":
                self.aborted = True
                break

            if result["status"] == "aborted":
                self.aborted = True
                break

            # 해당 스테이지 출력이 다음 스테이지 입력
            # 단, 에스컬레이션 발생 시 파이프라인 중단
            if isinstance(result.get("output"), dict) and result["output"].get("escalate"):
                self.aborted = True
                break

            # Merge stage output into running data bag so keys like
            # approved_actions survive through multiple stages.
            new_data = result.get("output")
            if isinstance(new_data, dict) and isinstance(data, dict):
                data = {**data, **new_data}
            else:
                data = new_data

        self.completed_at = datetime.now(timezone.utc).isoformat()
        return self._final_result(initial_data, data)

    def _final_result(self, initial_input: Any, final_output: Any) -> Dict[str, Any]:
        """최종 결과 조립"""
        policy = self.load_policy()

        # 건강 진단 계산
        diagnostics = self._compute_diagnostics()

        return {
            "meta": {
                "engine_version": policy.get("engine", {}).get("version", "2.0.0"),
                "policy_version": policy.get("policy", {}).get("version", "1.0.0"),
                "cycle_version": policy.get("cycle", {}).get("version", "2.0.0"),
                "cycle_number": self.current_cycle,
                "started_at": self.started_at,
                "completed_at": self.completed_at,
                "simulate": self.simulate,
                "aborted": self.aborted,
            },
            "stages": self.results,
            "initial_input": self._summarize(initial_input),
            "final_output": self._summarize(final_output),
            "diagnostics": diagnostics,
        }

    def _compute_diagnostics(self) -> Dict[str, Any]:
        # 핵심 4지표 계산
        detection_count = self._count_detections()
        commit_stage = next(
            (r for r in self.results if r.get("stage") == "commit_or_rollback"), {}
        )
        commit_output = commit_stage.get("output", {}) or {}
        committed_count = commit_output.get("summary", {}).get("committed_count", 0)
        rolled_back_count = commit_output.get("summary", {}).get("rolled_back_count", 0)
        total_commit_attempts = committed_count + rolled_back_count
        modification_success_rate = (
            committed_count / total_commit_attempts if total_commit_attempts > 0 else 0.0
        )
        rollback_rate = (
            rolled_back_count / total_commit_attempts if total_commit_attempts > 0 else 0.0
        )

        total_stages = len(self.results)
        success_stages = sum(1 for r in self.results if r.get("status") == "success")
        simulated_stages = sum(1 for r in self.results if r.get("status") == "simulated")
        failed_stages = sum(1 for r in self.results if r.get("status") == "failed")
        rollback_stages = sum(
            1
            for r in self.results
            if isinstance(r.get("output"), dict) and r["output"].get("rolled_back")
        )
        user_escalations = sum(
            1
            for r in self.results
            if isinstance(r.get("output"), dict) and r["output"].get("escalated")
        )

        return {
            "cycle_number": self.current_cycle,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            # 핵심 4지표
            "detection_count": detection_count,
            "modification_success_rate": modification_success_rate,
            "rollback_rate": rollback_rate,
            "user_intervention_count": user_escalations,
            # 보조 지표
            "total_stages": total_stages,
            "success_stages": success_stages,
            "simulated_stages": simulated_stages,
            "failed_stages": failed_stages,
            "rollback_stages": rollback_stages,
            # 시뮬레이션 여부
            "simulate": self.simulate,
        }

    def _count_detections(self) -> int:
        """Stage 1(Discover) 출력에서 탐지 건수를 계산한다."""
        for r in self.results:
            if r.get("stage") == "discover":
                out = r.get("output")
                if isinstance(out, list):
                    return len(out)
                if isinstance(out, dict):
                    problems = out.get("problems", [])
                    return len(problems) if problems else 0
        return 0

    def _calc_mod_rate(self) -> float:
        """Stage 12(AutoModify) 결과에서 수정 성공률을 계산한다."""
        for r in self.results:
            if r.get("stage") == "auto_modify":
                out = r.get("output") or {}
                if isinstance(out, dict):
                    attempted = out.get("attempted", 0)
                    succeeded = out.get("succeeded", 0)
                    return (succeeded / attempted * 100) if attempted > 0 else 0.0
        return 0.0

    def _calc_rb_rate(self) -> float:
        """롤백 건수를 기반으로 롤백률을 계산한다."""
        total = len(self.results)
        rb = sum(
            1 for r in self.results
            if isinstance(r.get("output"), dict) and r["output"].get("rolled_back")
        )
        return (rb / total * 100) if total > 0 else 0.0

    def _summarize(self, data: Any) -> Dict[str, Any]:
        """데이터 요약 (무한 재귀 방지)"""
        if data is None:
            return {"type": "None"}
        if isinstance(data, dict):
            keys = list(data.keys())[:20]  # 최대 20개 키만
            return {"type": "dict", "keys": keys, "size": len(data)}
        if isinstance(data, list):
            return {"type": "list", "length": len(data), "first_item_type": type(data[0]).__name__ if data else "empty"}
        return {"type": type(data).__name__, "preview": str(data)[:200]}

    def save_result(self, path: str = "") -> str:
        """결과를 파일에 저장"""
        if not path:
            path = os.path.expanduser(
                f"~/.hermes/governance/runner-cycle/knowledge/history/cycle_{self.current_cycle}.json"
            )
        os.makedirs(os.path.dirname(path), exist_ok=True)

        result = self._final_result(None, None)
        with open(path, "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
        return path
