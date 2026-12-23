# Concept Graph Reference

Output file: `_tools/concept_graph.json`

## Summary fields

- `summary.total_nodes`: content markdown concept count
- `summary.total_edges`: relationship count
- `summary.by_subject`: node count by subject directory
- `summary.isolated_count`: concepts with no detected links
- `summary.isolated_sample`: first isolated concept ids

## Node fields

- `id`: concept id from filename stem
- `subject`: subject directory prefix
- `path`: absolute file path
- `has_exam`: `## 시험 포인트` present
- `has_confusion`: `## 헷갈리는 개념 / 비교` present
- `has_case`: `## 실제 사례` present

## Edge fields

- `source`: source concept id
- `target`: target concept id
- `type`: relationship kind, currently `related`
- `증거`: `text_mention`, `comparison_heading`, or `table_cell`

## Usage notes

- Higher edge count usually indicates core/hub concepts.
- Low edge count does not always mean weak content; terminal definitions may legitimately have few links.
- Link density often increases after inserting comparison sections or exam cross-references.
