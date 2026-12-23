# Templates

## finding.json

```json
{
  "id": "FIND-20260805-XXXXXX",
  "type": "유령 크론",
  "source": "session_start_verify",
  "severity": "low",
  "detail": "...",
  "detected_at": "...",
  "classification": {
    "origin": "pre_existing",
    "baseline_id": "KI-001"
  },
  "status": "OPEN",
  "resolution": {},
  "history": [
    {"at": "...", "from": null, "to": "OPEN", "detail": "created"}
  ]
}
```

## known_issues.yaml

```yaml
known_issues:
  - id: KI-001
    type: 유령 크론
    pattern: "유령 크론"
    status: accepted_pending_cleanup
    first_seen: 2026-08-05
    owner_action: "..."
```

## cleanup_queue.yaml

```yaml
items:
  - id: CLN-001
    finding_id: FIND-20260805-XXXXXX
    target: "..."
    action: remove_phantom_script
    severity: low
    status: pending
    created: "2026-08-05T..."
```
