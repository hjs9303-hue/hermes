from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output')


def _load_font(size=18):
    font_paths = [
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf',
    ]
    for fp in font_paths:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _save_pdf(png_path: Path):
    pdf_path = png_path.with_suffix('.pdf')
    Image.open(png_path).save(pdf_path, 'PDF', resolution=200.0)
    return pdf_path


def make_problem_template(subject: str, types: list[dict], out_name: str):
    font = _load_font(18)
    img = Image.new('RGB', (1240, 1754), 'white')
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), f'{subject} 유형별 문제 풀이 템플릿', font=font, fill='black')
    draw.text((40, 90), '사용법: 각 유형 아래 빈칸에 문제 번호와 풀이 과정을 적으세요.', font=font, fill='black')
    y = 150
    for t in types:
        title = t['title']
        headers = t['headers']
        draw.rectangle([30, y-10, 1210, y+20], fill='#E8E8E8')
        draw.text((40, y), title, font=font, fill='black')
        y += 40
        for i in range(3):
            yy = y + i * 28
            for j, h in enumerate(headers):
                x = 40 + j * 140
                draw.rectangle([x, yy, x + 130, yy + 24], outline='gray')
                draw.text((x + 4, yy + 2), h, font=font, fill='black')
        y += 108
    png_path = OUT_DIR / out_name.replace('.pdf', '.png')
    img.save(png_path)
    return _save_pdf(png_path)


def make_concept_graph(subject: str, center: str, connections: list[dict], out_name: str):
    font = _load_font(18)
    img = Image.new('RGB', (1240, 1754), 'white')
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), f'{subject} 용어·공식 연결 그래프', font=font, fill='black')
    draw.text((40, 90), f'중심 용어: {center}', font=font, fill='black')

    nodes = [(620, 220, center, '#2196F3')]
    for idx, conn in enumerate(connections):
        x = 200 + (idx % 3) * 300
        y = 420 + (idx // 3) * 220
        nodes.append((x, y, f"{conn['term']}\n{conn['formula']}", conn['color']))

    for x, y, label, color in nodes:
        draw.rounded_rectangle([x-110, y-40, x+110, y+40], radius=10, fill=color, outline='black')
        draw.multiline_text((x, y), label, font=font, fill='white', anchor='mm')

    cx, cy = nodes[0][0], nodes[0][1]
    for x, y, *_ in nodes[1:]:
        draw.line([(cx, cy+50), (x, y-50)], fill='gray', width=3)
        draw.polygon([(x, y-50), (x-10, y-60), (x+10, y-60)], fill='gray')

    draw.multiline_text(
        (620, 780),
        '연결 규칙:\n용어 → 공식 → 과목 → 패턴 키워드\n중심 용어를 바꿔 같은 구조로 반복 연습하면\n문제 유형을 패턴으로 인식하는 속도가 빨라집니다.',
        font=font, fill='black'
    )
    png_path = OUT_DIR / out_name.replace('.pdf', '.png')
    img.save(png_path)
    return _save_pdf(png_path)


def make_repeat_cycle(subject: str, rows: list[list[str]], out_name: str):
    font = _load_font(18)
    img = Image.new('RGB', (1240, 1754), 'white')
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), f'{subject} 반복 학습 사이클 표', font=font, fill='black')
    draw.text((40, 90), '7일 주기로 패턴을 자동 재등장시켜 장기기억으로 전환합니다.', font=font, fill='black')

    headers = ['Day', '학습 내용', '시간(분)', '시험유형', '정답률목표', '복습포인트', '다음주기']
    col_widths = [70, 240, 80, 100, 100, 180, 80]
    x_starts = [40]
    for w in col_widths[:-1]:
        x_starts.append(x_starts[-1] + w + 10)

    for r_idx, row in enumerate(rows):
        vals = headers if r_idx == 0 else row
        for c_idx, val in enumerate(vals):
            x = x_starts[c_idx]
            y = 150 + r_idx * 70
            w = col_widths[c_idx]
            face = '#E8E8E8' if r_idx == 0 else ('#FFF9C4' if r_idx % 2 == 0 else 'white')
            draw.rounded_rectangle([x, y, x + w, y + 60], radius=6, fill=face, outline='gray')
            draw.multiline_text((x + w // 2, y + 30), val, font=font, fill='black', anchor='mm')

    draw.multiline_text(
        (620, 780),
        '사용 팁:\nDay1 오답은 Day3에, Day3 오답은 Day5에 재등록.\n오답 패턴이 2회 반복되면 개념 오류로 판단하세요.',
        font=font, fill='black'
    )
    png_path = OUT_DIR / out_name.replace('.pdf', '.png')
    img.save(png_path)
    return _save_pdf(png_path)
