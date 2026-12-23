"""
knowledge_graph.py
개념 간 관계 저장 및 질의.

관계 유형:
  prerequisite: A를 알아야 B를 이해함
  related: 개념적으로 연관됨
  contradicts: 상충하는 내용
  expands: A에서 확장된 개념 B
  example_of: 예제/사례
  part_of: 일부/구성요소
  same_as: 동일 개념, 다른 표현
"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
from knowledge_base.knowledge_object import (
    KnowledgeObject,
    RelationshipType,
    KnowledgeLink,
    KnowledgeObjectType,
)


@dataclass
class GraphNode:
    """지식 그래프 노드."""
    id: str
    obj_type: KnowledgeObjectType = KnowledgeObjectType.CONCEPT
    label: str = ""
    aliases: list[str] = field(default_factory=list)
    source_count: int = 0
    confidence: float = 0.0
    deprecated: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d["obj_type"] = self.obj_type.value
        return d

    @classmethod
    def from_knowledge_object(cls, ko: KnowledgeObject) -> "GraphNode":
        return cls(
            id=ko.id,
            obj_type=ko.obj_type,
            label=ko.title or ko.content[:50],
            aliases=ko.aliases,
            source_count=len(ko.evidence),
            confidence=ko.confidence,
            deprecated=ko.deprecated,
        )


@dataclass
class GraphEdge:
    """지식 그래프 엣지."""
    source_id: str
    target_id: str
    relation: RelationshipType
    weight: float = 0.5
    evidence_count: int = 1

    def to_dict(self) -> dict:
        d = asdict(self)
        d["relation"] = self.relation.value
        return d


class KnowledgeGraph:
    """
    개념 간 관계 그래프.

    사용:
        graph = KnowledgeGraph()
        graph.upsert_node(ko)
        graph.add_edge("CON-001", "CON-002", RelationshipType.PREREQUISITE)
        related = graph.get_related("CON-001")
        prereqs = graph.get_prerequisites("CON-002")
    """

    def __init__(self):
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []
        self._edge_index: dict[str, list[GraphEdge]] = {}  # node_id -> edges
        self._label_index: dict[str, list[str]] = {}  # lower label -> node ids

    def upsert_node(self, ko: KnowledgeObject):
        """노드 추가 또는 갱신."""
        node = GraphNode.from_knowledge_object(ko)
        if node.id in self.nodes:
            existing = self.nodes[node.id]
            existing.source_count = max(existing.source_count, node.source_count)
            existing.confidence = max(existing.confidence, node.confidence)
            existing.deprecated = node.deprecated or existing.deprecated
            existing.aliases = list(set(existing.aliases + node.aliases))
        else:
            self.nodes[node.id] = node
        label = (node.label or '').strip().lower()
        if label:
            self._label_index.setdefault(label, [])
            if node.id not in self._label_index[label]:
                self._label_index[label].append(node.id)
        for alias in node.aliases:
            a = alias.strip().lower()
            if not a:
                continue
            self._label_index.setdefault(a, [])
            if node.id not in self._label_index[a]:
                self._label_index[a].append(node.id)

    def add_edge(self, source_id: str, target_id: str, relation: RelationshipType, weight: float = 0.5):
        """엣지 추가."""
        edge = GraphEdge(source_id=source_id, target_id=target_id, relation=relation, weight=weight)
        self.edges.append(edge)
        for nid in (source_id, target_id):
            self._edge_index.setdefault(nid, []).append(edge)

    def get_related(self, node_id: str, relation: Optional[RelationshipType] = None) -> list[GraphEdge]:
        """특정 노드와 연결된 엣지 반환."""
        edges = self._edge_index.get(node_id, [])
        if relation:
            edges = [e for e in edges if e.relation == relation]
        return edges

    def get_prerequisites(self, node_id: str) -> list[str]:
        """선수지식 ID 목록."""
        prereqs = []
        for e in self.get_related(node_id):
            if e.relation == RelationshipType.PREREQUISITE and e.target_id == node_id:
                prereqs.append(e.source_id)
            elif e.relation == RelationshipType.PREREQUISITE and e.source_id == node_id:
                prereqs.append(e.target_id)
        return prereqs

    def get_related_concepts(self, node_id: str) -> list[str]:
        """관련 개념 ID 목록."""
        related = []
        for e in self.get_related(node_id):
            if e.relation == RelationshipType.RELATED:
                related.append(e.source_id if e.target_id == node_id else e.target_id)
        return related

    def find_contradictions(self, node_id: str) -> list[GraphEdge]:
        """상충 관계 엣지 반환."""
        return [e for e in self.get_related(node_id) if e.relation == RelationshipType.CONTRADICTS]

    def topological_sort(self) -> list[str]:
        """선수지식 순서 정렬 (위상 정렬)."""
        in_degree: dict[str, int] = {nid: 0 for nid in self.nodes}
        adj: dict[str, list[str]] = {nid: [] for nid in self.nodes}

        for e in self.edges:
            if e.relation == RelationshipType.PREREQUISITE:
                adj[e.source_id].append(e.target_id)
                in_degree[e.target_id] = in_degree.get(e.target_id, 0) + 1

        queue = [nid for nid in self.nodes if in_degree.get(nid, 0) == 0]
        result = []

        while queue:
            node = queue.pop(0)
            result.append(node)
            for neighbor in adj.get(node, []):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        # 순환 의존성이 있으면 나머지 추가
        remaining = [nid for nid in self.nodes if nid not in result]
        return result + remaining

    def export(self) -> dict:
        """전체 그래프 JSON 내보내기."""
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
        }

    def save(self, path: str):
        """파일로 저장."""
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.export(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str) -> "KnowledgeGraph":
        """파일에서 로드."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        graph = cls()
        for n in data.get("nodes", []):
            obj_type = KnowledgeObjectType(n.get("obj_type", "concept"))
            graph.nodes[n["id"]] = GraphNode(
                id=n["id"],
                obj_type=obj_type,
                label=n.get("label", ""),
                aliases=n.get("aliases", []),
                source_count=n.get("source_count", 0),
                confidence=n.get("confidence", 0.0),
                deprecated=n.get("deprecated", False),
            )
        for e in data.get("edges", []):
            relation = RelationshipType(e.get("relation", "related"))
            graph.edges.append(GraphEdge(
                source_id=e["source_id"],
                target_id=e["target_id"],
                relation=relation,
                weight=e.get("weight", 0.5),
                evidence_count=e.get("evidence_count", 1),
            ))
        # 인덱스 재구성
        graph._edge_index = {}
        for edge in graph.edges:
            for nid in (edge.source_id, edge.target_id):
                graph._edge_index.setdefault(nid, []).append(edge)
        return graph

    def node_count(self) -> int:
        return len(self.nodes)

    def edge_count(self) -> int:
        return len(self.edges)

    def resolve_label(self, label: str) -> list[str]:
        """라벨/별칭으로 노드 ID 후보 반환."""
        key = label.strip().lower()
        return list(self._label_index.get(key, []))

    @classmethod
    def from_registry(cls, registry_path: Path | str) -> "KnowledgeGraph":
        """registry JSON에서 candidate 포함 relation을 그래프로 로드."""
        if isinstance(registry_path, str):
            registry_path = Path(registry_path)
        import json
        data = json.loads(registry_path.read_text(encoding='utf-8'))
        objects = data.get('objects', {})
        g = cls()
        for oid, obj in objects.items():
            obj_for_ko = {k: v for k, v in obj.items() if k not in ('relation_status',)}
            g.upsert_node(KnowledgeObject.from_dict(obj_for_ko))
            for link in (obj.get('links') or []):
                relation = link.get('relation', 'related')
                try:
                    rel = RelationshipType(relation)
                except ValueError:
                    rel = RelationshipType.RELATED
                g.add_edge(
                    oid,
                    link.get('target_id', ''),
                    relation=rel,
                    weight=link.get('weight', 0.5),
                )
        return g

    def query_related(self, node_id: str, relation: str | None = None, min_confidence: float = 0.0) -> list[dict]:
        """관계 조회. candidate만 필터링 가능."""
        out = []
        for e in self.get_related(node_id):
            if relation and e.relation.value != relation:
                continue
            if e.weight < min_confidence:
                continue
            out.append({
                'source_id': e.source_id,
                'target_id': e.target_id,
                'relation': e.relation.value,
                'weight': e.weight,
                'candidate': True,
            })
        return out

    def query_shortest_path(self, start: str, end: str, max_depth: int = 4) -> list[str] | None:
        """간단한 BFS 최단 경로."""
        if start == end:
            return [start]
        from collections import deque
        queue = deque([(start, [start])])
        visited = {start}
        while queue:
            nid, path = queue.popleft()
            if len(path) > max_depth:
                continue
            for e in self._edge_index.get(nid, []):
                nxt = e.target_id if e.source_id == nid else e.source_id
                if nxt in visited:
                    continue
                visited.add(nxt)
                new_path = path + [nxt]
                if nxt == end:
                    return new_path
                queue.append((nxt, new_path))
        return None

    def to_graphviz(self, path: str) -> str:
        """간단한 dot 출력."""
        lines = ['digraph Knowledge {', 'node [shape=box style=filled fillcolor="#f0f8ff"];']
        for nid, node in self.nodes.items():
            label = (node.label or nid).replace('"', '\\"')
            lines.append(f'"{nid}" [label="{label}"];')
        for e in self.edges:
            lines.append(f'"{e.source_id}" -> "{e.target_id}" [label="{e.relation.value}"];')
        lines.append('}')
        text = '\n'.join(lines)
        Path(path).write_text(text, encoding='utf-8')
        return path
