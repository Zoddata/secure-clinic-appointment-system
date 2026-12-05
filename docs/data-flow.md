# Data-flow diagram

## Diagram (text)

```
                    +------------------+
                    |  Browser (user)  |  Trust boundary 1: the browser
                    |  Patient /       |  is untrusted. Never trust
                    |  Clinician /     |  anything it sends without
                    |  Administrator   |  server-side checks.
                    +--------+---------+
                             | HTTPS in production,
                             | HTTP on localhost only
                    +--------v---------+
                    |  Flask app       |  Trust boundary 2: the app
                    |  clinic_app/     |  process is trusted; it holds
                    |  routes, auth,   |  the session secret and the
                    |  validation,     |  encryption key in memory.
                    |  encryption      |
                    +--+------------+--+
                       |            |
        SQL (parameterised)   SQL (parameterised)
                       |            |
              +--------v--+  +------v-------+
              | clinic.db |  | audit.db     |
              | users,    |  | audit_events |
              | appoint-  |  | (metadata    |
              | ments,    |  | only: actor, |
              | notes     |  | record,      |
              | (reasons  |  | action, time)|
              | + notes   |  +--------------+
              | encrypted)|  Trust boundary 3: files on disk.
              +-----------+  Anyone who can read clinic.db sees
                             encrypted reasons/notes, not plaintext;
                             anyone who can read audit.db sees
                             metadata only, never reasons/notes.
```

## Flows

| # | Flow | Data | Trust boundary crossed |
|---|---|---|---|
| 1 | Patient submits request | type + reason (encrypted before storage) | Browser → app → clinic.db |
| 2 | Admin assigns + confirms | clinician id, future date/time (UTC) | Browser → app → clinic.db |
| 3 | Clinician adds note | note text (encrypted before storage) | Browser → app → clinic.db |
| 4 | Any state change | actor, record, action, time (no sensitive text) | App → audit.db |
| 5 | Patient/clinician views list | filtered rows only (own / assigned) | clinic.db → app → browser |
| 6 | Sign-in | email + password (checked against hash; password never logged or stored) | Browser → app → clinic.db |

## What the diagram is for

- It shows where each check must live: authentication, role and
  record checks happen in the Flask app (boundary 2), never in the
  browser.
- It shows why reasons/notes are encrypted at rest: the database
  file itself is a trust boundary — a leaked file must not expose
  private health text.
- It shows why audit data is separate: an audit reader needs only
  audit.db, and a problem in clinic.db does not destroy the trail.
  It does not make the audit tamper-proof (same server, same process).
