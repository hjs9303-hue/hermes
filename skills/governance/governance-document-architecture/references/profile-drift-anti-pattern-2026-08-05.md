# Profile Drift Anti-Pattern: Profiles as Replication Tools (2026-08-05)

## Trigger

Use this reference when you see multiple profiles whose 거버넌스 files are copies of each other, or when profile-local directories contain real files that duplicate global SSOT content.

## The Anti-Pattern

Hermes profiles exist for **isolation** — different settings, different models, different channels, different permissions. They are NOT meant to create copies of the same bot.

The 드리프트-causing pattern:
```
profiles/
├── bot_a/
│   ├── config.yaml      ← identical hash to bot_b
│   ├── SOUL.md          ← real file, copy of global
│   ├── .hermes.md       ← real file, copy of global
│   └── 거버넌스/      ← real directory with copies
├── bot_b/
│   ├── config.yaml      ← identical hash to bot_a
│   ├── SOUL.md          ← real file, copy of global
│   └── ...
└── ...
```

This creates **dual-source 드리프트**: the global symlink direction and the profile-local real-file direction. Updating one direction leaves the other stale. Over time, profiles diverge silently.

## The Diagnostic

1. Hash all profile-local 거버넌스 files: `md5sum profiles/*/config.yaml profiles/*/SOUL.md profiles/*/.hermes.md profiles/*/MEMORY.md`
2. If two or more profiles share identical hashes → they are copies, not independent configurations.
3. Check profile-local `거버넌스/` directories: if they contain real files that duplicate global `~/.hermes/거버넌스/` content, you have dual-source 드리프트.

## The Structural Fix

**Rule: Profiles hold only their unique data. All shared 거버넌스 lives in one global SSOT tree.**

Correct structure:
```
~/.hermes/
├── 거버넌스/                    ← single SSOT
│   ├── SOUL_COMMON.md
│   ├── constitution.md
│   └── RULE/
│       └── HERMES_LANGUAGE_RULES.md
├── profiles/
│   ├── bot_a/
│   │   ├── config.yaml            ← unique: tokens, channels, models
│   │   ├── SOUL.md → ../../../거버넌스/SOUL_COMMON.md
│   │   ├── .hermes.md → ../../거버넌스/RULE/HERMES_OPERATION_RULES.md
│   │   └── skills/ → /home/.../.hermes/skills
│   ├── bot_b/
│   │   ├── config.yaml            ← unique: different tokens/channels
│   │   ├── SOUL.md → ../../../거버넌스/SOUL_COMMON.md
│   │   └── ...
│   └── shared/
│       └── scripts/ → /home/.../.hermes/profiles/shared/scripts
└── MEMORY.md                      ← global shared memory
```

Key principle: **if two profiles have identical config.yaml, they should share the same profile directory.** Differences in tokens/channels belong in config.yaml only. Governance files must never be duplicated across profiles.

## Role-Based Collaboration Instead of Profile Multiplication

When users want multiple bots that collaborate, do NOT create more profiles. Instead:

1. Keep one master profile with shared 거버넌스
2. Use `delegate_task` to spawn role-based child agents
3. Each role is a 스킬 + 프롬프트 template, not a separate profile

```
supervisor_bot (1 profile, 1 config.yaml, shared 거버넌스)
├── delegate_task → health_checker (스킬: ops/health-check)
├── delegate_task → responder (스킬: domain/telegram-responder)
├── delegate_task → analyst (스킬: domain/market-analyst)
└── delegate_task → curator (스킬: 거버넌스/knowledge-curator)
```

Advantages:
- Governance 드리프트: impossible (one SSOT)
- Token management: single config.yaml
- Adding roles: add a 스킬, no new profile copy
- Collaboration: same memory, same rules, different skills

## Migration Steps

1. Hash-compare all profile config.yaml files
2. For identical profiles: consolidate into one, delete or archive duplicates
3. Convert all profile-local 거버넌스 real files to symlinks pointing to global SSOT
4. Verify: `find profiles/*/ -type f -name '*.md' -not -name 'config.yaml'` should return 0 real 거버넌스 files
5. Verify: `find profiles/*/ -xtype l` should return 0 깨진 심링크s

## Anti-Patterns

- Creating a new profile just to give a bot a different 프롬프트 → use a 스킬 instead
- Copying 거버넌스 files into a profile because "it's safer" → symlinks are the safe choice
- Maintaining 6+ profiles with identical config.yaml → these are 드리프트 copies, consolidate immediately
- Using profiles as "identity" for bots → identity belongs in skills and prompts, not profile directories
