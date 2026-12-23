"""queue_board command module (QB_1SPLIT_V1)."""
from qb_modules.qb_core import *
from qb_modules import qb_core as _core

def cmd_add(a):
    root = a.root
    # 2026-12-22 명명 이식: qdefer를 우회한 직접 add도 신규 --id/제목 앞
    # 축약 코드명을 거부한다(ticket_naming.validate_name 재사용, qdefer와 동일 규칙).
    # 기존 id(261220-907 날짜형·PROP-650 등)의 조회·완료·반납은 건드리지 않으며,
    # --id 생략 시 자동 발급(날짜-숫자)과 --force/--allow-machine-id(기계 멱등키)만 예외다.
    if not getattr(a, "force", False) and not getattr(a, "allow_machine_id", False):
        try:
            import ticket_naming as _tn
            if getattr(a, "id", ""):
                _ok, _why = _tn.validate_name(a.id)
                if not _ok:
                    say(f"[명명 규칙] --id '{a.id}' 거부: {_why}. 다음 순번은 "
                        "python3 ~/.hermes/scripts/ticket_naming.py next <풀네임>")
                    return 2
            _bad = _tn.title_code_prefix(getattr(a, "title", "") or "")
            if _bad:
                say(f"[명명 규칙] 제목 앞 축약 코드명 '[{_bad}]' 거부: "
                    "풀네임+순번으로 (예: [음악앱-3] ...)")
                return 2
        except Exception:
            pass  # 검사를 못 불러오면 qdefer와 같이 통과(발행 자체를 막지 않음)
    _tid = getattr(a, 'id', None) or ''
    if _tid:
        _hit = _global_id_exists(_tid, root)
        if _hit:
            print(f'🚫 [중복 ID 차단] {_tid} 이미 존재함')
            return 1
    if a.id:
        tid = a.id
    else:
        # 261215-177: 선작업(prework_supply)과 일반 add 가 같은 발급기(예약 잠금 포함)를 쓰게 합친다.
        try:
            from ticket_number import alloc_id as _alloc_id
            tid = _alloc_id(root)
        except Exception:
            tid = next_ticket_id(root)
    if not a.id and _global_id_exists(tid, root):
        # 261215-177: 자동 번호도 한 번 더 확인한다(동시 발급·다른 폴더 누락 대비).
        for _try in range(5):
            tid = next_ticket_id(root)
            if not _global_id_exists(tid, root):
                break
        else:
            print(f'🚫 [중복 ID 차단] 자동 번호 {tid} 가 이미 존재함')
            return 1
    title = a.title.strip()
    _exempt = bool(getattr(a, "approved", False)) or (getattr(a, "source", "") or "").strip() in ("지시", "jiwoo", "승인", "approved")
    # 261214-33: 고정 상한 대신 적응형 문. 지시·결재 승인 건과 번호를
    # 직접 지정한 건은 지금처럼 예외다.
    _src = (getattr(a, "source", "") or "queue_board add").strip()
    # 261220-1325: 자동 발행분은 priority 0~1 이어도 긴급 예외로 보지 않는다.
    # 사람이 직접 올린 긴급·사용자 승인 건만 예외(prio 0~1 통과)로 남긴다.
    _is_auto_issue = _auto_issue(a, title)
    # 261222-SLIM-P1: auto/qa/proposal 24h 중복 및 일일 상한(10/10/5) 하드 게이트 (AUTO_CAP_GATE=0 즉시 OFF)
    if _is_auto_issue and not _exempt:
        try:
            import sys as _s_sg
            _sg_dir = str(Path.home() / ".hermes/shared/lib")
            if _sg_dir not in _s_sg.path:
                _s_sg.path.insert(0, _sg_dir)
            from slim_gates import allow_ticket_create as _sg_allow
            _sg_ok, _sg_reason = _sg_allow(_src, title)
            if not _sg_ok:
                print(f"🚫 [AUTO_CAP_GATE:{_sg_reason}] 자동 티켓 생성 억제: {title[:60]}")
                return 0
        except Exception:
            pass
    # 2026-12-21 muse_3: 보류·제안함 과잉이면 반복 후속은 문이 열려 있어도 새 파일 없이 합친다.
    if _is_auto_issue and re.search(r"후속|영향도|도움말|인자|입력값\s*검증|방어", title):
        _pn = len(list((root / "제안함").glob("*.md"))) if (root / "제안함").exists() else 0
        _hn = len(list((root / "보류").rglob("*.md"))) if (root / "보류").exists() else 0
        if _pn >= 20 or _hn >= 80:
            with open(root.parent / "제안_상한_기록.md", "a", encoding="utf-8") as _lf:
                _lf.write(f"- {now_iso()} 합침(새 파일 없음, 제안함 {_pn}·보류 {_hn}): {title} / 출처 {_src}\n")
            say(f"[합침] 반복 후속은 새 파일 없이 대표 기록에 합쳤습니다: {title}")
            return 0
    _gate_scope = fold_priority(getattr(a, "priority", None)) > 1 or _is_auto_issue
    if _gate_scope:  # 승인 건도 흐름상한 적용(긴급 제외)
        _gate = _adaptive_gate(root, _src)
        _adaptive_gate_log(_src, _gate, root)
        if not _gate["open"]:
            _safe_cap = re.sub(r"[^\w가-힣]+", "_", title)[:40].strip("_") or "작업"
            # 261220-1325: 연쇄 후속은 제안함이 아니라 보류로 보낸다.
            _chain = _is_chain_followup(a, title)
            _where = "기록합침" if _chain else "제안함"
            _pdoc = None
            try:
                if _chain:
                    # 2026-12-21 보류 급증 차단: 연쇄 후속은 새 보류 파일을 만들지 않고 기록으로 합친다.
                    with open(root.parent / "후속_상한_기록.md", "a", encoding="utf-8") as _lf:
                        _lf.write(f"- {now_iso()} 연쇄후속 합침(새 파일 없음): {title} / 출처 {_src}\n")
                    say(f"[합침] 연쇄 후속은 새 파일 없이 후속 기록에 합쳤습니다: {title}")
                    if not a.no_event:
                        post_event({"source": "queue_board", "to": "all",
                                    "task": "[합침] 연쇄 후속 새 파일 없이 기록 합침",
                                    "status": "notice",
                                    "summary": f"{_gate['reason']}. 후속 '{title}'은 기록으로 합쳤습니다."})
                    return 0
                # 2026-12-21 muse_3: 제안함·보류가 완료보다 빨리 늘면 새 파일 없이 대표 기록에 합친다.
                _prop_n = len(list((root / "제안함").glob("*.md"))) if (root / "제안함").exists() else 0
                _hold_n = len(list((root / "보류").rglob("*.md"))) if (root / "보류").exists() else 0
                _repeat = bool(re.search(r"후속|영향도|도움말|인자|입력값\s*검증|방어", title))
                if _prop_n >= 20 or _hold_n >= 80 or (_is_auto_issue and _repeat):
                    with open(root.parent / "제안_상한_기록.md", "a", encoding="utf-8") as _lf:
                        _lf.write(f"- {now_iso()} 합침(새 파일 없음, 제안함 {_prop_n}·보류 {_hold_n}): {title} / 출처 {_src}\n")
                    say(f"[합침] 제안함·보류 상한이라 새 파일 없이 대표 기록에 합쳤습니다: {title}")
                    return 0
                _pdir = root / _where
                _pdir.mkdir(parents=True, exist_ok=True)
                _pdoc = _pdir / f"{datetime.now().strftime('%Y-%m-%d')}_queue_board_적응형문_{_safe_cap}.md"
                if not _pdoc.exists():
                    # 2026-12-22 C: _chain은 위에서 기록 합침 후 return이라
                    # status:보류 머리말 분기는 닿을 수 없어 제거했다.
                    _pdoc.write_text(
                        f"# {title}\n\n적응형 문이 닫혀 티켓 대신 {_where}에 저장했습니다(출처 {_src}).\n\n"
                        + f"- 판정: {_gate['kind']}\n- 사유: {_gate['reason']}\n"
                        + f"- 대기: {_gate['wait']}건 · 최근 하루 완료: {_gate['done_24h']}건 · 최근 하루 생성: {_gate['created_24h']}건\n"
                        + f"- 우선순위: {fold_priority(a.priority)}\n- 우선순위 원표기: {a.priority}\n- 규모: {a.size or '미지정'}\n- 원안 담당: {a.owner}\n"
                        + f"- 자동 발행 여부: {'자동' if _auto_issue else '사람'}\n- 연쇄후속: {'예' if _chain else '아니오'}\n\n"
                        + f"## 내용\n\n{getattr(a, 'content', '')}\n"
                        + ("\n## 합격 기준(DoD)\n- " + (
                            _dod_one_line(getattr(a, 'dod', ''))
                            or _dod_extract(getattr(a, 'content', ''), title)
                            or _dod_derive(title, getattr(a, 'verify_cmd', ''))) + "\n"), encoding="utf-8")
                say(f"[{'보류' if _chain else '제안'}] 적응형 문 닫힘({_gate['kind']}): {_gate['reason']} — 대기 대신 {_where}에 저장: {_pdoc.name}")
            except Exception as _e:
                say(f"[skip] 적응형 문 닫힘({_gate['kind']}): {_gate['reason']} ({_e})")
            if not a.no_event:
                _breaker = _gate["kind"] in ("사고차단기", "폭주차단기")
                post_event({"source": "queue_board", "to": "all" if _breaker else "pickle",
                            "task": f"[{'차단기' if _breaker else '적응형 문'}] {_src} 새 티켓을 만들지 않았습니다",
                            "status": "notice",
                            "summary": (f"{_gate['reason']}. 새 티켓 '{title}'은 {_where}에 남겼습니다. "
                                        + ("이 출처는 사람이 확인할 때까지 정지 후보입니다." if _breaker
                                           else "대기가 짧아지면 문은 저절로 다시 열립니다."))})
            return 0
    _body_chk = str(getattr(a, "body", "") or "") + " " + str(getattr(a, "content", "") or "") + " " + title
    _files_chk = set(re.findall(r'[\w\-./]+\.(?:py|html|js|css|sh|md)', _body_chk))
    _big_size = (str(getattr(a, "size", "") or "").strip() == "큼")
    # 261218-30 (#37673-3): --approved(지시·결재 승인) 티켓은 큰 티켓 형식 거절을 면제한다.
    if ((_big_size or len(_files_chk) >= 3) and not getattr(a, "force", False)
            and not getattr(a, "approved", False)):
        say("[거절] 큰 티켓: 규모가 큼이거나 파일이 3개 이상입니다. 단계별로 쪼개서 발행하세요(한 장에 파일 1~2개, 규모 작음~중간). 각 장은 10분~30분에 끝나야 하고, 부모 번호를 본문에 적으세요. 정말로 쪼갤 수 없는 일이면 --force 를 붙이세요.")
        return 3
    if not _exempt and not getattr(a, "id", None) and not getattr(a, "force", False):
        _cx = _complexity_gate(title, _body_chk)
        if _cx:
            say(_cx)
            return 4
    safe = re.sub(r"[^\w가-힣]+", "_", title)[:40].strip("_") or "작업"
    # _filebase_guard: --file 은 티켓 파일명 자리다. 절대경로가 오면 root 밖에
    # 엉뚱한 파일을 쓰므로 파일명만 취한다(2026-12-15 keyring1-1 실사고).
    # 261220-1290: --file 에 .md 가 아닌 이름(.py/.js/.html 등)이 오면 티켓 파일명으로 쓰지 않는다.
    # 파일명이 .md 가 아니면 대기 목록(glob *.md)에서 빠져 영영 안 잡힌다. 그 값은 대상 파일 힌트로만 남긴다.
    _file_arg = os.path.basename(str(a.file).strip()) if a.file else ""
    _file_arg_target = ""
    if _file_arg and _file_arg.lower().endswith(".md"):
        name = _file_arg
    else:
        name = f"auto_{tid}_{safe}.md"
        if _file_arg:
            _file_arg_target = _file_arg
    # 261217-9910: 제목이 [선작업] 이면 보조 레인에 만든다(대기 숫자를 부풀리지 않게).
    _dest_dir = prework_lane_dir(root) if str(title).strip().startswith("[선작업]") else (root / "대기")
    _dest_dir.mkdir(parents=True, exist_ok=True)
    dest = _dest_dir / name
    if dest.exists():
        say(f"[error] 이미 같은 이름의 티켓이 있습니다: {dest}")
        return 2
    now = datetime.now().astimezone()
    size = size_value(getattr(a, "size", ""))
    if getattr(a, "size", "") and not size:
        say(f"[warn] 규모 '{a.size}' 를 못 읽었습니다. 작음/중간/큼 중 하나로 적어 주세요 (미지정으로 저장).")
    # 261215-59: 새 티켓을 특정 담당으로 고정하려면 사유가 있어야 한다. 없으면 any 로 되돌린다.
    _owner = (a.owner or "any").lower()
    if _owner not in ("any", ""):
        _reason = (getattr(a, "assign_reason", "") or "").strip()
        if not _reason:
            say(f"[담당] '{_owner}' 고정에 사유가 없어 any(공용 풀)로 만들었습니다 — "
                f"고정하려면 --assign-reason '<사유>' 를 붙이세요(261215-59).")
            _owner = "any"
    meta = {"id": tid, "owner": _owner, "priority": fold_priority(a.priority),
            "status": "대기", "size": size, "est": a.est or "30분", "created": now_iso(),
            "title": title, "project": done_project_of(name, title + " " + (a.content or "")),  # 2026-12-17 프로젝트 연계
            "source": a.source or "queue_board add"}
    if str(getattr(a, "priority", "") or "").strip() not in ("1", "2", "5"):
        meta["priority_raw"] = str(getattr(a, "priority", "") or "").strip()
    if _file_arg_target and not meta.get("target_file"):
        meta["target_file"] = _file_arg_target
    # 261219-475: depends_on/after 가 일꾼명이면 비티켓 ID라 입구에서 차단한다.
    _dep_in = str(getattr(a, "depends_on", "") or "").strip().strip("\"'")
    if _dep_in:
        if re.match(r"^(keyring|pickle|muse|hermes|gemini|queing|queuing|nvidia)(_|$|\d)", _dep_in.lower()):
            say(f"[차단] depends_on '{_dep_in}' 은 일꾼 이름입니다. 선행 티켓 번호를 적으세요(261219-475).")
            return 5
        # PROP-626: '["261220-A", "261220-B"]' 목록 문자열을 쉼표 나열로 정규화한다.
        # 예전에는 원문 그대로 저장돼 문자열 비교 소비자(resume 해제 등)가 선행을 못 읽었다.
        _dep_ids_in = _dep_ids(_dep_in)
        if _dep_ids_in:
            meta["depends_on"] = ",".join(_dep_ids_in)
            if meta["depends_on"] != _dep_in:
                say(f"[입구] depends_on 목록 문자열 정규화: {_dep_in} -> {meta['depends_on']}")
        elif _dep_in.strip("[] \t") in ("", "none", "null"):
            pass  # 빈 목록은 선행 없음으로 버린다
        else:
            say(f"[warn] depends_on '{_dep_in}' 에서 티켓 번호를 못 읽었습니다 — "
                "예: 261221-ABC1 또는 261221-ABC1,261221-DEF2 로 적으세요.")
            meta["depends_on"] = _dep_in
    # 261219-475: --approved 티켓은 대상 파일이 444 잠금이어도 ready:true 로 즉시 개방한다.
    if getattr(a, "approved", False):
        meta["ready"] = "true"
    if (getattr(a, "assign_reason", "") or "").strip():
        meta["assign_reason"] = a.assign_reason.strip()
    if a.verify_cmd:
        meta["verify_cmd"] = a.verify_cmd
        meta["verify_source"] = "지정"
    else:
        _auto_v = derive_verify_cmd(title, a.content or "")
        if _auto_v:
            meta["verify_cmd"] = _auto_v
            meta["verify_source"] = "자동"
            say("[검사] 기본 검사를 자동으로 붙였습니다: " + _auto_v)
    if meta.get("verify_cmd"):
        meta["verify_level"] = str(verify_level(meta["verify_cmd"]))
    # 261219-482 입구 관문: 신규 add 는 verify_cmd 와 레시피 태그가 있어야 대기 등록.
    # --approved/지시 승인(_exempt)과 --force 긴급 우회는 막지 않는다. 기존 대기 소급 차단 없음.
    _recipe = str(getattr(a, "recipe", "") or "").strip().lower()
    if not _recipe:
        _m = re.search(r"(?:recipe|레시피)\s*[:：]?\s*(10|[1-9]|custom)", (a.content or "") + " " + title, re.I)
        _recipe = _m.group(1).lower() if _m else ""
    if _recipe:
        meta["recipe"] = _recipe
    # 261221 muse_4: 입구 기본값 — 누락으로 발행을 막지 않고 기본값을 부여해 알린다.
    if not meta.get("verify_cmd"):
        meta["verify_cmd"] = "true"
        meta["verify_source"] = "자동기본"
        meta["verify_level"] = "1"
        say("[입구] verify_cmd 누락 — 기본값 true 부여. 완료 시 증거 기록 필수.")
    if _recipe not in [str(i) for i in range(1, 11)] + ["custom"]:
        meta["recipe"] = "custom"
        say("[입구] recipe 누락 — 기본값 custom 부여.")
    # 261220-COLLAB3: 1줄 합격 기준(DoD) 자동 부착·검증.
    # 지정(--dod) > 본문 합격/완료 기준 줄 > verify_cmd 기반 자동. 기존 티켓 소급 없음.
    _dod_raw = str(getattr(a, "dod", "") or "").strip()
    _dod = _dod_one_line(_dod_raw)
    if _dod_raw and not _dod and not _exempt and not getattr(a, "force", False):
        say("[차단] 입구 관문(261220-COLLAB3): --dod 가 비었거나 자리표시자입니다 — "
            "1줄 합격 기준을 적어 다시 발행하세요. 예: --dod '검사 통과 + 증거 기록'")
        return 7
    if _dod:
        meta["dod"] = _dod
        meta["dod_source"] = "지정"
    else:
        _dod_body = _dod_extract(a.content or "", title)
        if _dod_body:
            meta["dod"] = _dod_body
            meta["dod_source"] = "본문추출"
        else:
            meta["dod"] = _dod_derive(title, meta.get("verify_cmd"))
            meta["dod_source"] = "자동"
            say("[입구] 합격 기준(DoD) 누락 — 자동 부착: " + meta["dod"]
                + " (더 정확히 하려면 --dod '1줄 합격 기준' 을 붙이세요)")
    if not _exempt and not getattr(a, "force", False):
        _missing = []
        if not meta.get("verify_cmd"):
            _missing.append("verify_cmd")
        if _recipe not in [str(i) for i in range(1, 11)] + ["custom"]:
            _missing.append("recipe(1~10/custom)")
        if _missing:
            say("[차단] 입구 관문(261219-482): " + ", ".join(_missing) + " 누락 — --verify-cmd 와 --recipe 1~10/custom 을 붙여 다시 발행하세요.")
            return 6
    # 261218 지우님 지시: 가벼운 작업 구별(tier: light) — 지원팀·엔비디아 레인이 선작업 겸 즉시 처리
    if not meta.get("tier"):
        _ts = title + " " + (a.content or "")[:600]
        _heavy_kw = re.search(r"모듈\s*분리|대규모|재설계|마이그레이션|설치|인증|비밀|결제|삭제|전면\s*전환", _ts)
        _light_kw = re.search(r"조사|검수|정리|요약|목록|색인|매핑|대조|가이드|규칙|문서|라벨|오탈자|표기|확인", _ts)
        if not _heavy_kw and (_light_kw or str(getattr(a, "size", "") or "").upper() == "S"):
            meta["tier"] = "light"
        elif _heavy_kw:
            meta["tier"] = "heavy"
        else:
            meta["tier"] = "normal"
    if not meta.get("stage"):
        meta["stage"] = "실행" if meta.get("tier") == "light" else "선작업"
    # 261218 피클2: target_file 자동 추론 (동일 파일 동시 선점 충돌 방지)
    if not meta.get("target_file"):
        _s = title + " " + (a.content or "")[:1500]
        _hits = []
        for _fn in ("music.html", "shift.html", "index.html", "collab.html", "invest.html", "study.html", "aptech.html", "life.html", "news2.html", "queue_board.py", "factory_supervisor.py"):
            if _fn in _s:
                _hits.append(_fn)
        if not _hits:
            for _kws, _fn in ((("뮤직", "MuseWave", "음악앱"), "music.html"), (("교번",), "shift.html"), (("투자앱", "투자"), "invest.html"), (("공부앱", "공부방"), "study.html"), (("협업관제",), "collab.html"), (("앱테크",), "aptech.html"), (("대시보드", "메인 홈"), "index.html")):
                if any(k in _s for k in _kws):
                    _hits.append(_fn)
                    break
        if _hits:
            meta["target_file"] = ", ".join(_hits[:3])
    # 261218-2차개선: 생성 시 target_file 실재 확인 및 이름 보정(없는 파일은 경고)
    if meta.get("target_file"):
        _tf_parts = [x.strip() for x in str(meta["target_file"]).split(",") if x.strip()]
        _tf_new = []
        _tf_miss = []
        for _tf_x in _tf_parts:
            _tf_got = _resolve_target_name(_tf_x)
            if _tf_got:
                _tf_new.append(_tf_got)
            else:
                _tf_new.append(_tf_x)
                if not os.path.exists(os.path.expanduser(_tf_x)) and not os.path.exists(_tf_x):
                    _tf_miss.append(_tf_x)
        if _tf_new:
            meta["target_file"] = ", ".join(_tf_new)
        if _tf_miss:
            say(f"[warn] files/target_file 오기입 의심: {', '.join(_tf_miss)} 실제 파일 없음 — "
                "철자·경로를 확인해 files:/target_file: 값을 고치세요.")
    # PROP-626: 본문에 적은 files:/target_file: 도 입구에서 검사한다.
    # 오기입이면 경고하고, 메타가 비어 있으면 본문 값을 승격해 파일 잠금이 비지 않게 한다.
    _body_files626 = _body_target_files(a.content or "")
    for _bf626 in _body_files626:
        if not _resolve_target_name(_bf626) and not os.path.exists(os.path.expanduser(_bf626)):
            say(f"[warn] files 오기입 의심: '{_bf626}' 실제 파일 없음 — "
                "철자·경로를 확인해 files:/target_file: 값을 고치세요.")
    if _body_files626 and not meta.get("files") and not meta.get("target_file"):
        meta["target_file"] = ", ".join(_body_files626[:3])
    # 261218 피클2: 미모듈화 통파일이면 모듈 분리 티켓 완료 뒤로 자동 연계
    if not meta.get("depends_on") and meta.get("target_file") and "모듈 분리" not in title:
        _mod_map = {
            "index.html": ("index_src", "261218-9942"),
            "collab.html": ("collab_src", "261218-9943"),
            "aptech.html": ("aptech_src", "261218-9944"),
            "study.html": ("study_src", "261218-9945"),
        }
        _dash = Path("/home/fred9303/.hermes/services/runtime/dashboard")
        for _hf, (_sd, _mid) in _mod_map.items():
            if _hf in str(meta["target_file"]) and not list((_dash / _sd / "modules").glob("*.js")):
                meta["depends_on"] = _mid
                break
    # AA023 연쇄 기본화(2026-12-19): 새 본티켓은 완료 시 후속작업 연쇄가 기본으로 붙는다.
    # [후속]/[선작업] 자체에는 붙이지 않아 무한 연쇄를 막는다. 1장 3단계는 본문 단계로만 둔다.
    if not meta.get("chain") and not title.startswith(("[후속]", "[선작업]")):
        _ct = re.sub(r'[|;"\n\r]+', ' ', title).strip()[:80]
        meta["chain"] = chain_line_for(_ct, title, a.content or "", meta.get("target_file") or "")
    lines = "".join(f'{k}: "{v}"\n' if k not in ("priority",) and not str(v).isdigit()
                    else f"{k}: {v}\n" for k, v in meta.items())
    body = a.content or f"# {title}\n"
    # 261220-COLLAB3: 본문에도 합격 기준 절을 남겨 검수자가 머리말 없이 보게 한다.
    if meta.get("dod") and "합격 기준(DoD)" not in body:
        body = body.rstrip() + "\n\n## 합격 기준(DoD)\n- " + meta["dod"] + "\n"
    # 261216-94: 조사지도 참조 자동 주입 (한 번 조사한 것을 다시 조사하지 않게 강제)
    try:
        _rmap = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
        _hits = []
        if _rmap.is_dir():
            _words = {w for w in re.findall(r"[가-힣]{2,}", title) if len(w) >= 2}
            for _f in sorted(_rmap.glob("*.md")):
                if _f.name == "INDEX.md":
                    continue
                _t = _f.read_text(encoding="utf-8", errors="ignore")
                if _words and len(_words & set(re.findall(r"[가-힣]{2,}", _t))) >= 2:
                    _head = _t.strip().splitlines()[0].lstrip("# ").strip()
                    _res = next((l.split("결론:", 1)[1].strip() for l in _t.splitlines() if "결론:" in l), "")
                    _hits.append(f"- {_head}: {_res} ({_f.name})")
        _sec = "\n## 조사지도 참조\n" + ("\n".join(_hits[:4]) if _hits else "- 해당 없음 — 이번이 신규 조사다. 끝나면 조사지도에 한 장 남긴다.")
        body = body + _sec
    except Exception:
        pass

    # 261214-25: 생성 입구 거름망. 근거 없는 파일 지목·같은 제목 중복이면 대기에 넣지 않는다.
    if not getattr(a, "force", False):
        _ok, _why = _intake_gate(root, tid, title, body, a.source or "", a.no_event)
        if not _ok:
            say(f"[거름망] {tid} 생성 거절 — {_why}")
            _intake_reject(root, tid, title, _why, _intake_targets(title, body), a.source or "")
            return 0
    # 2026-12-16 병목 개선: 상태 기반 승인 체크 (대기 진입 전)
    _approved, _reason = (True, "approved") if getattr(a, "approved", False) else _status_based_approval(meta, root)
    if not _approved:
        # 승인 안 되면 제안함으로 보내거나 사유 기록 후 대기 유지
        meta["gate_reason"] = _reason
        meta["ready"] = "false"
        lines = "".join(f'{k}: "{v}"\n' if k not in ("priority",) and not str(v).isdigit()
                        else f"{k}: {v}\n" for k, v in meta.items())
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f"---\n{lines}---\n\n{body}\n\n"
                        "완료할 때는 진행 기록에 원인, 과정, 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 "
                        "다섯 줄을 적어야 합니다. 하나라도 빠지면 완료로 닫히지 않습니다.\n"
                        "\n## 완료 기록 양식\n- 원인: \n- 과정: \n- 결과: \n- 검증(방법·증거 자리): \n- 교훈/실패 모양: \n"
                        f"\n## 진행 기록\n- {now_iso()} queue_board: 티켓 생성 (승인 대기: {_reason})\n",
                        encoding="utf-8")
        _mirror_after_move(dest)  # 261219-270 생성도 거울
        say(f"[{tid}] 대기 티켓 생성 → {dest} (승인 대기: {_reason})")
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(f"---\n{lines}---\n\n{body}\n\n"
                    "완료할 때는 진행 기록에 원인, 과정, 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 "
                    "다섯 줄을 적어야 합니다. 하나라도 빠지면 완료로 닫히지 않습니다.\n"
                        "\n## 완료 기록 양식\n- 원인: \n- 과정: \n- 결과: \n- 검증(방법·증거 자리): \n- 교훈/실패 모양: \n"
                    f"\n## 진행 기록\n- {now_iso()} queue_board: 티켓 생성\n",
                    encoding="utf-8")
    _mirror_after_move(dest)  # 261219-270 생성도 거울
    if not a.no_event:
        # 261219-475 ⑤: tier:light(가벼운 일)는 #총괄을 거치지 않고 지원팀 토픽으로 바로 깨운다.
        _ev_to = meta["owner"]
        _ev_task = f"[{tid}] 새 티켓: {title}"
        if str(meta.get("tier") or "") == "light":
            _ev_to = "지원팀"
            _ev_task = f"[#지원] [{tid}] 가벼운 티켓: {title}"
        post_event({"source": "queue_board", "to": _ev_to,
                    "task": _ev_task, "status": "assigned",
                    "summary": f"백로그_큐/대기/{name}"})
    # 2026-12-13 피클4: 만드는 순간에도 저장소에 적는다. add 만 빠져 있어서
    # 새 티켓 4건이 곧바로 '저장소에 없음'으로 잡혔다(평가 중 발견).
    _store_sync(tid, "대기", meta["owner"], "add", title)
    n = register_number_map(root, tid, f"대기/{name}", title)
    say(f"[{tid}] 대기 티켓 생성 → {dest}" + (f" · 번호매핑 #{n}" if n else ""))
    suggest_similar_lessons(title, body)
    return 0



def cmd_claim(a):
    import fcntl as _fcntl
    _lock_f = open("/tmp/qb_claim.lock", "w")
    _fcntl.flock(_lock_f, _fcntl.LOCK_EX)
    try:
        _cmd_claim_locked(a)
    finally:
        _fcntl.flock(_lock_f, _fcntl.LOCK_UN)
        _lock_f.close()



def _check_lease_token(a, meta):
    """261223-CORE-040: claim 시 발급된 lease_token 검증 (타 세션 수정·done 원천 거부)."""
    if os.getenv("ARCH_5Y_34_V1", "1") == "0":
        return True, ""
    expected = str((meta or {}).get("lease_token") or "").strip()
    if not expected:
        return True, ""
    caller = str(getattr(a, "who", "") or "").strip().lower()
    if caller in ("supervisor", "총괄팀", "admin") or getattr(a, "force", False):
        return True, ""
    provided = str(getattr(a, "lease_token", "") or os.getenv("QB_LEASE_TOKEN", "")).strip()
    if provided != expected:
        return False, f"LEASE_TOKEN_MISMATCH: 다른 세션이 선점한 티켓입니다 (--lease-token 일치 필요)"
    return True, ""


def _format_handoff_note_3lines(raw_note, summary="", files=""):
    """261223-CORE-040/044: 중단·반납 시 완료 단계·수정 파일·남은 단계 3줄 이어달리기 생성."""
    try:
        from zr_modules import zr_queue as _zrq
        if _zrq.relay_memo_enabled():
            return "\n".join(_zrq.format_relay_memo_lines(raw_note=raw_note, summary=summary, files=files))
    except Exception:
        pass
    txt = str(raw_note or os.getenv("QB_HANDOFF_NOTE", "") or "").strip()
    if txt:
        lines = [ln.strip() for ln in txt.replace(" / ", "\n").splitlines() if ln.strip()]
        while len(lines) < 3:
            lines.append("남은 단계: 미확인(직전 기록 참조)")
        return "\n".join(lines[:3])
    s = str(summary or "").strip() or "중단·반납"
    f = str(files or "").strip() or "없음"
    return f"1) 완료 단계: {s[:80]}\n2) 수정 파일: {f[:80]}\n3) 남은 단계: 검증 및 완료 마감"


def cmd_touch(a):
    """진행 기록을 남긴다 — 파일 시간 갱신(30분 되돌리기 방지) + 상태 이벤트 자동 발행.
    --summary 를 주면 티켓 진행 기록에도 한 줄 적고, --next 로 다음 할 일을 넘길 수 있다."""
    root = Path(a.root)
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 찾지 못했습니다.")
        return 2
    _lok, _lmsg = _check_lease_token(a, meta)
    if not _lok:
        say(f"[거부 · {_lmsg}]")
        return 4
    who = (getattr(a, "who", "") or meta.get("claimed_by")
           or p.parent.name or "queue_board").lower()
    note = (getattr(a, "summary", "") or "").strip()
    try:
        if note:
            append_log(p, f"{who}: {note}")
        # 2026-12-17: 진행 기록을 남기면 임대 만료를 연장한다(그리고 확인 질문 표시를 지운다).
        try:
            _tb = parse(p)[1]
            write_fm(p, meta, _tb, {"lease_until": _lease_until_iso(meta, _tb), "reclaim_asked_at": ""})
        except Exception:
            pass
        os.utime(p, None)
    except Exception as exc:
        say(f"[error] touch 실패: {exc}")
        return 2
    _status_event("진행", "doing", who, meta, p.stem,
                  body=parse(p)[1], summary=note or "진행 중 표시를 남겼습니다.",
                  next_steps=getattr(a, "next", ""), no_event=a.no_event)
    _agent_state_set(who, "working", ticket=str(meta.get('id') or a.id),
                     note="진행 기록 " + (note or "")[:100])
    say(f"TOUCHED:{meta.get('id') or a.id}:{p.parent.name}/{p.name}")
    return 0



def cmd_block(a):
    # 보류로 실제로 넘어가는 경우(외부 사유·반납 누적)는 _close 에서
    # 세 칸(이유·결정할 사람·다시 시작할 날짜)을 검사해 빠지면 막는다.
    # 아래 자동 반납은 보류가 아니라 대기 복귀라 세 칸 대상이 아니다.
    _rsn = str(getattr(a, "reason", "") or getattr(a, "summary", "") or "")
    _ext = any(k in _rsn for k in ("인증", "토큰", "승인", "비밀번호", "외부", "한도"))
    p, meta = find_ticket(a.root, a.id)
    if p:
        _lok, _lmsg = _check_lease_token(a, meta)
        if not _lok:
            say(f"[거부 · {_lmsg}]")
            return 4
    if p and not _ext:
        _bc = int(meta.get("block_bounce_count") or 0) + 1
        if _bc <= 2:
            import re as _re
            txt = p.read_text(encoding="utf-8", errors="ignore")
            txt = txt.replace('status: "진행중"', 'status: "대기"').replace("status: 진행중", "status: 대기")
            _keep_owner = _designated_owner(meta) or "any"
            for ow_line in [ln for ln in txt.splitlines()[:25] if ln.startswith("owner:")]:
                txt = txt.replace(ow_line, f'owner: "{_keep_owner}"', 1)
            for cb_line in [ln for ln in txt.splitlines()[:25] if ln.startswith("claimed_by:")]:
                txt = txt.replace(cb_line, 'claimed_by: ""', 1)
            if "block_bounce_count:" in txt:
                txt = _re.sub(r"block_bounce_count:\s*\d+", f"block_bounce_count: {_bc}", txt, count=1)
            else:
                txt = txt.replace("\n---", f"\nblock_bounce_count: {_bc}\n---", 1)
            if os.getenv("ARCH_5Y_34_V1", "1") != "0":
                _hn3 = _format_handoff_note_3lines(getattr(a, "handoff_note", ""), summary=_rsn, files=getattr(a, "files", ""))
                _hn_yaml = _hn3.replace("\n", " | ").replace('"', "'")
                if "handoff_note:" in txt[:1500]:
                    txt = _re.sub(r"handoff_note:.*", f'handoff_note: "{_hn_yaml}"', txt, count=1)
                else:
                    txt = txt.replace("\n---", f'\nhandoff_note: "{_hn_yaml}"\n---', 1)
                txt = txt.rstrip() + f"\n\n## 이어달리기 체크포인트 (3줄)\n{_hn3}\n"
            txt = txt.rstrip() + f"\n- [자동 반납 #{_bc}] 사유: {_rsn[:120]} -> 공용 풀(any)로 복귀\n"
            wait_p = wait_lane_dir(Path(a.root), meta) / p.name   # 261217-9910
            wait_p.write_text(txt, encoding="utf-8")
            if p != wait_p and p.exists():
                p.unlink()
            _mirror_after_move(wait_p)  # 261219-270 자동반납도 거울
            say(f"♻️ [자동 반납 #{_bc}] {a.id} -> 대기/(any) 복귀 완료 (다른 일꾼이 이어받습니다)")
            _rb_who = (getattr(a, "who", "") or meta.get("claimed_by") or "queue_board").lower()
            _report_block_to_team_bus(a.id, f"자동 반납 #{_bc} — {_rsn[:200]}", who=_rb_who)
            _who_b = (getattr(a, "who", "") or meta.get("claimed_by") or "queue_board").lower()
            _status_event("반납", "queued", _who_b, meta, p.stem, body=txt,
                          summary=f"자동 반납 #{_bc} — 사유: {_rsn[:200]}",
                          next_steps=getattr(a, "next", ""),
                          no_event=a.no_event)
            return 0
    _report_block_to_team_bus(a.id, f"차단(대기 ready=false) — {_rsn[:200]}", who=(getattr(a, "who", "") or meta.get("claimed_by") or "queue_board").lower())
    return _close(a, "blocked", "차단")



def cmd_cancel(a):
    root = a.root
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    who = (a.who or "pickle").lower()
    append_log(p, f"{who}: 취소 — {a.summary or ''}".rstrip(" —"))
    dest = canceled_dir(root) / p.name
    _transition_move(p, dest, meta, parse(p)[1],
                     {"status": "취소", "canceled_at": now_iso(),
                      "canceled_reason": (a.summary or "")[:200]})
    _store_sync(meta.get("id") or a.id, "취소", who, "cancel", meta.get("title") or p.stem)
    _status_event("취소", "canceled", who, meta, p.stem, body=parse(dest)[1],
                  summary=a.summary or "", next_steps=getattr(a, "next", ""),
                  no_event=a.no_event)
    say(f"[{meta.get('id','?')}] → 취소/  {a.summary or ''}")
    return 0



def cmd_handoff(a):
    """담당 에이전트가 멈췄을 때 티켓을 다른 에이전트로 넘긴다(대기/ 그대로).
    넘길 때 체크리스트 필수(261214-47): 본문에 인수인계 체크리스트 절이 있거나
    --checklist 로 넘겨야 한다. 할 일 3~5단계·확인 방법·되돌리기가 없으면
    넘기지 않고 티켓을 제자리에 둔다."""
    root = a.root
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    _lok, _lmsg = _check_lease_token(a, meta)
    if not _lok:
        say(f"[거부 · {_lmsg}]")
        return 4
    _stage_to = (getattr(a, "stage", "") or "").strip()
    if _stage_to:
        return _cmd_stage_handoff(a, root, p, meta, _stage_to)
    if not (getattr(a, "to", "") or "").strip():
        say("[error] --to 를 적어 주세요 (또는 --stage 검수)")
        return 2
    _cl_arg = (getattr(a, "checklist", "") or "").strip()
    _cl_text = _cl_arg or _checklist_section(parse(p)[1])
    _cl_missing = _validate_handoff_checklist(_cl_text)
    if _cl_missing:
        say("=" * 66)
        say(f"[체크리스트 빠짐] [{meta.get('id','?')}] {p.name} — 넘기지 않았습니다")
        say(f"  빠진 것: {', '.join(_cl_missing)}")
        say("  → 본문에 아래 절을 적거나 --checklist 로 넘기세요:")
        say("  ## 인수인계 체크리스트")
        say("  - [ ] 할 일 1단계 (3~5단계)")
        say("  - 확인 방법: 어떻게 검증하는지")
        say("  - 되돌리기: 잘못되면 어떻게 되돌리는지")
        say("=" * 66)
        return 8
    if _cl_arg:
        _m0, _b0 = parse(p)
        write_fm(p, _m0, _b0.rstrip()
                 + "\n\n## 인수인계 체크리스트\n" + _cl_arg + "\n")
    to = a.to.strip().lower()
    origin = meta.get("owner", "")
    # 261222-ASSIGN-LOOP1: 같은 티켓 넘김 반복 차단(입구). 선점이 막힌 티켓을
    # 두 이름 사이에서 8초 간격으로 넘기며 알림만 쌓던 고리를 끊는다.
    # 같은 담당으로의 넘김은 항상 무효, 직전 넘김 뒤 10분 안 재넘김은 막는다.
    # 총괄이 꼭 필요하면 --force 로 한 번 넘길 수 있다.
    if not getattr(a, "force", False):
        if to and to == str(origin or "").strip().lower():
            say(f"[넘김 차단] [{meta.get('id','?')}] 이미 담당이 {to} 입니다. 같은 담당 넘김은 하지 않습니다.")
            return 9
        _ha = str(meta.get("handoff_at") or "").strip()
        try:
            _hdt = datetime.fromisoformat(_ha)
        except Exception:
            _hdt = None
        if _hdt is not None:
            _now = datetime.now(_hdt.tzinfo) if _hdt.tzinfo else datetime.now()
            _age = (_now - _hdt).total_seconds()
            if 0 <= _age < 600:
                say(f"[넘김 차단] [{meta.get('id','?')}] 직전 넘김 뒤 {int(_age)}초밖에 안 됐습니다. 10분 안 재넘김은 막습니다(담당 {origin} 유지, 총괄 강행은 --force).")
                return 9
    had_resume = bool(meta.get("resume_after"))
    append_log(p, f"{a.who or 'pickle'}: 담당 {origin} → {to} 인수인계 — {a.summary or ''}".rstrip(" —") + (" (다시 시작 대기 해제)" if had_resume else ""))
    meta = {k: v for k, v in meta.items() if k != "resume_after"}  # 넘기면 대기 시간도 푼다
    write_fm(p, meta, parse(p)[1], {"owner": to, "origin_owner": origin,
                                   "fallback_owner": to, "handoff_at": now_iso(),
                                   "handoff_reason": (a.summary or "")[:200]})
    # 폴더도 새 주인을 따라간다(2026-12-13 muse 지적). 진행중/<A> 티켓을 <B>에게 넘기면 파일이
    # <A> 폴더에 남아, 자기 폴더만 보는 도구와 1인1티켓 규칙이 그 티켓을 못 본다.
    moved = ""
    try:
        parent = p.parent
        if parent.parent.name == "진행중" and parent.name != to:
            dst_dir = parent.parent / to
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / p.name
            p = _transition_move(p, dst)
            _cur_meta, _cur_body = parse(p)  # 지금 파일의 frontmatter 기준으로 고친다(옛 meta 로 덮으면 owner 가 되돌아간다)
            write_fm(p, _cur_meta, _cur_body, {"claimed_by": "", "claimed_at": ""})
            append_log(p, f"{a.who or 'pickle'}: 폴더 진행중/{to} 로 이동")
            moved = f" · 폴더 진행중/{to} 로 이동"
        elif parent.parent.name == "대기":
            moved = " · 대기/ 그대로"
    except Exception as exc:  # 이동 실패가 인수인계 자체를 막지는 않는다
        moved = f" (폴더 이동 실패: {exc})"
    _status_event("넘김", "assigned", (a.who or "pickle").lower(), meta, p.stem,
                  body=parse(p)[1],
                  summary=f"담당 {origin} → {to}. {a.summary or ''}".strip(),
                  next_steps=getattr(a, "next", "") or _extract_next_steps(parse(p)[1]),
                  to=to, no_event=a.no_event)
    _store_sync(meta.get("id") or a.id, "진행중" if p.parent.parent.name == "진행중" else "대기",
                a.who or "pickle", "handoff", meta.get("title") or p.stem)
    say(f"[{meta.get('id','?')}] owner {origin} → {to}{moved}")
    return 0



def cmd_release(a):
    """밖에서 지켜보는 쪽(감시자·조율)이 티켓을 대기로 돌리며 다시 시작할 시간을 적는다.

    한도에 걸린 일꾼은 스스로 적을 수 없기 때문에, 이 명령은 일꾼이 아니라
    감시자·조율 쪽이 쓴다. 시간이 안 지난 티켓은 next/claim이 가져가지 못하고,
    시간이 지나면 다시 가져갈 수 있다. handoff(넘기기)는 시간과 관계없이 된다.
    """
    root = a.root
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    who = (a.who or "queue_board").lower()
    # [261216-230] state_reservation: 반납 시 파일 예약 해제
    try:
        import state_reservation as _sr
        for _sf in [x.strip() for x in str(meta.get("files") or "").split(",") if x.strip()]:
            _sr.release_file(_sf, str(meta.get("claimed_by") or who), str(meta.get("id") or a.id))
    except Exception:
        pass
    # [261219-214 / 제안 470] resume_after 파싱을 먼저 수행해 정상 재개대기·오배정 반납은 2-strike에서 제외한다.
    _explicit_resume = bool(getattr(a, "resume_after_minutes", 0) or (getattr(a, "resume_after", "") or "").strip())
    until = datetime.now() + timedelta(minutes=30)
    if getattr(a, "resume_after_minutes", 0):
        until = datetime.now() + timedelta(minutes=a.resume_after_minutes)
    elif (getattr(a, "resume_after", "") or "").strip():
        until = parse_resume(a.resume_after)
        if until is None:
            say(f"[error] 다시 시작할 시간 형식이 잘못됐습니다: {a.resume_after} (예: 2026-12-12 04:00)")
            return 2

    _reason = (getattr(a, "reason", "") or "").strip()
    _no_strike_reasons = {"한도", "재개대기", "오배정"}
    _body_cur = parse(p)[1]
    _claimed_at = str(meta.get("claimed_at") or "").strip()
    _is_sup = (str(meta.get("assigned_by") or "").strip() == "supervisor")
    _unworked_sup = False
    if _is_sup and _claimed_at:
        _c_prefix = _claimed_at[:16]
        _auto_markers = ("queue_board:", "ticket_wake:", "target_file 보정", "대기 → 진행중", "선점, 조사 시작")
        _has_work = False
        for _ln in _body_cur.splitlines():
            _s = _ln.strip()
            if _s.startswith("## 진행 기록 ·"):
                _has_work = True
                break
            if _s.startswith("- 202") and _s[2:18] >= _c_prefix:
                if not any(_m in _s for _m in _auto_markers):
                    _has_work = True
                    break
        _unworked_sup = not _has_work

    _skip_strike = (
        bool(getattr(a, "no_strike", False))
        or (_reason in _no_strike_reasons)
        or (_explicit_resume and until is not None and until > datetime.now())
        or _unworked_sup
    )

    # 2026-12-14 2-strike auto-quarantine
    _rcnt = int(meta.get("release_count") or 0)
    if not _skip_strike:
        _rcnt += 1
        meta["release_count"] = str(_rcnt)
    if (not _skip_strike) and _rcnt >= 2:
        # 2026-12-22 보류 폐지: 보류/로 보내지 않고 대기/에서 ready=false+blocked_reason으로 격리
        meta["status"] = "대기"
        meta["ready"] = "false"
        meta["claimed_by"] = ""
        meta["blocked_reason"] = f"2회 연속 실패/반납 자동 격리 (by {who}) — 총괄팀 결정 필요"
        meta["hold_reason"] = meta["blocked_reason"]
        if not str(meta.get("decision_owner") or "").strip():
            meta["decision_owner"] = "총괄팀"
        if _explicit_resume and until is not None:
            meta["resume_after"] = until.strftime(RESUME_FMT)
        dest = wait_lane_dir(root, meta) / p.name
        _note = f"{chr(10)}- {now_iso()} [자동격리] 2회 연속 실패/반납으로 대기 차단(ready=false){chr(10)}"
        if p != dest:
            _transition_move(p, dest, meta, _body_cur + _note)
        else:
            write_fm(p, meta, _body_cur + _note)
        _record_lesson(meta.get("id", p.stem), p.name, f"2회 연속 실패/반납 ({who})")
        _status_event("반납", "warning", who, meta, p.stem, body=parse(dest)[1],
                      summary="2회 연속 실패/반납으로 대기에서 차단(ready=false) 격리했습니다.",
                      next_steps=getattr(a, "next", ""), to="총괄팀",
                      no_event=a.no_event)
        say(f"[자동격리 → 대기/차단] {p.name} 2회 연속 실패/반납 -> 대기 ready=false 격리 및 총괄팀 알림 완료")
        _report_block_to_team_bus(meta.get("id") or a.id,
                                  f"2회 연속 실패/반납 자동격리 — {(a.summary or '')[:200]}", who=who)
        # 261220-924 (5): 2회 실패·반납 → 제미나이(#코어) 자동 설계 중재 ask (티켓당 1회)
        try:
            if os.getenv("QB_MEDIATION_V1", "1") != "0":
                import team_bus as _tb924b
                _mk = "team:mediation:" + str(meta.get("id") or a.id)
                if _tb924b.redis("SET", _mk, "1", "NX", "EX", "604800") == "OK":
                    _tb924b.ask("#코어",
                        "[중재요청] %s 가 2회 연속 반납/실패로 격리됐습니다. 설계 중재(분할/범위 축소) 의견 부탁해요. 사유: %s" % (
                            meta.get("id") or a.id, (a.summary or "")[:200]),
                        source="queue_board", ticket=str(meta.get("id") or a.id))
                    say("[중재] #코어(gemini_agent)에 설계 중재 ask 발송")
        except Exception:
            pass
        return 0
    prev = meta.get("claimed_by") or p.parent.name
    meta2 = {k: v for k, v in meta.items() if k != "resume_after"}
    updates = {"status": "대기", "claimed_by": "", "released_from": prev,
               "released_at": now_iso()}
    if os.getenv("ARCH_5Y_34_V1", "1") != "0" and (getattr(a, "handoff_note", "") or os.getenv("QB_HANDOFF_NOTE", "") or getattr(a, "summary", "")):
        _hn3_r = _format_handoff_note_3lines(getattr(a, "handoff_note", ""), summary=getattr(a, "summary", ""), files=getattr(a, "files", ""))
        updates["handoff_note"] = _hn3_r.replace("\n", " | ")
        append_log(p, f"이어달리기 체크포인트: {updates['handoff_note'][:200]}")
    if until is not None:
        updates["resume_after"] = until.strftime(RESUME_FMT)
        log_line = f"{who}: 한도 초기화 대기 — {until.strftime(RESUME_FMT)} 뒤에 다시 시작"
    else:
        log_line = f"{who}: 대기로 돌림 — {a.summary or ''}".rstrip(" —")
    append_log(p, log_line)
    _rel_body = parse(p)[1]
    try:
        from zr_modules import zr_queue as _zrq
        if _zrq.relay_memo_enabled():
            _rel_body, _rel_hn = _zrq.append_relay_memo_section(
                _rel_body,
                who=meta.get("claimed_by") or who,
                stage=meta.get("stage", ""),
                action="release",
                raw_note=getattr(a, "handoff_note", ""),
                summary=getattr(a, "summary", "") or "",
                files=getattr(a, "files", "") or meta.get("files", ""),
                next_point=getattr(a, "next", "") or "",
            )
            if _rel_hn:
                updates["handoff_note"] = _rel_hn
    except Exception:
        pass
    _wd = wait_lane_dir(root, meta2)
    if p.parent != _wd:
        _transition_move(p, _wd / p.name, meta2, _rel_body, updates)
    else:
        write_fm(p, meta2, _rel_body, updates)
    tid = meta.get("id") or a.id
    _agent_state_set(meta.get("claimed_by") or prev or who, "idle", ticket="",
                     note="반납(대기) " + str(tid))
    _store_sync(tid, "대기", who, "release", meta.get("title") or p.stem)
    _r_tag = f" [사유:{_reason}]" if _reason else (" [no-strike]" if _skip_strike else "")
    if until is not None:
        say(f"[대기 반납] [{tid}] → 대기/ (다시 시작: {until.strftime(RESUME_FMT)}){_r_tag}  {a.summary or ''}")
    else:
        say(f"[대기 반납] [{tid}] → 대기/{_r_tag}  {a.summary or ''}")
    _cl_rel = (getattr(a, "checklist", "") or "").strip()
    if _cl_rel:
        _mw, _bw = parse(root / "대기" / p.name)
        write_fm(root / "대기" / p.name, _mw, _bw.rstrip()
                 + "\n\n## 인수인계 체크리스트\n" + _cl_rel + "\n")
    _status_event("반납", "queued", who, meta, p.stem,
                  body=parse(root / "대기" / p.name)[1],
                  summary=(f"{until.strftime(RESUME_FMT)} 뒤에 다시 시작. {a.summary or ''}".strip()
                           if until is not None else (a.summary or "")),
                  next_steps=getattr(a, "next", ""), no_event=a.no_event)
    _report_block_to_team_bus(meta.get("id") or a.id,
                              f"반납 — {(a.summary or _reason or '')[:200]}", who=who)
    return 0



def cmd_rework(a):
    """가짜 완료 재작업을 보고·넘긴다 (261213-50)."""
    root = Path(a.root)
    if getattr(a, "list", False) or not getattr(a, "id", ""):
        rows = []
        for p in pending_files(root):
            meta, _ = parse(p)
            if (meta.get("rework_from") or "").strip():
                rows.append((meta.get("id") or p.stem, meta.get("owner") or "",
                             meta.get("rework_from") or "", str(meta.get("rework_count") or "1"),
                             meta.get("rework_reason") or ""))
        say(f"# 가짜 완료 재작업 대기 ({len(rows)}건)")
        for tid, owner, frm, n, why in rows:
            say(f"- [{tid}] owner={owner} · 가짜 낸 쪽={frm} · {n}번째 · {why[:80]}")
        if not rows:
            say("- 없음")
        return 0
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    faker = _norm_who(getattr(a, "who", "") or meta.get("claimed_by") or meta.get("rework_from"))
    _record_lesson(meta.get("id", p.stem), p.name, f"가짜 완료 재작업: {getattr(a, 'summary', '')[:100]}")
    res = handoff_fake_rework(p, meta, parse(p)[1], faker,
                              getattr(a, "summary", "") or "수동 인계", root=root,
                              announce=not a.no_event,
                              taker=getattr(a, "to", "") or None,
                              dry=getattr(a, "dry_run", False))
    return 0 if res else 1



def cmd_ban(a):
    """가짜 완료 장부 보기·걸기·풀기 (261212-277)."""
    st = _refresh_state_cache()
    led = st.get("fake_completions") or {}
    bans = st.get("fake_banned") or {}
    if not isinstance(led, dict):
        led = {}
    if not isinstance(bans, dict):
        bans = {}
    if getattr(a, "clear", False):
        w = _norm_who(getattr(a, "who", ""))
        if not w:
            say("[error] --clear 에는 --who 가 필요합니다.")
            return 2
        led.pop(w, None)
        bans.pop(w, None)
        st["fake_completions"] = led
        st["fake_banned"] = bans
        save_state(st)
        global _STATE_CACHE
        _STATE_CACHE = st
        say(f"BAN_CLEARED:{w}")
        return 0
    if _norm_who(getattr(a, "who", "")) and not getattr(a, "list", False):
        w = _norm_who(a.who)
        bans[w] = {"banned_at": now_iso(), "strikes": fake_strikes(w),
                   "reason": (getattr(a, "summary", "") or "수동 지정")[:300], "handed_over": []}
        st["fake_completions"] = led
        st["fake_banned"] = bans
        save_state(st)
        _STATE_CACHE = st
        moved = handover_hermes_tickets(w, root=Path(a.root))
        bans[w]["handed_over"] = moved
        save_state(st)
        _STATE_CACHE = st
        say(f"BANNED:{w}: 가짜 완료 {fake_strikes(w)}회 · 넘긴 헤르메스 티켓 {len(moved)}건")
        return 0
    say(f"# 가짜 완료 장부 (기준 {FAKE_BAN_THRESHOLD}회 = 헤르메스 티켓 배제)")
    if not led:
        say("- 기록 없음")
    for w in sorted(led):
        rec = led[w] or {}
        flag = "금지" if w in bans else "경고"
        say(f"- {w}: {rec.get('count', 0)}회 [{flag}] 최근 {rec.get('last', '')}")
        for r in (rec.get("reasons") or [])[-2:]:
            say(f"    · {r}")
    if bans:
        say("## 금지 중")
        for w in sorted(bans):
            b = bans[w] or {}
            say(f"- {w}: {b.get('banned_at', '')} · 넘긴 티켓 {len(b.get('handed_over') or [])}건")
    return 0

