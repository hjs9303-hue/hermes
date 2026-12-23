"""
pipeline_registry.py: V2 파이프라인 단계 등록소
책임: 단계 등록, 실행 순서 관리, 핸들러 조회
데이터 정본을 소유하지 않음.
"""
from typing import Callable, Dict, List, Optional
from enum import Enum


class PipelineStage(str, Enum):
    """파이프라인 단계."""
    PARSE = "parse"
    CHUNK = "chunk"
    EXTRACT = "extract"
    LINK = "link"
    RANK = "rank"
    MERGE = "merge"


class StageResult:
    """각 단계 실행 결과."""
    def __init__(self, stage: str, success: bool, output_count: int = 0, message: str = "", error: str = ""):
        self.stage = stage
        self.success = success
        self.output_count = output_count
        self.message = message
        self.error = error


class PipelineRegistry:
    """
    V2: 단계별 처리 함수 등록소.
    데이터 구조를 강제하지 않고 단계 실행만 관리.
    """
    def __init__(self):
        self._handlers: Dict[PipelineStage, List[Callable]] = {}

    def register(self, stage: PipelineStage, handler: Callable):
        """처리 함수 등록. 같은 단계에 여러 함수 등록 가능."""
        if stage not in self._handlers:
            self._handlers[stage] = []
        self._handlers[stage].append(handler)

    def get_handlers(self, stage: PipelineStage) -> List[Callable]:
        """해당 단계의 핸들러 목록 반환."""
        return self._handlers.get(stage, [])

    def clear(self):
        """모든 핸들러 제거 (테스트용)."""
        self._handlers.clear()


# 전역 레지스트리
registry = PipelineRegistry()
