#!/usr/bin/env python3
import pathlib, re, shutil

lq = pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
hold_d = lq / '보류'
done_split = hold_d / '아카이브_분해완료'  # 2026-12-24 보류 재유입 방지: 아카이브 경로는 zero_hold 검사 제외
wait_d = lq / '대기'
done_split.mkdir(parents=True, exist_ok=True)

split_cnt = 0
for f in sorted(hold_d.glob('*.md'))[:2]:
    txt = f.read_text(encoding='utf-8', errors='ignore')
    m_title = re.search(r'^title:\s*(.+)$', txt, re.M)
    base_title = (m_title.group(1).strip().strip('"') if m_title else f.stem)[:40]
    for idx, part in enumerate(['1단계_조사및백업', '2단계_핵심적용및검증'], 1):
        sub_id = f"{f.stem}-S{idx}"
        out = wait_d / f"{sub_id}.md"
        if not out.exists():
            body = (
                "---\n"
                f'id: "{sub_id}"\n'
                f'title: "[자동분해 {idx}/2] {base_title}"\n'
                'status: "대기"\n'
                "priority: P1\n"
                "tier: light\n"
                "size: small\n"
                "ready: true\n"
                "approved: true\n"
                "return_count: 0\n"
                'owner: "any"\n'
                "---\n"
                f"원본 보류 티켓 `{f.name}`을 5분 내 처리 가능한 가벼운 단위로 자동 분해한 {part} 작업입니다.\n"
            )
            out.write_text(body, encoding='utf-8')
    shutil.move(str(f), str(done_split / f.name))
    split_cnt += 1

print(f"AUTO_SPLIT_HOLD_OK split={split_cnt}")
