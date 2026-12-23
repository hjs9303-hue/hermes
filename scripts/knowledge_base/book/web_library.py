#!/usr/bin/env python3
"""
Hermes Book Library Web Server
웹에서 교재 목록 조회, 검색, 상세 보기, PDF/MD 다운로드 제공
"""

from __future__ import annotations

import os
import sys
import json
from pathlib import Path
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Add hermes root to path
HERMES_HOME = Path("/home/fred9303/.hermes")
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from scripts.knowledge_base.book.command_router import BookCommandRouter
from scripts.knowledge_base.book import jobs

app = FastAPI(
    title="Hermes Book Library",
    description="웹 교재관 - 생성된 교재 조회/검색/다운로드",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 정적 파일 (교재 PDF/MD 다운로드용)
TEXTBOOKS_DIR = HERMES_HOME / "knowledge" / "textbooks"
if TEXTBOOKS_DIR.exists():
    app.mount("/files", StaticFiles(directory=str(TEXTBOOKS_DIR)), name="files")

# 웹 채팅 UI
CHAT_HTML = HERMES_HOME / "scripts" / "knowledge_base" / "book" / "web_chat.html"

# 템플릿 디렉토리
TEMPLATE_DIR = HERMES_HOME / "scripts" / "knowledge_base" / "book" / "templates"
TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)

# 챗 세션 저장소 (메모리)
chat_sessions = {}

class ChatRequest(BaseModel):
    session_id: str
    message: str

class ChatResponse(BaseModel):
    reply: str
    quick_replies: list = []
    book_card: dict = None
    error: str = None

# Book 명령 라우터
book_router = BookCommandRouter("web_library")

@app.get("/", response_class=HTMLResponse)
async def chat_index_legacy():
    """메인 페이지 - 웹 채팅 UI"""
    if CHAT_HTML.exists():
        return HTMLResponse(CHAT_HTML.read_text(encoding="utf-8"))
    return HTMLResponse("""
    <html><body>
    <h1>Hermes Book Library</h1>
    <p>Chat UI not found. Use <a href="/api/books">/api/books</a> for JSON API.</p>
    </body></html>
    """)


class BookSummary(BaseModel):
    material_id: str
    title: str
    current_status: str
    format_version: str
    created_at: str
    source_video_id: Optional[str] = None
    has_pdf: bool
    has_md: bool


class BookDetail(BookSummary):
    sections: list[dict] = []
    concepts_count: int = 0


@app.get("/", response_class=HTMLResponse)
async def index():
    """메인 페이지 - 교재 목록"""
    template = TEMPLATE_DIR / "index.html"
    if template.exists():
        return HTMLResponse(template.read_text(encoding="utf-8"))
    return HTMLResponse("""
    <html><body>
    <h1>Hermes Book Library</h1>
    <p>Template not found. Use <a href="/api/books">/api/books</a> for JSON API.</p>
    </body></html>
    """)


@app.get("/api/books", response_model=list[BookSummary])
async def list_books(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
):
    """교재 목록 조회 (5435 educational_materials 기반)"""
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(
        host=cfg["host"], port=int(cfg["port"]),
        dbname=cfg["dbname"], user=cfg["user"],
        password=cfg["password"]
    )
    cur = conn.cursor()
    
    # 파일 존재 여부 확인용
    def has_file(material_id: str, ext: str) -> bool:
        # general, investment, allinone_series 등 하위 폴더 검색
        for root, dirs, files in os.walk(TEXTBOOKS_DIR):
            for f in files:
                if f.startswith(material_id) and f.endswith(f".{ext}"):
                    return True
        return False
    
    query = """
        SELECT material_id, title, current_status, format_version, 
               created_at, source_video_id
        FROM educational_materials
        WHERE 1=1
    """
    params = []
    
    if search:
        query += " AND title ILIKE %s"
        params.append(f"%{search}%")
    if status:
        query += " AND current_status = %s"
        params.append(status)
    
    query += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    
    result = []
    for row in rows:
        material_id, title, current_status, format_version, created_at, source_video_id = row
        has_pdf = has_file(material_id, "pdf")
        has_md = has_file(material_id, "md")
        result.append(BookSummary(
            material_id=material_id,
            title=title,
            current_status=current_status,
            format_version=format_version or "unknown",
            created_at=created_at.isoformat() if created_at else "",
            source_video_id=source_video_id,
            has_pdf=has_pdf,
            has_md=has_md,
        ))
    return result


@app.get("/api/books/{material_id}", response_model=BookDetail)
async def get_book(material_id: str):
    """교재 상세 조회"""
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(
        host=cfg["host"], port=int(cfg["port"]),
        dbname=cfg["dbname"], user=cfg["user"],
        password=cfg["password"]
    )
    cur = conn.cursor()
    
    # 기본 정보
    cur.execute("""
        SELECT material_id, title, current_status, format_version, 
               created_at, source_video_id, section_data
        FROM educational_materials
        WHERE material_id = %s
    """, (material_id,))
    row = cur.fetchone()
    if not row:
        cur.close()
        conn.close()
        raise HTTPException(404, "Book not found")
    
    material_id, title, current_status, format_version, created_at, source_video_id, section_data = row
    
    # PDF/MD 존재 확인
    def has_file(ext: str) -> bool:
        for root, dirs, files in os.walk(TEXTBOOKS_DIR):
            for f in files:
                if f.startswith(material_id) and f.endswith(f".{ext}"):
                    return True
        return False
    
    # 섹션 데이터 파싱
    sections = []
    if section_data and isinstance(section_data, dict):
        for key, val in section_data.items():
            if isinstance(val, dict) and "title" in val:
                sections.append({
                    "key": key,
                    "title": val.get("title", ""),
                    "content_preview": str(val.get("content", ""))[:200],
                })
    
    # concepts 수
    cur.execute("""
        SELECT COUNT(*) FROM concepts 
        WHERE source_type = 'book' AND material_id = %s
    """, (material_id,))
    concepts_count = cur.fetchone()[0]
    
    cur.close()
    conn.close()
    
    return BookDetail(
        material_id=material_id,
        title=title,
        current_status=current_status,
        format_version=format_version or "unknown",
        created_at=created_at.isoformat() if created_at else "",
        source_video_id=row[5] if len(row) > 5 else None,
        has_pdf=has_file("pdf"),
        has_md=has_file("md"),
        sections=sections,
        concepts_count=concepts_count,
    )


@app.get("/api/books/{material_id}/download/{format}")
async def download_book(material_id: str, format: str):
    """교재 파일 다운로드 (pdf/md)"""
    if format not in ("pdf", "md"):
        raise HTTPException(400, "Format must be pdf or md")
    
    for root, dirs, files in os.walk(TEXTBOOKS_DIR):
        for f in files:
            if f.startswith(material_id) and f.endswith(f".{format}"):
                filepath = os.path.join(root, f)
                return FileResponse(
                    filepath,
                    media_type="application/pdf" if format == "pdf" else "text/markdown",
                    filename=f
                )
    raise HTTPException(404, "File not found")


@app.get("/api/stats")
async def stats():
    """통계"""
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(
        host=cfg["host"], port=int(cfg["port"]),
        dbname=cfg["dbname"], user=cfg["user"],
        password=cfg["password"]
    )
    cur = conn.cursor()
    
    cur.execute("SELECT current_status, COUNT(*) FROM educational_materials GROUP BY current_status")
    status_counts = dict(cur.fetchall())
    
    # source_type 없으므로 source_video_id로 구분 (YouTube 교재) 또는 material_type 확인
    cur.execute("SELECT COUNT(*) FROM educational_materials WHERE material_type = 'textbook' OR source_video_id IS NOT NULL")
    book_count = cur.fetchone()[0] or 0
    
    cur.execute("SELECT COUNT(*) FROM concepts WHERE source_type = 'book'")
    concepts_count = cur.fetchone()[0] or 0
    
    cur.close()
    conn.close()
    
    return {
        "total_books": book_count,
        "total_concepts": concepts_count,
        "status_distribution": status_counts,
        "timestamp": datetime.now().isoformat()
    }


@app.get("/api/jobs")
async def list_jobs(limit: int = 20):
    """작업 큐 상태"""
    pending = jobs.recoverable()
    return {"pending": len(pending), "jobs": pending[:limit]}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """웹 채팅 엔드포인트 - /book 명령 처리"""
    try:
        # 세션 가져오기 또는 생성
        session = chat_sessions.get(request.session_id, {})
        
        # Book 명령 파싱 및 실행
        cmd = book_router.parse(request.message)
        
        if cmd.kind == "request" and cmd.request:
            # 비동기 생성 실행
            result = await book_router.generate(cmd.request)
            
            # 응답 구성
            if result.get("ok"):
                reply = f"✅ 『{cmd.request.title}』 교재 생성이 완료되었습니다."
                book_card = None
                if result.get("saved", {}).get("local_path"):
                    book_card = {
                        "id": result["saved"]["local_path"].split("/")[-1].replace(".md", "").replace(".pdf", ""),
                        "title": cmd.request.title,
                        "author": "",
                        "publisher": ""
                    }
                return ChatResponse(
                    reply=reply,
                    book_card=book_card,
                    quick_replies=[
                        {"label": "📖 내 서재", "action": "/library"},
                        {"label": "📚 다른 책", "action": "/book "}
                    ]
                )
            else:
                return ChatResponse(
                    reply=f"❌ {result.get('message', '생성 실패')}",
                    error=result.get("message")
                )
        elif cmd.kind == "start":
            return ChatResponse(
                reply="📚 책 제목을 입력해 주세요. 예: `/book 데미안` 또는 `데미안 헤르만 헤세`",
                quick_replies=[
                    {"label": "📚 추천 도서", "action": "/book 추천"},
                    {"label": "📖 내 서재", "action": "/library"}
                ]
            )
        else:
            return ChatResponse(
                reply="알 수 없는 명령입니다. `/book 책 제목` 형태로 입력해 주세요.",
                quick_replies=[
                    {"label": "📚 추천 도서", "action": "/book 추천"},
                    {"label": "📖 내 서재", "action": "/library"}
                ]
            )
    except Exception as e:
        return ChatResponse(
            reply=f"오류가 발생했습니다: {str(e)}",
            error=str(e)
        )


# 템플릿 생성 (기존 index.html 유지)
index_html = """<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hermes Book Library</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 1200px; margin: 0 auto; padding: 20px; }
        h1 { color: #333; }
        .search-bar { margin: 20px 0; }
        .search-bar input { padding: 10px; width: 300px; }
        .search-bar button { padding: 10px 20px; background: #007bff; color: white; border: none; cursor: pointer; }
        table { width: 100%; border-collapse: collapse; margin-top: 20px; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #eee; }
        th { background: #f8f9fa; }
        .badge { padding: 4px 8px; border-radius: 4px; font-size: 12px; }
        .badge-active { background: #d4edda; color: #155724; }
        .badge-pdf { background: #cce5ff; color: #004085; }
        .badge-md { background: #e2e3e5; color: #383d41; }
        .actions button { margin-right: 5px; padding: 5px 10px; border: none; border-radius: 3px; cursor: pointer; }
        .btn-pdf { background: #007bff; color: white; }
        .btn-md { background: #28a745; color: white; }
        .btn-view { background: #6c757d; color: white; }
        tr:hover { background: #f8f9fa; }
        .loading { text-align: center; padding: 40px; color: #666; }
    </style>
</head>
<body>
    <h1>📚 Hermes Book Library</h1>
    <div class="search-bar">
        <input type="text" id="searchInput" placeholder="제목 검색..." onkeypress="if(event.key==='Enter') loadBooks()">
        <button onclick="loadBooks()">검색</button>
        <button onclick="loadStats()">통계</button>
    </div>
    <div id="stats" style="margin-bottom: 20px; padding: 15px; background: #f8f9fa; border-radius: 5px; display: none;"></div>
    <table>
        <thead>
            <tr>
                <th>제목</th>
                <th>상태</th>
                <th>버전</th>
                <th>생성일</th>
                <th>파일</th>
                <th>작업</th>
            </tr>
        </thead>
        <tbody id="bookList">
            <tr><td colspan="6" class="loading">로딩 중...</td></tr>
        </tbody>
    </table>
    <div style="margin-top: 20px; text-align: center;">
        <button onclick="loadBooks(true)">이전</button>
        <span id="pageInfo">페이지 1</span>
        <button onclick="loadBooks(false)">다음</button>
    </div>
    <script>
        let currentOffset = 0;
        const LIMIT = 20;
        
        async function loadBooks(reset = false) {
            if (reset) currentOffset = 0;
            const search = document.getElementById('searchInput').value;
            const res = await fetch(`/api/books?limit=20&offset=${currentOffset}&search=${encodeURIComponent(search)}`);
            const books = await res.json();
            renderBooks(books);
            document.getElementById('pageInfo').textContent = `페이지 ${currentOffset/20 + 1} (${books.length}권)`;
        }
        
        function renderBooks(books) {
            const tbody = document.getElementById('bookList');
            if (books.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6" class="loading">검색 결과 없음</td></tr>';
                return;
            }
            tbody.innerHTML = books.map(b => `
                <tr>
                    <td><strong>${escapeHtml(b.title)}</strong></td>
                    <td><span class="badge badge-${b.current_status}">${b.current_status}</span></td>
                    <td>${b.format_version}</td>
                    <td>${b.created_at ? new Date(b.created_at).toLocaleDateString() : '-'}</td>
                    <td>
                        ${b.has_pdf ? '<span class="badge badge-pdf">📄 PDF</span>' : ''}
                        ${b.has_md ? '<span class="badge badge-md">📝 MD</span>' : ''}
                    </td>
                    <td class="actions">
                        <button class="btn-view" onclick="viewBook('${b.material_id}')">상세</button>
                        ${b.has_pdf ? `<button class="btn-pdf" onclick="download('${b.material_id}', 'pdf')">PDF</button>` : ''}
                        ${b.has_md ? `<button class="btn-md" onclick="download('${b.material_id}', 'md')">MD</button>` : ''}
                    </td>
                </tr>
            `).join('');
        }
        
        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
        
        function viewBook(id) {
            window.open(`/api/books/${id}`, '_blank');
        }
        
        function download(id, format) {
            window.open(`/api/books/${id}/download/${format}`, '_blank');
        }
        
        async function loadStats() {
            const res = await fetch('/api/stats');
            const stats = await res.json();
            document.getElementById('stats').style.display = 'block';
            document.getElementById('stats').innerHTML = `
                <strong>총 교재:</strong> ${stats.total_books}권 | 
                <strong>총 개념:</strong> ${stats.total_concepts}개 | 
                <strong>상태별:</strong> ${Object.entries(stats.status_distribution).map(([k,v])=>`${k}:${v}`).join(', ')}
            `;
        }
        
        function loadBooks(reset = false) {
            if (reset) currentOffset = 0;
            const search = document.getElementById('searchInput').value;
            const res = await fetch(`/api/books?limit=20&offset=${currentOffset}&search=${encodeURIComponent(search)}`);
            const books = await res.json();
            renderBooks(books);
            document.getElementById('pageInfo').textContent = `페이지 ${currentOffset/20 + 1} (${books.length}권)`;
        }
        
        // 초기 로드
        loadBooks();
        loadStats();
    </script>
</body>
</html>"""