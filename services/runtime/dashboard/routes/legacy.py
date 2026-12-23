import re  # 261214 교재목록 frontmatter 파싱
import sys as _sys
import pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[3]))
from libs import invest_api_extra as _invest_api  # noqa: E402


"""레거시 라우트: 뉴스·지식·투자·봇·게이트웨이·백업·승인·거버넌스·세션·정적 폴백.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""

_SKILL_KR = None


def _skill_kr():
    """대시보드 폴더의 skills_kr.json (스킬 이름 -> 한글 한 줄). 없으면 빈 사전."""
    global _SKILL_KR
    if _SKILL_KR is None:
        import json as _json, os as _os
        p = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "skills_kr.json")
        try:
            with open(p, encoding="utf-8") as f:
                _SKILL_KR = _json.load(f)
        except Exception:
            _SKILL_KR = {}
    return _SKILL_KR


class LegacyRoutes:


    # ------------------------------------------------ 261216-175 NAS 자료실 조회
    # 화면(#tab-nas)은 다 그려져 있는데 서버가 503 "아직 연결되지 않은 조회"만 돌려줬다.
    # 자료실 성격 폴더만 허용 목록으로 열고, '인우' 폴더는 경로 어디에도 있으면 차단한다.
    _NAS_ROOTS = (
        "/mnt/nas_10tb/hermes/01_부산교통공사_운전직",
        "/mnt/nas_10tb/hermes/02_투자_자산/투자자료",
        "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
    )
    _NAS_MAX_ENTRIES = 500
    _NAS_BLOCK_PARTS = ("인우", "인우/flag")

    def _nas_roots(self):
        out = []
        for r in self._NAS_ROOTS:
            try:
                p = _pl.Path(r).resolve(strict=True)
            except OSError:
                continue
            if p.is_dir():
                out.append(p)
        return out

    def _nas_blocked(self, p):
        for part in _pl.Path(p).parts:
            if part in self._NAS_BLOCK_PARTS:
                return True
        return False

    def _nas_resolve(self, raw):
        """허용 루트 안의 실제 경로만 돌려준다. 아니면 None."""
        raw = (raw or "").strip()
        try:
            if raw:
                target = _pl.Path(raw).resolve(strict=True)
            else:
                roots = self._nas_roots()
                target = roots[0] if roots else None
        except OSError:
            return None
        if target is None:
            return None
        if self._nas_blocked(target):
            return None
        for root in self._nas_roots():
            if target == root or root in target.parents:
                return target
        return None

    def _nas_relative(self, target):
        for root in self._nas_roots():
            if target == root:
                return "", root
            if root in target.parents:
                try:
                    return str(target.relative_to(root)).replace(os.sep, "/"), root
                except ValueError:
                    continue
        return "", None

    def _nas_can_view(self, path):
        suffix = path.suffix.lower()
        return suffix in self._MEDIA_OK_SUFFIX

    def serve_nas_explore(self, query):
        target = self._nas_resolve((query.get("path") or [""])[0])
        if target is None:
            self._send_json({"status": "error", "ok": False,
                             "error": "이 폴더는 자료실에서 열 수 없어요(허용 폴더 밖).",
                             "entries": []}, 400)
            return
        if not target.is_dir():
            self._send_json({"status": "error", "ok": False,
                             "error": "폴더가 아니에요.", "entries": []}, 400)
            return
        rel, root = self._nas_relative(target)
        is_root = bool(root) and target == root
        entries = []
        try:
            with os.scandir(target) as it:
                for de in it:
                    if len(entries) >= self._NAS_MAX_ENTRIES:
                        break
                    if de.name.startswith("."):
                        continue
                    try:
                        is_dir = de.is_dir()
                    except OSError:
                        continue
                    if not is_dir and not de.is_file():
                        continue
                    if self._nas_blocked(de.path):
                        continue
                    if is_dir:
                        size = 0
                        can_view = False
                    else:
                        try:
                            size = de.stat().st_size
                        except OSError:
                            size = 0
                        can_view = self._nas_can_view(_pl.Path(de.path))
                    entries.append({"name": de.name, "path": de.path,
                                    "is_dir": is_dir, "can_view": can_view,
                                    "size": size})
        except OSError as exc:
            self._send_json({"status": "error", "ok": False,
                             "error": "폴더를 읽지 못했어요: %s" % str(exc)[:120],
                             "entries": []}, 500)
            return
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
        parent = ""
        if not is_root:
            parent = str(target.parent)
        self._send_json({
            "ok": True, "status": "success",
            "root": str(root) if root else "",
            "current_path": str(target),
            "parent_path": parent,
            "is_root": is_root,
            "relative_path": rel,
            "count": len(entries),
            "entries": entries,
        })

    def serve_nas_file(self, query):
        target = self._nas_resolve((query.get("path") or [""])[0])
        if target is None or not target.is_file() or not self._nas_can_view(target):
            self._send_json({"error": "media not found"}, 404)
            return
        try:
            import mimetypes as _mt
            content_type = _mt.guess_type(target.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(target.stat().st_size))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except OSError:
            try:
                self._send_json({"error": "media not found"}, 404)
            except Exception:
                pass

    # 261214 수리: 교재관이 "0권 보유"였던 원인은 최상위 폴더만 훑은 것.
    # 하위 폴더(investment/general/chabun_study…)까지 훑고 frontmatter 를 읽는다.
    _TEXTBOOK_SKIP_DIRS = {"archive", "quarantine", "images", "__pycache__"}
    _TEXTBOOK_SKIP_FILES = {"README.md", "TEXTBOOK_DESIGN.md", "TEXTBOOK_RULES.md",
                            "CHABUN_TEXTBOOK_PHILOSOPHY.md"}
    # 화면 필터 칸(전체/기술적 분석/투자·경제/비트코인/부동산/생활·교양)에 없는 폴더는
    # 가까운 칸으로 묶는다. 안 묶으면 배지에 폴더 이름이 그대로 나오고 필터가 안 먹는다.
    _TEXTBOOK_CATEGORY_MAP = {
        "allinone_series": "investment",
        "v2": "investment",
        "daily": "general",
        "mixed": "general",
        "experimental": "general",
    }

    def _textbook_meta(self, path):
        """frontmatter 의 title/channel 만 가볍게 읽는다(전체 파싱 안 함)."""
        title = channel = ""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                head = fh.read(4000)
            if head.startswith("---"):
                end = head.find("\n---", 3)
                fm = head[3:end] if end > 0 else head[3:2000]
                m = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', fm)
                if m:
                    title = m.group(1).strip().strip('"').replace('\\"', '"')
                m = re.search(r'(?m)^channel:\s*"?(.*?)"?\s*$', fm)
                if m:
                    channel = m.group(1).strip().strip('"')
        except Exception:
            pass
        return title, channel

    def _list_textbooks(self):
        from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR
        books = []
        if not _TEXTBOOKS_DIR.exists():
            return books
        for f in sorted(_TEXTBOOKS_DIR.rglob("*.md")):
            rel = f.relative_to(_TEXTBOOKS_DIR)
            if f.name in self._TEXTBOOK_SKIP_FILES:
                continue
            if any(part in self._TEXTBOOK_SKIP_DIRS or part.startswith(".")
                   for part in rel.parts[:-1]):
                continue
            if f.stem.lower() in ("abcdefghijk",):
                continue
            category = rel.parts[0] if len(rel.parts) > 1 else "general"
            category = self._TEXTBOOK_CATEGORY_MAP.get(category, category)
            fm_title, fm_channel = self._textbook_meta(f)
            pdf = f.with_suffix(".pdf")
            has_pdf = pdf.is_file() and pdf.stat().st_size > 0
            books.append({
                "title": fm_title or f.stem.replace("_", " "),
                "channel": fm_channel or "정본 교재",
                "category": category,
                "md_path": str(f),
                "filename": f.name,
                "has_pdf": has_pdf,
                "pdf_path": str(pdf) if has_pdf else "",
            })
        books.sort(key=lambda b: (b["category"], b["title"]))
        return books

    def _send_not_connected(self, path):
        # 2026-12-13 조용한 오류 정리: 아직 연결되지 않은 조회가 빈 목록인 척하지 않도록
        # 실패를 분명히 알린다. items/results는 옛 화면 모양을 깨지 않으려고 함께 둔다.
        msg = "아직 연결되지 않은 조회예요. 자료가 없는 것이 아니라 조회 길이 준비되지 않았어요."
        self._send_json({"ok": False, "status": "error", "error": msg, "message": msg,
                         "items": [], "results": [], "not_connected": True, "path": path}, 503)
        return True


    # 2026-12-13 조회 길 연결: 실제 자료가 있는 길만 연결한다. 없으면 없다고 알린다.
    def _lookup_q(self, query, key, default=""):
        try:
            value = (query or {}).get(key, [default])
            if isinstance(value, list):
                return str(value[0]) if value else default
            return str(value)
        except Exception:
            return default

    def _lookup_feed_items(self, snapshot_iso=None, channel_source="all", pages=6):
        # 이미 도는 수집 뉴스 조회를 그대로 쓴다. 기준 시각을 넘겨 다음 쪽을 이어 받는다.
        import urllib.parse
        import urllib.request
        items, channels, cursor = [], [], None
        for _ in range(pages):
            params = {"scope": "all", "sector": "all", "sort": "latest",
                      "channel": channel_source or "all"}
            if snapshot_iso:
                params["snapshot"] = snapshot_iso
            if cursor:
                params["cursor"] = cursor
            url = "http://127.0.0.1:%s/api/news/feed?%s" % (PORT, urllib.parse.urlencode(params))
            with urllib.request.urlopen(url, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
            if not snapshot_iso and data.get("snapshot"):
                snapshot_iso = data["snapshot"]
            items.extend(data.get("items") or [])
            channels = data.get("channels") or channels
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return items, channels

    def _serve_news_daily_summary(self, query):
        """261214-14: news_summary 테이블의 일별 뉴스 요약 조회 (홈 카드용)."""
        conn = None
        try:
            wanted = self._lookup_q(query, "date").strip().replace(".", "-")
            conn = _get_pg_connection("db5434.env")
            if conn is None:
                self._send_json({"ok": False, "error": "뉴스 요약 DB에 연결하지 못했어요."}, 503)
                return True
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM news_summary")
                total_rows = int(cur.fetchone()[0] or 0)
                cur.execute(
                    """SELECT DISTINCT ON (date(created_at))
                              date(created_at) AS day, summary, created_at
                       FROM news_summary
                       ORDER BY date(created_at) DESC, created_at DESC
                       LIMIT 14"""
                )
                rows = cur.fetchall()
            if not rows:
                self._send_json({
                    "ok": True, "day": "", "count": 0, "headline": "저장된 일별 뉴스 요약이 없어요.",
                    "items": [], "available_days": [], "total_rows": total_rows,
                })
                return True
            by_day = {}
            available_days = []
            for d, summary, created_at in rows:
                ds = d.isoformat() if hasattr(d, "isoformat") else str(d)
                available_days.append(ds)
                by_day[ds] = (summary or "", created_at)
            pick_day = wanted if (wanted and wanted in by_day) else available_days[0]
            raw_text, created_at = by_day[pick_day]
            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            headline = lines[0] if lines else f"{pick_day} 수집 뉴스 요약"
            m_cnt = re.search(r"\((\d+)\s*건\)", headline)
            count_val = int(m_cnt.group(1)) if m_cnt else None
            picked_items = []
            for ln in lines[1:]:
                m_item = re.match(r"^\d+\.\s*(.+)$", ln)
                if m_item:
                    picked_items.append(m_item.group(1).strip())
                elif len(picked_items) < 5:
                    picked_items.append(ln)
                if len(picked_items) >= 5:
                    break
            self._send_json({
                "ok": True,
                "day": pick_day,
                "count": count_val,
                "headline": re.sub(r"^[^\w가-힣]+", "", headline).strip() or headline,
                "items": picked_items[:5],
                "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at or ""),
                "available_days": available_days[:7],
                "total_rows": total_rows,
            })
        except Exception:
            self._send_json({"ok": False, "error": "일별 뉴스 요약을 불러오지 못했어요."}, 503)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        return True

    def _lookup_channel_digest(self, query):
        try:
            kst = ZoneInfo("Asia/Seoul")
            today = datetime.now(kst).date()
            yesterday = today - timedelta(days=1)
            wanted = self._lookup_q(query, "date").strip().replace(".", "-")
            if wanted in ("", today.isoformat()):
                day, snapshot_iso = today, None
            elif wanted == yesterday.isoformat():
                day = yesterday
                snapshot_iso = datetime(yesterday.year, yesterday.month, yesterday.day,
                                        23, 59, 59, tzinfo=kst).isoformat()
            else:
                self._send_json({"status": "error",
                                 "error": "최근 이틀 자료만 채널별로 정리할 수 있어요."}, 400)
                return True
            channel_name = self._lookup_q(query, "channel").strip()
            items, channels = self._lookup_feed_items(snapshot_iso=snapshot_iso, pages=8)
            available_channels = [c.get("name") for c in channels if c.get("name")]
            grouped = {}
            for item in items:
                name = item.get("channel_name") or item.get("source") or "채널 미확인"
                if channel_name and channel_name != "all" and name != channel_name:
                    continue
                grouped.setdefault(name, []).append(item)
            digest = []
            for name, rows in sorted(grouped.items(), key=lambda pair: -len(pair[1])):
                important = [r for r in rows if r.get("important")]
                highlights = [str(r.get("title") or "").strip() for r in (important + rows)
                              if str(r.get("title") or "").strip()][:5]
                latest = str(rows[0].get("title") or "").strip()
                summary = "수집 %d건, 핵심 후보 %d건이에요." % (len(rows), len(important))
                if latest:
                    summary += " 가장 최근 글은 " + latest[:120] + " 이에요."
                digest.append({"channel_name": name, "msg_count": len(rows),
                               "has_posts": True, "summary": summary,
                               "highlights": highlights})
            self._send_json({"status": "success", "date": day.isoformat(),
                             "available_dates": [today.isoformat(), yesterday.isoformat()],
                             "available_channels": available_channels,
                             "channels": digest})
        except Exception:
            self._send_json({"status": "error",
                             "error": "채널별 하루 요약을 조회하지 못했어요."}, 503)
        return True

    def _lookup_stock_news(self, query):
        ticker = self._lookup_q(query, "ticker").strip().upper()
        if not ticker:
            self._send_json({"ok": False, "error": "종목이 필요해요.", "items": []}, 400)
            return True
        aliases = {"NVDA": ["엔비디아", "nvidia"], "TSLA": ["테슬라", "tesla"],
                   "AAPL": ["애플", "apple"], "MSFT": ["마이크로소프트", "microsoft"],
                   "GOOGL": ["구글", "알파벳", "google"], "BTC": ["비트코인", "bitcoin", "btc"],
                   "ETH": ["이더리움", "ethereum", "eth"], "005930": ["삼성전자", "삼전"],
                   "000660": ["하이닉스"]}
        base = ticker.replace("-USD", "").replace(".KS", "").replace(".KQ", "")
        words = aliases.get(base, [base.lower()])
        try:
            feed_items, _channels = self._lookup_feed_items(pages=6)
            shown = []
            for item in feed_items:
                tickers = [str(t).upper() for t in (item.get("tickers") or [])]
                title = str(item.get("title") or "")
                if ticker in tickers or base in tickers or any(w in title.lower() for w in words):
                    stamp = str(item.get("collected_at") or "")
                    try:
                        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                        stamp = moment.astimezone(ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M")
                    except Exception:
                        pass
                    shown.append({"title": title, "url": item.get("url") or "",
                                  "time": stamp,
                                  "source": item.get("channel_name") or item.get("source") or ""})
                if len(shown) >= 8:
                    break
            self._send_json({"ok": True, "ticker": ticker, "items": shown,
                             "message": "" if shown else "해당 종목과 관련된 최근 수집 뉴스가 없어요."})
        except Exception:
            self._send_json({"ok": False, "items": [],
                             "error": "종목 뉴스를 조회하지 못했어요."}, 503)
        return True

    def _lookup_knowledge_search(self, query):
        word = self._lookup_q(query, "q").strip()
        domain = self._lookup_q(query, "domain").strip()
        try:
            limit = max(1, min(int(self._lookup_q(query, "limit", "25") or 25), 50))
        except Exception:
            limit = 25
        if not word:
            self._send_json({"status": "success", "query": word, "count": 0, "results": []})
            return True
        conn = _get_pg_connection("db5435.env")
        if conn is None:
            self._send_json({"status": "error", "results": [],
                             "error": "지식 자료에 연결하지 못했어요."}, 503)
            return True
        try:
            pattern = "%" + word + "%"
            rows = []
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if domain:
                    cur.execute("SELECT concept_id, name, domain, source_type, definition FROM concepts "
                                "WHERE (name ILIKE %s OR definition ILIKE %s) AND domain ILIKE %s "
                                "LIMIT %s", (pattern, pattern, "%" + domain + "%", limit))
                    rows = cur.fetchall()
                if not rows:
                    cur.execute("SELECT concept_id, name, domain, source_type, definition FROM concepts "
                                "WHERE (name ILIKE %s OR definition ILIKE %s) LIMIT %s",
                                (pattern, pattern, limit))
                    rows = cur.fetchall()
            results = [{"id": "concept_%s" % row.get("concept_id"), "name": row.get("name") or "",
                        "domain": row.get("domain") or "", "source_type": row.get("source_type") or "",
                        "definition": row.get("definition") or "",
                        "snippet": (row.get("definition") or "")[:200],
                        "source_chunks": []} for row in rows]
            self._send_json({"status": "success", "query": word,
                             "count": len(results), "results": results})
        except Exception:
            self._send_json({"status": "error", "results": [],
                             "error": "지식 검색을 완료하지 못했어요."}, 503)
        finally:
            conn.close()
        return True

    def _lookup_textbook_content(self, query):
        requested = self._lookup_q(query, "path").strip()
        roots = [(HERMES_HOME / "knowledge" / "textbooks").resolve(),
                 (HERMES_HOME / "knowledge" / "trading_study_notion").resolve(),
                 (HERMES_HOME / "knowledge" / "investment").resolve()]
        try:
            target = Path(requested).resolve()
            if target.suffix.lower() not in (".md", ".txt") or not target.is_file() or \
                    not any(root in target.parents for root in roots):
                raise ValueError("outside textbook roots")
            if target.stat().st_size > 2_000_000:
                self._send_json({"status": "error",
                                 "error": "교재 파일이 너무 커서 화면에서 열 수 없어요."}, 413)
                return True
            self._send_json({"status": "success", "path": str(target),
                             "content": target.read_text(encoding="utf-8", errors="replace")})
        except Exception:
            self._send_json({"status": "error",
                             "error": "교재 본문을 찾지 못했어요. 목록에서 다시 골라 주세요."}, 404)
        return True

    def _lookup_channels(self, query):
        index_path = (HERMES_HOME / "knowledge" / "investment" / "channels_catalog" /
                      "master_37_channels_index.json")
        try:
            raw = json.loads(index_path.read_text(encoding="utf-8"))
            rows = raw.get("channels", []) if isinstance(raw, dict) else raw
            channels = []
            for row in rows:
                if not isinstance(row, dict) or not row.get("channel_name"):
                    continue
                try:
                    file_count = int(row.get("html_file_count") or 0)
                except Exception:
                    file_count = 0
                channels.append({"channel_name": row.get("channel_name"),
                                 "category": row.get("category") or "기타",
                                 "html_file_count": file_count,
                                 "key_sample": row.get("key_sample") or "",
                                 "insights_count": 1 if row.get("key_sample") else 0})
            wanted = self._lookup_q(query, "channel").strip()
            if wanted:
                match = [c for c in channels if c["channel_name"] == wanted]
                insights = ([{"text": match[0]["key_sample"]}]
                            if match and match[0]["key_sample"] else [])
                self._send_json({"status": "success", "channel": wanted,
                                 "total_insights": len(insights), "insights": insights,
                                 "note": "대표 관점 한 건만 기록돼 있어요."})
                return True
            category = self._lookup_q(query, "category").strip()
            word = self._lookup_q(query, "q").strip().lower()
            shown = [c for c in channels
                     if (not category or c["category"] == category)
                     and (not word or word in c["channel_name"].lower()
                          or word in c["key_sample"].lower())]
            counts = {}
            for channel in channels:
                counts[channel["category"]] = counts.get(channel["category"], 0) + 1
            self._send_json({"status": "success", "total_channels": len(channels),
                             "categories": sorted(counts), "category_counts": counts,
                             "channels": shown})
        except Exception:
            self._send_json({"status": "error", "channels": [],
                             "error": "채널 목록을 조회하지 못했어요."}, 503)
        return True

    def _lookup_gten(self, query):
        try:
            concept_dir = HERMES_HOME / "knowledge" / "concepts"
            by_name = {}
            for file_path in sorted(concept_dir.glob("CON-GTEN-*.json")):
                try:
                    row = json.loads(file_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                name = str(row.get("name") or "").strip()
                if not name:
                    continue
                concept = {"name": name, "definition": row.get("definition") or "",
                           "category": row.get("category") or ""}
                if name not in by_name or len(concept["definition"]) > len(by_name[name]["definition"]):
                    by_name[name] = concept
            concepts = sorted(by_name.values(), key=lambda c: c["name"])
            _invest_api.send_gten(self, concepts)
        except Exception:
            self._send_json({"status": "error", "concepts": [], "materials": [],
                             "error": "지텐 자료를 조회하지 못했어요."}, 503)
        return True

    def _lookup_chabun(self, query):
        topics = {"support_resistance": ["지지", "저항"], "breakout_retest": ["돌파", "리테스트"],
                  "ema": ["이동평균", "EMA", "ema"], "trendline_channel": ["추세선", "채널"],
                  "bollinger": ["볼린저"], "fibonacci": ["피보나치"]}
        try:
            limit = max(1, min(int(self._lookup_q(query, "limit", "187") or 187), 187))
        except Exception:
            limit = 187
        topic = self._lookup_q(query, "topic").strip()
        try:
            cases_path = (HERMES_HOME / "knowledge" / "investment" / "telegram_cases" /
                          "chabun_cases_sample.json")
            cases = json.loads(cases_path.read_text(encoding="utf-8"))
            cycles = []
            for case in cases if isinstance(cases, list) else []:
                steps = case.get("steps") or []
                if not steps:
                    continue
                text = " ".join(str(step.get("text") or "") for step in steps)
                if topic and topic in topics and not any(word in text for word in topics[topic]):
                    continue
                entry, last = steps[0], steps[-1]
                direction = "LONG" if "롱" in str(entry.get("text") or "") else \
                    ("SHORT" if "숏" in str(entry.get("text") or "") else "관점")
                result = {"WIN": "PROFIT_TAKE", "LOSS": "LOSS_CUT"}.get(case.get("result"),
                                                                        case.get("result") or "")
                cycles.append({"cycle_id": case.get("case_id") or "", "asset": case.get("asset") or "",
                               "direction": direction, "result": result,
                               "entry": {"date": entry.get("date") or case.get("start_time") or "",
                                         "text": entry.get("text") or ""},
                               "exit": {"date": last.get("date") or case.get("end_time") or "",
                                        "text": last.get("text") or ""}})
                if len(cycles) >= limit:
                    break
            self._send_json({"status": "success", "cycles": cycles, "count": len(cycles),
                             "note": "기록된 사례 표본 기준이에요."})
        except Exception:
            self._send_json({"status": "error", "cycles": [],
                             "error": "차분 자료를 조회하지 못했어요."}, 503)
        return True

    def _lookup_books(self, query):
        try:
            overview = json.loads((DASHBOARD_DIR / "data" / "overview.json").read_text(encoding="utf-8"))
            book = overview.get("book") or {}
            items = []
            for row in book.get("items") or []:
                item = dict(row)
                item["has_content"] = False
                items.append(item)
            self._send_json({"status": book.get("status") or "OBSERVED",
                             "total": book.get("total", len(items)), "items": items,
                             "observed_at": overview.get("observed_at"),
                             "ledger_available": book.get("ledger_available")})
        except Exception:
            self._send_json({"status": "error", "items": [],
                             "error": "저장된 도서 기록을 조회하지 못했어요."}, 503)
        return True

    def _lookup_trade_log(self, query):
        try:
            journal_path = DASHBOARD_DIR / "data" / "invest_journal.json"
            raw = json.loads(journal_path.read_text(encoding="utf-8")) if journal_path.exists() else {}
            rows = raw.get("items") or raw.get("trades") or []
            trades = []
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict):
                    continue
                side = str(row.get("signal") or row.get("side") or "").upper()
                signal = "BUY" if side in ("BUY", "매수") else ("SELL" if side in ("SELL", "매도") else side)
                trades.append({"ticker": row.get("ticker") or row.get("symbol") or "",
                               "signal": signal, "quantity": row.get("quantity") or row.get("shares") or 0,
                               "price": row.get("price") or 0,
                               "closed_pnl": row.get("closed_pnl") or 0,
                               "date": row.get("date") or "",
                               "created_at": row.get("created_at") or row.get("date") or ""})
            self._send_json({"status": "success", "trades": trades, "count": len(trades),
                             "updated_at": raw.get("updated_at"),
                             "note": "" if trades else "아직 기록된 체결 일지가 없어요."})
        except Exception:
            self._send_json({"status": "error", "trades": [],
                             "error": "체결 일지를 조회하지 못했어요."}, 503)
        return True

    def _lookup_morning_archive(self, query):
        """모닝 브리핑 일자별 보관본 (261213 kr4) — 화면이 /api/morning/archive 를 부르는데 없어서 404 였다."""
        import re as _re
        try:
            wanted = self._lookup_q(query, "file", "")
            folder = Path(getattr(self, "BRIEFING_DIR", None)
                          or "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/브리핑")
            items = []
            for fp in sorted(folder.glob("*_모닝브리핑.txt"), reverse=True):
                m = _re.match(r"(\d{4}-\d{2}-\d{2})", fp.name)
                if not m:
                    continue
                items.append({"filename": fp.name, "date": m.group(1)})
            if not items:
                self._send_json({"status": "error", "error": "보관된 아침 보고가 아직 없어요."}, 404)
                return True
            names = [it["filename"] for it in items]
            picked = wanted if wanted in names else names[0]
            content = (folder / picked).read_text(encoding="utf-8", errors="replace")
            self._send_json({"status": "success", "items": items,
                             "selected_file": picked, "content": content})
        except Exception:
            self._send_json({"status": "error", "error": "보관본을 읽지 못했어요."}, 503)
        return True

    def _lookup_morning_report(self, query):
        try:
            payload = self._today_briefing_payload()
            if not payload:
                self._send_json({"status": "error",
                                 "error": "오늘 아침 보고가 아직 만들어지지 않았어요."}, 404)
                return True
            report = payload.get("summary") or payload.get("briefing") or ""
            self._send_json({"status": "success", "report": report,
                             "as_of": str(payload.get("created_at") or "")[:10],
                             "mode": self._lookup_q(query, "mode", "easy")})
        except Exception:
            self._send_json({"status": "error",
                             "error": "아침 보고를 조회하지 못했어요."}, 503)
        return True

    def _lookup_account_balance(self, query):
        candidates = [HERMES_HOME / "services" / "runtime" / "config" / "kis_openapi.env",
                      HERMES_HOME / "services" / "runtime" / "config" / "meritz_openapi.env",
                      HERMES_HOME / "runtime" / "config" / "kis_openapi.env",
                      HERMES_HOME / "runtime" / "config" / "meritz_openapi.env"]
        configured = False
        for candidate in candidates:
            try:
                if candidate.is_file() and candidate.stat().st_size > 0:
                    configured = True
                    break
            except Exception:
                pass
        self._send_json({"status": "success",
                         "data": {"broker": "증권사", "configured": configured,
                                  "balance_available": False, "cash": None, "holdings": []},
                         "message": "증권사 연결 정보가 없어 실제 잔고를 표시하지 않아요."
                         if not configured else
                         "연결 정보는 있지만 실제 잔고 조회는 아직 연결되지 않았어요."})
        return True

    def route_legacy_post_post(self, post_path, query=None):
        if post_path == "/api/news/read":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                ids = body.get("ids") if isinstance(body, dict) else None
                if not isinstance(ids, list) or not ids:
                    raise ValueError("ids required")
                import redis as _redis
                rc = _redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=1,
                                  socket_timeout=1, decode_responses=True)
                added = 0
                for i in ids[:200]:
                    try:
                        added += int(rc.sadd("news:read:jiwoo", str(int(i))) or 0)
                    except (TypeError, ValueError):
                        continue
                self._send_json({"ok": True, "added": added,
                                 "total": int(rc.scard("news:read:jiwoo") or 0)})
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/backlog":
            self.serve_backlog_post()
            return True
        if post_path == "/api/study/wrong-notes":
            self.serve_wrong_notes_post()
            return True
        if post_path == "/api/study-planner":
            self.serve_planner_post()
            return True
        if post_path == "/api/study/attempt":
            self.serve_study_attempt_post()
            return True
        if post_path == "/api/study/memos":
            self.serve_study_memos_post()
            return True
        if post_path == "/api/study/recent":
            self.serve_study_recent_post()
            return True
        if post_path == "/api/approvals/action":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                approval_id = body.get("approval_id", "")
                action = body.get("action", "")
                comment = body.get("comment", "")
                if not approval_id or action not in ("approve", "reject"):
                    self._send_json({"error": "Invalid parameters"}, 400)
                    return True
                self.resolve_approval(approval_id, action == "approve", comment)
                self._send_json({"status": "success", "approval_id": approval_id, "action": action})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/approvals/submit":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                approval_id = body.get("approval_id", f"appr_{int(time.time())}_{uuid.uuid4().hex[:6]}")
                title = body.get("title", "승인 필요")
                detail = body.get("detail", "")
                metadata = body.get("metadata", {})
                self.add_pending_approval(approval_id, {"title": title, "detail": detail, "metadata": metadata})
                self._send_json({"status": "success", "approval_id": approval_id})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/action/trigger":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                query = {}
                for key, value in body.items():
                    query[key] = [str(value)]
                self.serve_action_trigger(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/shop/purchase":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                item_id = int(body.get("item_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.purchase_shop_item(conn, item_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/coupon/use":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                purchase_id = int(body.get("purchase_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.use_inventory_coupon(conn, purchase_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/coupon/unuse":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                purchase_id = int(body.get("purchase_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.unuse_inventory_coupon(conn, purchase_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/quest/complete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                quest_id = int(body.get("quest_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.complete_quest(conn, quest_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/quest/uncomplete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                quest_id = int(body.get("quest_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.uncomplete_quest(conn, quest_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/quest/step":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                quest_id = int(body.get("quest_id", 0))
                step = int(body.get("step", 1))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.step_quest_progress(conn, quest_id, step)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/quick-checkin":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                checkin_type = str(body.get("type", "")).strip()
                val = body.get("val")
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg, fitness
                
                # 1. 체중일 경우 health_body_metrics에 기록
                if checkin_type == "weight" and val is not None:
                    try:
                        fitness.save_body_metrics(conn, {"weight_kg": float(val), "source": "quick_checkin"})
                    except Exception:
                        pass

                # 2. 체크인 타입에 매핑되는 당일 퀘스트 자동 완수
                # water -> diet/recovery, weight -> health, pullup -> workout, reading -> reading/study, pill -> recovery/diet
                metric_map = {
                    "water": "diet",
                    "weight": "diet",
                    "pullup": "workout",
                    "reading": "reading",
                    "pill": "recovery"
                }
                mapped_metric = metric_map.get(checkin_type, checkin_type)
                auto_quests = life_rpg.auto_complete_quests_by_metric(conn, mapped_metric)
                
                # 3. 보상 적립 (기본 체크인 보상 + 퀘스트 보상)
                base_rewards = {
                    "weight": (30, 10),
                    "pullup": (40, 15),
                    "reading": (50, 20),
                    "water": (15, 5),
                    "pill": (15, 5)
                }
                xp, coins = base_rewards.get(checkin_type, (20, 10))
                
                # 프로필에 경험치/마일리지 적립
                prof_res = life_rpg.add_profile_rewards(conn, xp, coins)
                
                conn.close()
                self._send_json({
                    "status": "success",
                    "type": checkin_type,
                    "xp_gained": xp,
                    "coins_gained": coins,
                    "auto_quests": auto_quests,
                    "level": prof_res.get("level"),
                    "leveled_up": prof_res.get("leveled_up", False)
                })
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/goals":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.create_rpg_goal(conn, body)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/goals/update":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                goal_id = int(body.get("goal_id", 0))
                current_val = float(body.get("current_val", 0.0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.update_rpg_goal_progress(conn, goal_id, current_val)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/goals/edit":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                goal_id = int(body.get("goal_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.update_rpg_goal_definition(conn, goal_id, body)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/goals/memo":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                goal_id = int(body.get("goal_id", 0))
                memo = str(body.get("memo", ""))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.update_rpg_goal_memo(conn, goal_id, memo)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/fitness/rpg/goals/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                goal_id = int(body.get("goal_id", 0))
                conn = _fitness_connection()
                from services.runtime.dashboard import life_rpg
                res = life_rpg.delete_rpg_goal(conn, goal_id)
                conn.close()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path.startswith("/api/fitness/"):
            from services.runtime.dashboard import fitness
            try:
                body = _fitness_payload(self)
                conn = _fitness_connection()
                if post_path == "/api/fitness/programs":
                    result = fitness.create_program(conn, body)
                elif post_path == "/api/fitness/sessions/start":
                    result = fitness.start_session(conn, body.get("recovery"))
                elif post_path == "/api/fitness/sessions/recovery":
                    result = fitness.save_recovery(conn, str(body.get("session_id") or ""), body)
                elif post_path == "/api/fitness/sets":
                    result = fitness.save_set(conn, str(body.get("session_id") or ""), body)
                elif post_path == "/api/fitness/sets/clear":
                    result = fitness.clear_set(conn, str(body.get("session_id") or ""), body)
                elif post_path == "/api/fitness/sessions/complete":
                    result = fitness.complete_session(conn, str(body.get("session_id") or ""), body.get("notes", ""), body.get("request_key", ""))
                    try:
                        from services.runtime.dashboard import life_rpg
                        life_rpg.auto_complete_quests_by_metric(conn, "workout")
                    except Exception:
                        pass
                elif post_path == "/api/fitness/sessions/abandon":
                    result = fitness.abandon_session(conn, str(body.get("session_id") or ""), body.get("reason", ""), body.get("request_key", ""))
                elif post_path == "/api/fitness/fasting/start":
                    result = fitness.fasting_start(conn, body)
                elif post_path == "/api/fitness/fasting/stop":
                    result = fitness.fasting_stop(conn, body)
                    try:
                        from services.runtime.dashboard import life_rpg
                        life_rpg.auto_complete_quests_by_metric(conn, "diet")
                    except Exception:
                        pass
                elif post_path == "/api/fitness/coach":
                    result = fitness.coach_context(conn)
                elif post_path == "/api/fitness/diet":
                    result = fitness.save_diet_log(conn, body)
                    try:
                        from services.runtime.dashboard import life_rpg
                        life_rpg.auto_complete_quests_by_metric(conn, "diet")
                    except Exception:
                        pass
                elif post_path == "/api/fitness/diet/delete":
                    result = fitness.delete_diet_log(conn, body)
                elif post_path == "/api/fitness/cardio":
                    result = fitness.save_cardio_session(conn, body)
                    try:
                        from services.runtime.dashboard import life_rpg
                        life_rpg.auto_complete_quests_by_metric(conn, "running")
                        life_rpg.auto_complete_quests_by_metric(conn, "workout")
                    except Exception:
                        pass
                elif post_path == "/api/fitness/cardio/duration":
                    result = fitness.complete_missing_cardio_duration(conn, body)
                elif post_path == "/api/fitness/health/activity":
                    result = fitness.save_health_daily_activity(conn, body)
                elif post_path == "/api/fitness/metrics/body":
                    result = fitness.save_body_metrics(conn, body)
                    try:
                        from services.runtime.dashboard import life_rpg
                        life_rpg.auto_complete_quests_by_metric(conn, "health")
                        life_rpg.auto_complete_quests_by_metric(conn, "diet")
                    except Exception:
                        pass
                else:
                    raise ValueError("지원하지 않는 운동 요청입니다.")
                conn.close()
                self._send_json(result)
            except (ValueError, TypeError, json.JSONDecodeError, fitness.ConflictError) as exc:
                try:
                    conn.close()
                except Exception:
                    pass
                self._send_json({"error": str(exc)}, 400)
            except Exception as exc:
                try:
                    conn.close()
                except Exception:
                    pass
                self._send_json({"error": "운동 기록을 처리하지 못했습니다."}, 500)
            return True
        if post_path == "/api/settings":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 2 <= length <= 8192:
                    raise ValueError("설정 요청 크기를 확인해 주세요.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("설정 형식을 확인해 주세요.")
                allowed = {"watchlist", "briefing_time", "risk_alert", "pdf_enabled", "voice_enabled", "language"}
                if any(key not in allowed for key in body):
                    raise ValueError("지원하지 않는 설정 항목입니다.")
                query = {"action": ["update"]}
                for key, value in body.items():
                    if isinstance(value, (str, bool, int, float)):
                        query[key] = [str(value)]
                    else:
                        raise ValueError("설정값 형식을 확인해 주세요.")
                self.serve_settings(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/chat":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 48_000:
                    raise ValueError("메시지 크기를 확인해 주세요.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("잘못된 요청입니다.")
                self._send_json({"response": "챗봇 기능은 최소 버전에서는 비활성화됨", "status": "minimal"})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/home/snapshot":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 128_000:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                required = ("latest", "briefing", "overview", "news_feed")
                if (not isinstance(body, dict) or any(not isinstance(body.get(key), dict) for key in required)
                        or body.get("news_feed_scope") != "key"):
                    raise ValueError("invalid snapshot")
                payload = {key: body[key] for key in required}
                payload["news_feed_scope"] = "key"
                payload["cached_at"] = datetime.now(timezone.utc).isoformat()
                _write_json_cache(HOME_SNAPSHOT_CACHE_FILE, payload)
                _swr_invalidate("home")
                self._send_json({"ok": True, "cached_at": payload["cached_at"]})
            except (ValueError, TypeError, json.JSONDecodeError):
                self._send_json({"error": "Invalid home snapshot"}, 400)
            return True
        if post_path == "/api/books/request":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 160000:
                    raise ValueError("요청 크기를 확인해 주세요.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict) or not isinstance(body.get("selection"), str):
                    raise ValueError("판본을 선택해 주세요.")
                from libs import books_request_extra as _br; _br.serve_book_request(self, body)
            except (ValueError, TypeError):
                self._send_json({"error": "판본 선택 또는 보충 자료를 확인해 주세요."}, 400)
            except Exception:
                self._send_json({"error": "독서 요청을 접수하지 못했습니다."}, 503)
            return True
        if post_path == "/api/strategy/send_telegram":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                text = body.get("text", "")
                self._send_json({"status": "success", "message": "텔레그램 전송은 최소 버전에서 비활성화"})
            except Exception as e:
                self._send_json({"error": f"전송 오류: {e}"}, 400)
            return True
        if post_path == "/api/chart/vision_analyze":
            self._send_json({"error": "최소 버전에서는 비활성화"}, 501)
            return True

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise ValueError("invalid body size")
            body = json.loads(self.rfile.read(length))
            ticker = body.get("ticker", "")
            import re
            if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}", ticker):
                raise ValueError("invalid ticker")
            import asyncio
            from scripts.chart_delivery import deliver_chart_multi_timeframe
            result = asyncio.run(deliver_chart_multi_timeframe(
                None, None, None, ticker,
                request_id="dashboard:" + ticker, artifact_only=True))
            self._send_json(result, 200 if result.get("ok") else 422)
        except (ValueError, TypeError, json.JSONDecodeError):
            self._send_json({"error": "Invalid request"}, 400)
        except Exception:
            self._send_json({"error": "Chart generation failed; retry later"}, 503)
        return True
        if post_path == "/api/gateway/config/save":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:  # 1MB limit
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                # Convert to query format for the handler
                query = {"content": [body.get("content", "")]}
                self.serve_gateway_config_save(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/gateway/config/validate":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                query = {"content": [body.get("content", "")]}
                self.serve_gateway_config_validate(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/vault/set":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                provider = body.get("provider", "")
                key_name = body.get("key_name", "")
                key_value = body.get("key_value", "")
                if not provider or not key_name:
                    raise ValueError("provider와 key_name 필수")
                query = {
                    "provider": [provider],
                    "key_name": [key_name],
                    "key_value": [key_value]
                }
                self.serve_vault_set(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/vault/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                provider = body.get("provider", "")
                key_name = body.get("key_name", "")
                if not provider or not key_name:
                    raise ValueError("provider와 key_name 필수")
                query = {
                    "provider": [provider],
                    "key_name": [key_name]
                }
                self.serve_vault_delete(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/vault/test":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                provider = body.get("provider", "")
                key_name = body.get("key_name", "")
                if not provider or not key_name:
                    raise ValueError("provider와 key_name 필수")
                query = {
                    "provider": [provider],
                    "key_name": [key_name]
                }
                self.serve_vault_test(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/alert/channel/set":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                channel_id = body.get("channel_id", "")
                channel_type = body.get("channel_type", "")
                config = body.get("config", "")
                enabled = body.get("enabled", True)
                if not channel_id or not channel_type:
                    raise ValueError("channel_id와 channel_type 필수")
                query = {
                    "channel_id": [channel_id],
                    "channel_type": [channel_type],
                    "config": [config],
                    "enabled": [str(enabled).lower()]
                }
                self.serve_alert_channel_set(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/alert/channel/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                channel_id = body.get("channel_id", "")
                if not channel_id:
                    raise ValueError("channel_id 필수")
                query = {"channel_id": [channel_id]}
                self.serve_alert_channel_delete(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/alert/rule/set":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                rule_id = body.get("rule_id", "")
                name = body.get("name", "")
                condition = body.get("condition", "")
                channels = body.get("channels", "")
                severity = body.get("severity", "warning")
                enabled = body.get("enabled", True)
                if not rule_id or not name or not condition:
                    raise ValueError("rule_id, name, condition 필수")
                query = {
                    "rule_id": [rule_id],
                    "name": [name],
                    "condition": [condition],
                    "channels": [channels],
                    "severity": [severity],
                    "enabled": [str(enabled).lower()]
                }
                self.serve_alert_rule_set(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/alert/rule/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                rule_id = body.get("rule_id", "")
                if not rule_id:
                    raise ValueError("rule_id 필수")
                query = {"rule_id": [rule_id]}
                self.serve_alert_rule_delete(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/alert/test":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                channel_id = body.get("channel_id", "")
                message = body.get("message", "테스트 알림")
                if not channel_id:
                    raise ValueError("channel_id 필수")
                query = {
                    "channel_id": [channel_id],
                    "message": [message]
                }
                self.serve_alert_test(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/backup/create":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                query = {}
                self.serve_backup_create(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/backup/restore":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                backup_name = body.get("backup_name", "")
                if not backup_name:
                    raise ValueError("backup_name 필수")
                query = {"backup_name": [backup_name]}
                self.serve_backup_restore(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/backup/prune":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                keep_days = int(body.get("keep_days", 30))
                query = {"keep_days": [str(keep_days)]}
                self.serve_backup_prune(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/stock/master/set":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                ticker = body.get("ticker", "")
                name = body.get("name", "")
                sector = body.get("sector", "")
                exchange = body.get("exchange", "")
                category = body.get("category", "")
                enabled = body.get("enabled", True)
                if not ticker or not name:
                    raise ValueError("ticker와 name 필수")
                query = {
                    "ticker": [ticker],
                    "name": [name],
                    "sector": [sector],
                    "exchange": [exchange],
                    "category": [category],
                    "enabled": [str(enabled).lower()]
                }
                self.serve_stock_master_set(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/stock/master/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                ticker = body.get("ticker", "")
                if not ticker:
                    raise ValueError("ticker 필수")
                query = {"ticker": [ticker]}
                self.serve_stock_master_delete(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/stock/master/import":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                data = body.get("data", "")
                format_type = body.get("format", "json")
                if not data:
                    raise ValueError("data 필수")
                query = {"data": [data], "format": [format_type]}
                self.serve_stock_master_import(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/layout/save":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                cards = body.get("cards", {})
                widgets = body.get("widgets", {})
                global_settings = body.get("global", {})
                query = {
                    "cards": [json.dumps(cards, ensure_ascii=False)],
                    "widgets": [json.dumps(widgets, ensure_ascii=False)],
                    "global": [json.dumps(global_settings, ensure_ascii=False)]
                }
                self.serve_layout_save(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/layout/reset":
            try:
                self.serve_layout_reset({})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        if post_path == "/api/access/control/set":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid request body")
                
                # body의 각 필드를 query 파라미터 형태로 변환
                query = {}
                for key, val in body.items():
                    if isinstance(val, list):
                        query[key] = [json.dumps(val, ensure_ascii=False)]
                    elif isinstance(val, bool):
                        query[key] = [str(val).lower()]
                    else:
                        query[key] = [str(val)]
                
                self.serve_access_control_set(query)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, 400)
            return True
        return False


    # ---- 스킬 탭 (2026-12-15) ----
    _SKILL_ROOTS = None

    def _skill_roots(self):
        """(source 이름, 경로) 목록. 한 번만 계산한다."""
        import os
        if type(self)._SKILL_ROOTS is None:
            roots = []
            nas = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬"
            keyring = os.path.expanduser("~/workspace/custom-skills")
            roots.append(("공용", nas))
            roots.append(("키링", keyring))
            roots.append(("헤르메스", str(HERMES_HOME / "skills")))
            type(self)._SKILL_ROOTS = [(n, p) for n, p in roots if os.path.isdir(p)]
        return type(self)._SKILL_ROOTS

    def _skill_scan(self):
        import os, datetime, re
        out = []
        for source, root in self._skill_roots():
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames
                               if not d.startswith((".", "_")) and ".bak" not in d]
                if "SKILL.md" not in filenames:
                    continue
                fp = os.path.join(dirpath, "SKILL.md")
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                name = os.path.basename(dirpath)
                desc = ""
                try:
                    with open(fp, encoding="utf-8", errors="replace") as f:
                        head = f.read(8000)
                except OSError:
                    head = ""
                m = re.search(r"^---\s*$(.*?)^---\s*$", head, re.S | re.M)
                if m:
                    fm = m.group(1)
                    for key in ("index_description", "description"):
                        km = re.search(r"^" + key + r":\s*(.+)$", fm, re.M)
                        if km:
                            v = km.group(1).strip().strip("'\"")
                            if v:
                                desc = v
                                break
                if not desc:
                    for line in head.splitlines():
                        s = line.strip()
                        if not s or s.startswith(("---", "|", "```", "*", "- ")):
                            continue
                        if s.startswith("#"):
                            s = s.lstrip("# ").strip()
                            if not s:
                                continue
                        if s.startswith(">"):
                            t = s.lstrip("> ").strip()
                            if t.startswith("공용 스킬:") or not t:
                                continue
                            if t.startswith("쉬운 한글 요약:"):
                                t = t.split(":", 1)[1].strip()
                            desc = t
                            break
                        desc = s
                        break
                rel = os.path.relpath(fp, root)
                if source == "공용" and rel.startswith("헤르메스_공용"):
                    source_lbl = "헤르메스 고침" if "고침" in rel else "헤르메스 공용"
                else:
                    source_lbl = source
                kr = _skill_kr().get(name)
                if kr:
                    desc = kr
                out.append({
                    "name": name,
                    "source": source_lbl,
                    "path": rel,
                    "description": desc[:220],
                    "size": st.st_size,
                    "modified": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"),
                })
        return out

    _SHARED_INDEXES = [
        "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skills_index.json",
        "/home/fred9303/workspace/shared-skills/skills_index.json",
    ]

    def _serve_skills_catalog(self, query=None):
        """목차 한 벌만 쓴다. 라우터 인덱스가 있으면 그것을, 없으면 NAS를 직접 훑는다."""
        try:
            import json as _json, os as _os
            idx_path = next((p for p in self._SHARED_INDEXES if _os.path.exists(p)), None)
            if idx_path:
                with open(idx_path, encoding="utf-8") as f:
                    data = _json.load(f)
                rows = []
                for s in data.get("skills", []):
                    rows.append({
                        "name": s.get("name", ""),
                        "source": s.get("group", ""),
                        "path": s.get("path", ""),
                        "description": s.get("description", ""),
                        "size": s.get("size", 0),
                        "modified": "",
                    })
                self._send_json({"status": "success", "skills": rows,
                                 "origin": "router-index", "index": idx_path})
                return
            self._send_json({"status": "success", "skills": self._skill_scan(), "origin": "scan"})
        except Exception as e:
            self._send_json({"status": "error", "error": str(e)}, 500)

    def _serve_skills_body(self, query=None):
        import os
        q = query or {}
        rel = (q.get("path") or [""])[0]
        source = (q.get("source") or [""])[0]
        root = None
        alias = {"헤르메스 공용": "공용", "헤르메스 고침": "공용", "팀 공용": "공용"}.get(source, source)
        for name, r in self._skill_roots():
            if name == alias:
                root = r
                break
        if root is None or not rel:
            self._send_json({"status": "error", "error": "대상을 찾지 못했어요"}, 404)
            return
        full = os.path.realpath(os.path.join(root, rel))
        if not full.startswith(os.path.realpath(root) + os.sep) or not full.endswith("SKILL.md"):
            self._send_json({"status": "error", "error": "허용되지 않은 경로예요"}, 403)
            return
        try:
            with open(full, encoding="utf-8", errors="replace") as f:
                content = f.read()
            self._send_json({"status": "success", "content": content})
        except OSError as e:
            self._send_json({"status": "error", "error": str(e)}, 404)

    def route_legacy_get_get(self, path, query=None):
        if path in ("/team", "/team/", "/team.html"):
            import os as _tv2_os
            _v2_off = _tv2_os.environ.get("TEAM_DASH_V2", "1") == "0" or (
                isinstance(query, dict) and query.get("team_v2", [""])[0] == "0"
            )
            if not _v2_off:
                from routes.team_v2 import serve_team_v2_asset
                if serve_team_v2_asset(self, "team_v2.html", "text/html; charset=utf-8"):
                    return True
            _legacy_team = DASHBOARD_DIR / "team.html"
            if _legacy_team.is_file():
                self._send_compressed(_legacy_team.read_bytes(), "text/html; charset=utf-8", 200, cache_control="no-store")
                return True
        if path == "/parts/team_v2.css":
            from routes.team_v2 import serve_team_v2_asset
            if serve_team_v2_asset(self, "team_v2.css", "text/css; charset=utf-8"):
                return True
        if path == "/parts/team_v2.js":
            from routes.team_v2 import serve_team_v2_asset
            if serve_team_v2_asset(self, "team_v2.js", "application/javascript; charset=utf-8"):
                return True
        if path == "/api/team/v2-snapshot":
            from routes.team_v2 import build_team_v2_snapshot
            self._send_json(build_team_v2_snapshot())
            return True
        _short_html = {
            "/invest": "invest.html",
            "/invest/": "invest.html",
            "/study": "study.html",
            "/study/": "study.html",
            "/music": "music.html",
            "/music/": "music.html",
            "/shift": "shift.html",
            "/shift/": "shift.html",
            "/brief": "brief.html",
            "/brief/": "brief.html",
            "/brief.html": "brief.html",
        }.get(path)
        if _short_html:
            _target = DASHBOARD_DIR / _short_html
            if _target.is_file():
                _data = _target.read_bytes()
                if _short_html == "study.html" and hasattr(self, "_inject_study_assets"):
                    _data = self._inject_study_assets(_data)
                self._send_compressed(_data, "text/html; charset=utf-8", 200, cache_control="no-store")
                return True
        if path == "/api/brief/summary":
            from routes.brief import build_brief_summary
            force = bool(query and query.get("refresh", [""])[0] == "1")
            self._send_json(build_brief_summary(force_refresh=force))
            return True
        if path == "/watch" or path.startswith("/watch/"):
            from routes.watch import WatchRoutes
            if WatchRoutes.route_watch_get_get(self, path, query):
                return True
        if path == "/api/books/requests":
            from libs import books_requests_extra as _b; _b.serve_book_requests(self, query)
            return True
        if path == "/api/books/search":
            from libs import books_search_extra as _bs; _bs.serve_book_search(self, query)
            return True
        if path == "/api/books":
            self._lookup_books(query)
            return True
        if path in {"/api/book/content", "/api/book/pdf"}:
            self._send_not_connected(path)
            return True

        if path == "/api/skills/catalog":
            self._serve_skills_catalog(query)
            return True
        if path == "/api/skills/body":
            self._serve_skills_body(query)
            return True
        if path == "/api/news/read":
            try:
                import redis as _redis
                rc = _redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=1,
                                  socket_timeout=1, decode_responses=True)
                self._send_json({"ok": True, "total": int(rc.scard("news:read:jiwoo") or 0)})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 500)
            return True
        if path in ("/news", "/news/"):
            self._serve_app_asset("news.html")
            return True
        if path in ("/news2", "/news2/"):
            self._serve_app_asset("news2.html")
            return True
        if path == "/api/news":
            self.serve_news_feed(query)
            return True
        if path == "/api/news/feed":
            self.serve_news_feed(query)
            return True
        if path == "/api/news/group":
            self.serve_news_group(query)
            return True
        if path == "/api/home/snapshot":
            self.serve_home_snapshot()
            return True
        if path == "/api/home/market-session":
            self._send_json(_nyse_session_status())
            return True
        if path == "/data/latest.json":
            self.serve_latest_json()
            return True
        if path == "/data/alerts.json":
            self.serve_alerts_json()
            return True
        if path == "/data/incidents.json":
            self.serve_incidents_json()
            return True
        if path == "/api/briefing/today":
            self.serve_today_briefing(refresh=query.get("refresh", [""])[0] == "1")
            return True
        if path == "/api/news/channel-digest":
            self._lookup_channel_digest(query)
            return True
        if path == "/api/news/daily-summary":
            self._serve_news_daily_summary(query)
            return True
        if path == "/api/knowledge/search":
            self._lookup_knowledge_search(query)
            return True
        if path == "/api/knowledge/search/unified":
            self.serve_unified_knowledge_search(query)
            return True
        if path == "/api/knowledge/graph":
            self.serve_knowledge_graph(query)
            return True
        if path == "/api/materials":
            self._send_not_connected(path)
            return True
        if path == "/api/investment/chabun":
            self._lookup_chabun(query)
            return True
        if path == "/api/investment/gten":
            self._lookup_gten(query)
            return True
        if path == "/api/investment/jasanjegop":
            return _invest_api.serve_jasanjegop(self, query)
        if path == "/api/investment/channels":
            self._lookup_channels(query)
            return True
        if path == "/api/investment/infinite-buy":
            return _invest_api.serve_infinite_buy(self, query)
        if path == "/api/investment/vr":
            return _invest_api.serve_vr(self, query)
        if path == "/api/investment/vr-visual":
            return _invest_api.serve_vr_visual(self, query)
        if path == "/api/investment/market-temperature":
            self.serve_market_temperature()
            return True
        if path == "/api/investment/account-balance":
            self._lookup_account_balance(query)
            return True
        if path == "/api/investment/thermometer":
            self.serve_market_temperature()
            return True
        if path == "/api/investment/backtest":
            self.serve_invest_backtest(query)
            return True
        if path == "/api/investment/trade-log":
            self._lookup_trade_log(query)
            return True
        if path == "/api/investment/portfolio-timeline":
            self.serve_portfolio_timeline(query)
            return True
        if path == "/api/investment/strategy-contribution":
            self.serve_strategy_contribution(query)
            return True
        if path == "/api/investment/scenario-simulator":
            self.serve_scenario_simulator(query)
            return True
        if path == "/api/investment/compound-loop":
            self.serve_compound_loop(query)
            return True
        if path == "/api/investment/validation-loop":
            self.serve_validation_loop(query)
            return True
        if path == "/api/investment/price-sources":
            self.serve_price_sources(query)
            return True
        if path == "/api/investment/alert-settings":
            self.serve_investment_alert_settings(query)
            return True
        if path == "/api/investment/watchlist-briefing":
            self.serve_watchlist_briefing(query)
            return True
        if path == "/api/investment/weekly-research":
            self.serve_weekly_research(query)
            return True
        if path == "/api/textbooks":
            try:
                textbooks = self._list_textbooks()
                self._send_json({"status": "success", "textbooks": textbooks, "count": len(textbooks)})
            except Exception as e:
                self._send_json({"status": "error", "message": f"교재 목록 조회 실패: {str(e)}"}, 500)
            return True
        if path == "/api/textbook/content":
            self._lookup_textbook_content(query)
            return True
        if path == "/api/charts/artifacts":
            self.serve_chart_artifacts(query)
            return True
        if path == "/api/charts/history":
            self.serve_chart_history(query)
            return True
        if path == "/api/charts/daily-series":
            self.serve_chart_series(query)
            return True
        if path == "/api/strategy/briefing":
            self.serve_strategy_briefing(query)
            return True
        if path == "/api/company/profile":
            ticker = str(query.get("ticker", [""])[0]).strip().upper()
            if not ticker:
                # 261213-132: 티커 없는 호출은 잘못된 요청(400). 예전에는 503 을 내
                # 서버 장애처럼 보였고 자동검증도 503 을 실패로 읽었다.
                self._send_json({"status": "error",
                                 "message": "티커(ticker)가 필요합니다. 예: /api/company/profile?ticker=NVDA"},
                                400)
                return True
            try:
                from services.runtime.dashboard.company_profile import profile_with_analysis
                self._send_json({"status": "success", "ticker": ticker, "profile": profile_with_analysis(ticker)})
            except Exception as e:
                self._send_json({"status": "error", "message": f"자산·기업 설명 조회 실패: {str(e)}"}, 503)
            return True
        if path == "/api/technical/judgments":
            self.serve_technical_judgments(query)
            return True
        if path == "/api/stock/news":
            self._lookup_stock_news(query)
            return True
        if path == "/api/stock/channel-tags":
            self.serve_stock_channel_tags(query)
            return True
        if path == "/api/morning/report":
            self._lookup_morning_report(query)
            return True
        if path == "/api/morning/archive":
            self._lookup_morning_archive(query)
            return True
        if path == "/api/stock/master":
            self.serve_stock_master_get(query)
            return True
        if path == "/api/media":
            self.serve_chart_media(query)
            return True
        if path == "/api/nas/explore":
            self.serve_nas_explore(query)
            return True
        if path == "/api/nas/file":
            self.serve_nas_file(query)
            return True
        if path == "/today-learned.json":
            # 홈 '오늘 배운 것' 카드가 읽는 파일. 아직 만들어진 자료가 없으면
            # 404 대신 ok:false 를 돌려줘 카드가 조용히 숨는다(요청 실패로 남지 않게).
            try:
                fp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "today-learned.json")
                if os.path.isfile(fp):
                    with open(fp, "r", encoding="utf-8") as fh:
                        self._send_json(json.load(fh))
                else:
                    self._send_json({"ok": False, "reason": "아직 정리된 자료가 없어요."})
            except Exception:
                self._send_json({"ok": False, "reason": "자료를 읽지 못했어요."})
            return True
        if path == "/api/settings":
            self.serve_settings(query)
            return True
        if path == "/api/ops/stats":
            self.serve_ops_stats()
            return True
        if path == "/api/bots/status":
            self.serve_bots_status()
            return True
        if path == "/api/bots/restart":
            self.serve_bot_restart(query)
            return True
        if path == "/api/bots/health":
            self.serve_bots_health(query)
            return True
        if path == "/api/bots/quota":
            self.serve_bots_quota(query)
            return True
        if path == "/api/bots/configs":
            if self.command == "GET":
                self.serve_bot_configs_get(query)
            elif self.command == "POST":
                self.serve_bot_configs_save(query)
            else:
                self._send_json({"status": "error", "message": "지원하지 않는 메서드"}, 405)
            return True
        if path == "/api/investment/workflow":
            self.serve_investment_workflow(query)
            return True
        if path == "/api/investment/strategy-briefing":
            self.serve_strategy_briefing(query)
            return True
        if path == "/api/textbooks/by-ticker":
            self.serve_textbooks_by_ticker(query)
            return True
        if path == "/api/investment/charts-artifacts":
            self.serve_chart_artifacts(query)
            return True
        if path == "/api/model/routing-metrics":
            self.serve_model_routing_metrics(query)
            return True
        if path == "/api/gateway/config":
            self.serve_gateway_config_get(query)
            return True
        if path == "/api/gateway/config/save":
            self.serve_gateway_config_save(query)
            return True
        if path == "/api/gateway/config/validate":
            self.serve_gateway_config_validate(query)
            return True
        if path == "/api/gateway/config/reload":
            self.serve_gateway_config_reload(query)
            return True
        if path == "/api/vault/get":
            self.serve_vault_get(query)
            return True
        if path == "/api/vault/set":
            self.serve_vault_set(query)
            return True
        if path == "/api/vault/delete":
            self.serve_vault_delete(query)
            return True
        if path == "/api/vault/test":
            self.serve_vault_test(query)
            return True
        if path == "/api/alert/config":
            self.serve_alert_config_get(query)
            return True
        if path == "/api/alert/channel/set":
            self.serve_alert_channel_set(query)
            return True
        if path == "/api/alert/channel/delete":
            self.serve_alert_channel_delete(query)
            return True
        if path == "/api/alert/rule/set":
            self.serve_alert_rule_set(query)
            return True
        if path == "/api/alert/rule/delete":
            self.serve_alert_rule_delete(query)
            return True
        if path == "/api/alert/test":
            self.serve_alert_test(query)
            return True
        if path == "/api/backup/list":
            self.serve_backup_list(query)
            return True
        if path == "/api/backup/create":
            self.serve_backup_create(query)
            return True
        if path == "/api/backup/restore":
            self.serve_backup_restore(query)
            return True
        if path == "/api/backup/integrity":
            self.serve_backup_integrity(query)
            return True
        if path == "/api/backup/verify-restore":
            self.serve_backup_verify_restore(query)
            return True
        if path == "/api/backup/prune":
            self.serve_backup_prune(query)
            return True
        if path == "/api/stock/master":
            self.serve_stock_master_get(query)
            return True
        if path == "/api/stock/master/set":
            self.serve_stock_master_set(query)
            return True
        if path == "/api/stock/master/delete":
            self.serve_stock_master_delete(query)
            return True
        if path == "/api/stock/master/import":
            self.serve_stock_master_import(query)
            return True
        if path == "/api/stock/master/export":
            self.serve_stock_master_export(query)
            return True
        if path == "/api/layout" or path == "/api/layout/get":
            self.serve_layout_get(query)
            return True
        if path == "/api/metrics/system":
            self.serve_metrics_system(query)
            return True
        if path == "/api/metrics/llm-proxy":
            self.serve_metrics_llm_proxy(query)
            return True
        if path == "/api/metrics/trace":
            self.serve_metrics_trace(query)
            return True
        if path == "/api/audit/log":
            self.serve_audit_log(query)
            return True
        if path == "/api/access/control":
            self.serve_access_control_get(query)
            return True
        if path == "/api/access/control/test":
            self.serve_access_control_test(query)
            return True
        if path == "/api/cron/history":
            self.serve_cron_history(query)
            return True
        if path == "/api/webapp/info":
            self.serve_webapp_info(query)
            return True
        if path == "/api/knowledge/pipeline-status":
            self.serve_knowledge_pipeline_status(query)
            return True
        if path == "/api/bots/history":
            self.serve_bot_history(query)
            return True
        if path == "/api/approvals/pending":
            self.serve_pending_approvals()
            return True
        if path == "/api/approvals/history":
            self.serve_approvals_history()
            return True
        if path == "/api/approvals/action":
            self.serve_approve_action(query)
            return True
        if path == "/api/action/trigger":
            self.serve_action_trigger(query)
            return True
        if path == "/api/action/jobs":
            self.serve_action_jobs()
            return True
        if path == "/api/fitness/dashboard":
            self.serve_fitness_dashboard()
            return True
        if path == "/api/fitness/session":
            self._send_not_connected(path)
            return True
        if path == "/api/governance/configs":
            self.serve_governance_configs(query)
            return True
        if path == "/api/governance/config":
            self.serve_governance_config(query)
            return True
        if path == "/api/governance/skills":
            self.serve_governance_skills(query)
            return True
        if path == "/api/governance/skill":
            self.serve_governance_skill(query)
            return True
        if path == "/api/governance/contracts":
            self.serve_governance_contracts(query)
            return True
        if path == "/api/governance/contract":
            self.serve_governance_contract(query)
            return True
        if path == "/api/governance/impact":
            self.serve_governance_impact(query)
            return True
        if path == "/api/ops/cron":
            self.serve_cron_jobs()
            return True
        if path == "/api/ops/timers":
            self.serve_timers()
            return True
        if path == "/api/ops/disk-history":
            self.serve_ops_disk_history(query)
            return True
        if path == "/api/ops/backup-status":
            self.serve_ops_backup_status(query)
            return True
        if path == "/api/ops/memory-check":
            self.serve_ops_memory_check(query)
            return True
        if path == "/api/ops/resource-trends":
            self.serve_ops_resource_trends(query)
            return True
        if path == "/api/session/handoff":
            self.serve_session_handoff(query)
            return True
        if path == "/api/session/handoff/history":
            self.serve_session_handoff_history(query)
            return True
        if path == "/api/session/worklog":
            self.serve_session_worklog(query)
            return True
        if path == "/" or path == "/index.html":
            index_path = DASHBOARD_DIR / "index.html"
            if index_path.exists():
                data = index_path.read_bytes()
                self._send_compressed(
                    data,
                    content_type="text/html; charset=utf-8",
                    status_code=200,
                    cache_control="no-cache",
                    extra_headers={"Pragma": "no-cache", "Expires": "0"}
                )
                return True
            return self._fallback_get()
            return self._fallback_get()
        return False
