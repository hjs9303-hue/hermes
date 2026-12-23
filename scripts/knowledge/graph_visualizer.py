
"""
graph_visualizer.py — 지식 관계 JSON을 Mermaid 그래프로 변환 및 시각화 (Stability Patch 적용)
"""
import json
import logging
from pathlib import Path
from typing import List, Dict, Any

logger = logging.getLogger("graph_visualizer")
RELATIONS_DIR = Path("/home/fred9303/.hermes/knowledge/relations")

# 상한선
MAX_RELATIONS = 50

class KnowledgeGraphVisualizer:
    def __init__(self):
        self.relations_dir = RELATIONS_DIR

    def extract_relations(self, keyword: str = None) -> List[Dict[str, Any]]:
        """방어적 추출: 손상된 JSON은 건너뛰고 전체 프로세스를 중단하지 않음."""
        all_relations = []
        files_processed = 0
        files_failed = 0
        
        for rel_file in self.relations_dir.glob("*.json"):
            files_processed += 1
            try:
                with open(rel_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                # 필수 필드 검증 (방어적 스키마 검사)
                if not isinstance(data, dict):
                    raise ValueError(f"Expected dict, got {type(data)}")
                
                source = data.get("source", "")
                target = data.get("target", "")
                if not source or not target:
                    raise ValueError("Missing source or target field")
                
                if keyword:
                    if keyword.lower() in source.lower() or keyword.lower() in target.lower():
                        all_relations.append(data)
                else:
                    all_relations.append(data)
                    
            except (json.JSONDecodeError, ValueError, KeyError, TypeError) as e:
                files_failed += 1
                logger.warning(f"Skipped corrupted file {rel_file.name}: {e}")
                continue
            except Exception as e:
                files_failed += 1
                logger.error(f"Unexpected error reading {rel_file.name}: {e}")
                continue
        
        # 상한선 적용
        if len(all_relations) > MAX_RELATIONS:
            logger.info(f"Trimmed relations from {len(all_relations)} to {MAX_RELATIONS}")
            all_relations = all_relations[:MAX_RELATIONS]
        
        logger.info(f"Processed {files_processed} files, {files_failed} failed, {len(all_relations)} kept")
        return all_relations

    def generate_mermaid(self, relations: List[Dict[str, Any]]) -> str:
        """안전한 Mermaid 생성."""
        if not relations:
            return "graph TD\n    Empty[지식 관계를 찾을 수 없습니다]"
        
        lines = ["graph TD"]
        for i, rel in enumerate(relations):
            try:
                src = rel.get("source", "Unknown") or "Unknown"
                tgt = rel.get("target", "Unknown") or "Unknown"
                label = rel.get("relation", "relates") or "relates"
                # Mermaid 특수문자 이스케이프
                src = src.replace('"', "'").replace('\n', ' ')
                tgt = tgt.replace('"', "'").replace('\n', ' ')
                label = label.replace('"', "'").replace('\n', ' ')
                lines.append(f'    {src} -- {label} --> {tgt}')
            except Exception as e:
                logger.warning(f"Failed to format relation {i}: {e}")
                continue
        
        return "\n".join(lines)

    def build_visual_report(self, keyword: str = None) -> str:
        """안전한 보고서 생성."""
        try:
            relations = self.extract_relations(keyword)
            mermaid_code = self.generate_mermaid(relations)
            
            report = f"## 🗺️ 지식 지도: {keyword if keyword else '전체'}\n\n"
            report += "아래는 내 지식 베이스 내의 개념 연결망입니다.\n\n"
            report += "```mermaid\n" + mermaid_code + "\n```\n\n"
            report += f"총 {len(relations)}개의 연결 고리를 발견했습니다."
            return report
        except Exception as e:
            logger.error(f"Report generation failed: {e}")
            return "## 🗺️ 지식 지도\n\n지식 지도 생성 중 일시적 오류가 발생했습니다. 잠시 후 다시 시도해주세요."

if __name__ == "__main__":
    vis = KnowledgeGraphVisualizer()
    print(vis.build_visual_report("투자"))
