#!/usr/bin/env python3
"""chapter detector v1: chunks -> Document/Chapter/Section hierarchy."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ChapterNode:
    node_id: str
    title: str
    level: int  # 0=document, 1=chapter, 2=section, 3=chunk
    page_range: str = ""
    children: list["ChapterNode"] = field(default_factory=list)
    content: str = ""
    chunk_type: str = ""


CHAPTER_PAT = re.compile(r"^(제\s*[0-9]+\s*장|Chapter\s+[0-9]+)", re.I)
SECTION_PAT = re.compile(r"^(제\s*[0-9]+\s*절|[0-9]+\.[0-9]+)", re.I)
SUB_PAT = re.compile(r"^([0-9]+\.){2}[0-9]+")


def _level_from_heading(heading: str) -> int:
    if CHAPTER_PAT.match(heading):
        return 1
    if SECTION_PAT.match(heading):
        return 2
    if SUB_PAT.match(heading):
        return 3
    return 2


def build_hierarchy(chunks: list[dict]) -> ChapterNode:
    """Build document hierarchy from semantic chunks."""
    root = ChapterNode(node_id="doc", title="Document", level=0)
    path_stack: list[ChapterNode] = [root]

    for chunk in chunks:
        hp = chunk.get("heading_path", [])
        if not hp:
            # section marker or orphan chunk -> attach to current deepest
            target = path_stack[-1] if path_stack else root
            child = ChapterNode(
                node_id=chunk["chunk_id"],
                title=chunk.get("heading_path", [""])[-1] if hp else chunk.get("chunk_type", ""),
                level=target.level + 1,
                content=chunk.get("content", ""),
                chunk_type=chunk.get("chunk_type", ""),
            )
            target.children.append(child)
            continue

        heading = hp[-1]
        level = _level_from_heading(heading)

        # pop stack to parent level
        while len(path_stack) > 1 and path_stack[-1].level >= level:
            path_stack.pop()

        parent = path_stack[-1]
        node = ChapterNode(
            node_id=chunk["chunk_id"],
            title=heading,
            level=level,
            content=chunk.get("content", ""),
            chunk_type=chunk.get("chunk_type", ""),
        )
        parent.children.append(node)
        path_stack.append(node)

    return root


def render_tree(node: ChapterNode, indent: int = 0) -> str:
    """Render hierarchy as indented tree string."""
    prefix = "  " * indent
    title = node.title or node.chunk_type or node.node_id
    line = f"{prefix}{'└ ' if indent else ''}{title}"
    if node.content:
        preview = node.content.splitlines()[0][:60]
        line += f" : {preview}"
    out = [line]
    for child in node.children:
        out.append(render_tree(child, indent + 1))
    return "\n".join(out)


def find_chapters(node: ChapterNode) -> list[ChapterNode]:
    return [n for n in _walk(node) if n.level == 1]


def find_sections(node: ChapterNode) -> list[ChapterNode]:
    return [n for n in _walk(node) if n.level == 2]


def _walk(node: ChapterNode) -> list[ChapterNode]:
    out = [node]
    for c in node.children:
        out.extend(_walk(c))
    return out
