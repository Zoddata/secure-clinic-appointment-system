# Milestone plan — 8 stages

Each stage ends with: what changed, how to run it, how to verify it,
and a suggested Git commit message. Suggested messages are NOT commits
actually made — no Git commits have been made in this workspace yet.
Initialise the repository and commit at each stage when you are ready.

| Stage | Work | Verify |
|---|---|---|
| 1 | Requirements + permissions matrix, data flow, project structure, Flask setup, database initialisation (both files) | `pytest -q` passes; `python run.py` serves `/` and `/health` |
| 2 | Registration, login, logout, password hashing, sessions, role checks, local admin setup (`flask create-admin`) | Sign in as each role; wrong password rejected; public registration creates Patient only |
| | **Done 4 Dec 2026** — 23 Stage 2 tests added (30 total), CLI create-admin / create-clinician verified live, no database upgrade needed. | |
| 3 | Patient request form + dashboard; view own, cancel own Requested | Submit → Requested; other patient's appointment → 403; cancel works only from Requested |
| | **Done 5 Dec 2026** — 23 Stage 3 tests added (53 total), reasons Fernet-encrypted, audit events for creation/cancellation with rollback on audit failure, no database upgrade needed. | |
| 4 | Admin assignment + confirmation; future-time validation; double-booking block | Confirmed time shows for patient and for assigned clinician |
| | **Done 5 Dec 2026** — 28 Stage 4 tests added (81 total), preferred_at migration (repeatable, preserves Stage 3 data), London-to-UTC conversion with DST edge cases, admin confirm with atomic UPDATE + unique-index double-booking guard, audit APPOINTMENT_CONFIRMED with rollback on audit failure. **Timetable added 5 Dec 2026** — 9 more tests (90 total): 30-minute slots 9:00–16:30 London, Booked/Past disabled, Preferred marker, per-clinician availability, server-side hours/boundary/availability checks, stale-slot rejection. | |
| 5 | Clinician dashboard, private notes, completion | Full journey: Requested → Confirmed → Completed; patient/admin cannot read notes; unassigned clinician → 403 |
| | **Done 5 Dec 2026** — 22 Stage 5 tests added (112 total), clinician detail page with assignment check before decrypting, Fernet-encrypted notes (NOTE_CREATED audit, rollback on failure), atomic complete from Confirmed only (APPOINTMENT_COMPLETED audit, rollback on failure), completed history on the clinician dashboard. No migration needed (Stage 1 clinical_notes table). | |
| 6 | Account management, archiving, audit logging, CSRF, rate limiting, encryption wired in | Archive hides from active lists; audit shows actor/action without sensitive text; CSRF/limiter/encryption tests pass |
| | **Done 5 Dec 2026** — 20 Stage 6 tests added (132 total), admin staff creation + activate/deactivate (last-admin and self-deactivation guards, deactivation blocks live sessions), admin cancel of Confirmed (slot freed via status change), archiving of Completed/Cancelled only (soft delete, detail still openable by assigned clinician), audit history page (actor/action/time, metadata only). No migration needed. | |
| 7 | Responsive layout, gradient styling, reduced-motion, focus, cross-screen checks | Check mobile / tablet / desktop widths; keyboard-only pass |
| 8 | Tests, fix failures, documentation, clean-copy setup check, final ZIP | Fresh copy: setup commands from README work; ZIP excludes secrets, venv, caches, populated databases |

## Suggested commit messages (one per stage — suggestions, not made commits)

1. `Stage 1: clinic project setup, requirements, permissions matrix, data flow, database initialisation`
2. `Stage 2: registration, login/logout, password hashing, sessions, role checks, admin setup command`
3. `Stage 3: patient appointment requests, dashboard and cancellation`
4. `Stage 4: admin assignment and confirmation with double-booking prevention`
5. `Stage 5: clinician dashboard, private notes and completion`
6. `Stage 6: account management, archiving, audit logging, CSRF, rate limiting and encryption`
7. `Stage 7: responsive layout, gradient styling and reduced-motion support`
8. `Stage 8: final tests, documentation and clean-copy verification`

## Deadline

Assessment due 7 December 2026. Leave time in Stage 8 for the
demonstration rehearsal and the AI-use statement.
