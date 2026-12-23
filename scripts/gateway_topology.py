"""Single source of truth for the complete Hermes Telegram topology.

The shared gateway (hermes-gateway.service, HERMES_HOME=~/.hermes) multiplexes
three profiles: default jiwoo_hermes_bot plus routed supervisor_bot and
jiwoo_investing_bot (global config.yaml gateway.profile_routes).
The four antigravity bridge profiles were stopped and disabled on 2026-12-11
(unused: 0 messages in state.db, only idle Telegram polling).  Their unit
files, profiles, and credentials are kept for revival and are listed in
RETIRED_BOT_UNITS; DIRECT_BOT_UNITS stays as the topology of record so the
service registry and profile checks keep matching — check the unit state, not
this map, to know whether they run.
hermes_codex_bot was retired 2026-12-11 (unit moved to
backups/keyring-codex-retire-20261211_035405/units/*.retired; profile retained
for possible revival).  dispatch_bot is retired from routing (2026-12-11).
Consumers that only manage the gateway should continue to use
``MULTIPLEX_PROFILES``; fleet-wide health, release, and feature audits must
use ``ALL_BOT_PROFILES`` and ``ALL_BOT_UNITS``.
"""

CANONICAL_GATEWAY_UNIT = "hermes-gateway.service"
INDIVIDUAL_GATEWAY_UNITS = (
    "supervisor_bot-gateway.service",
    "jiwoo_hermes_bot-gateway.service",
    "jiwoo_investing_bot-gateway.service",
)

MULTIPLEX_PROFILES = (
    "jiwoo_hermes_bot",
    "supervisor_bot",
    "jiwoo_investing_bot",
)

DIRECT_BOT_UNITS = {
    "hermes_antigravity_bot": "hermes-antigravity-bot.service",
    "hermes_antigravity2_bot": "hermes-antigravity2-bot.service",
    "hermes_antigravity3_bot": "hermes-antigravity3-bot.service",
    "hermes_antigravity4_bot": "hermes-antigravity4-bot.service",
    # hermes_codex_bot retired 2026-12-11 (see docstring); unit archived under
    # backups/keyring-codex-retire-20261211_035405/units/.
}

# Disabled 2026-12-11, not deleted. Re-enable with:
#   sudo systemctl enable --now <unit>
RETIRED_BOT_UNITS = {
    "hermes_antigravity_bot": "hermes-antigravity-bot.service",
    "hermes_antigravity2_bot": "hermes-antigravity2-bot.service",
    "hermes_antigravity3_bot": "hermes-antigravity3-bot.service",
    "hermes_antigravity4_bot": "hermes-antigravity4-bot.service",
}

DIRECT_BOT_PROFILES = tuple(DIRECT_BOT_UNITS)
ALL_BOT_PROFILES = MULTIPLEX_PROFILES + DIRECT_BOT_PROFILES
ALL_BOT_UNITS = (CANONICAL_GATEWAY_UNIT, *DIRECT_BOT_UNITS.values())

if len(ALL_BOT_PROFILES) != len(set(ALL_BOT_PROFILES)):
    raise RuntimeError("duplicate profile in canonical Telegram topology")
