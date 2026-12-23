# Concept Graph Session — 2026-08-05

## Corpus State
- Total concept files: 114
- Subject split: 기계일반 90, NCS 15, 법규 8, 기타 1
- Concept graph edges extracted: 201
- Isolated nodes: 6

## Hub Top20 Summary
- `축` is degree-overloaded (49) due to filename mentions; treat degree-only rankings as noisy without context weighting.
- Core hubs confirmed by score: `변형률`, `기어`, `엔트로피`, `터빈`, `펌프`, `베어링`
- Hub Candidates needing connection review: `브레이튼_사이클`, `엔탈피`, `응력의_기본`, `카르노_사이클`, `디젤_사이클`, `오토_사이클`
- Surprising candidate: `벨트체인` (degree 1, but exam/confusion elevated)

## Isolated Nodes
- `베르누이_방정식` is a false isolated: it is a fluid-mechanics core concept but graph extractor missed links to `압력_제어`, `유량_제어`, `층류과_난류`, `손실수두`, `펌프`, `터빈`. Re-run graph builder after adding explicit connection rules for fluid topics.
- `문장_구성`, `정보_처리` may be legitimately isolated NCS skills.
- Alloy-specific files (`금속의_응고와_결정격자`, `마그네슘과_그_합금`, `알루미늄과_그_합금`) are likely normal isolated memorization units.

## Sample Insertion
- Inserted `## 개념 위치` sections into `엔트로피.md` and `응력의_기본.md`.
- Position: after `## 시험 포인트` closing `---`, before the next `## ` heading.

## Lesson
- Text-mention graph extractor alone under-links fluid-mechanics and cycle concepts.
- Degree without context weighting over-emphasizes broad filenames like `축`.
- Hub ranking is more stable when combined with exam frequency and confusion 리스크.
