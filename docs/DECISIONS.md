# Decisions and surprises

Claude Code: append an entry whenever you make a choice that is not obvious from SPEC.md, hit something unexpected, or deviate from the runbook. One short entry each: date, decision, reason.

## Known tradeoffs from the design phase
- Telegram sees the voice notes (they pass through Telegram's servers). Accepted for lowest capture friction. A web/PWA adapter is possible later behind the adapter interface.
- Dedupe by `last_update_id` is not race-proof under concurrent retries. Accepted for a single sequential user.
- A separate Claude-hosted dashboard cannot call this API directly; data moves by CSV export/import.
