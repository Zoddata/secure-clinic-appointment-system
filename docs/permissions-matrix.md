# Permissions matrix

✓ = allowed, ✗ = denied (server returns 403). Every check is enforced
in the route code, not just by hiding a button. "Own" means the record
belongs to that patient; "assigned" means the clinician is the
appointment's assigned clinician.

| Action | Patient | Clinician | Administrator |
|---|---:|---:|---:|
| Register (public) — always creates a Patient | ✓ | ✓ (as a visitor) | ✓ (as a visitor) |
| Sign in / sign out | ✓ | ✓ | ✓ |
| Create a staff account (clinician / administrator) | ✗ | ✗ | ✓ |
| Change a user's role / activation | ✗ | ✗ | ✓ * |
| View own appointments | ✓ own | ✗ | ✗ (scheduling view only, see note) |
| View appointments assigned to them | ✗ | ✓ assigned | ✗ |
| View all appointments for scheduling (type, status, time; reason hidden) | ✗ | ✗ | ✓ |
| Submit an appointment request | ✓ | ✗ | ✗ |
| Cancel own Requested appointment | ✓ own | ✗ | ✗ |
| Cancel a Confirmed appointment | ✗ | ✗ | ✓ |
| Assign a clinician + set time + confirm (Requested → Confirmed) | ✗ | ✗ | ✓ (clinician must be active) |
| Read a clinical note | ✗ | ✓ assigned | ✗ |
| Add a clinical note | ✗ | ✓ assigned | ✗ |
| Mark assigned Confirmed appointment Completed | ✗ | ✓ assigned | ✗ |
| Archive a Completed / Cancelled appointment | ✗ | ✗ | ✓ |
| View audit history | ✗ | ✗ | ✓ |
| Read another patient's appointment | ✗ | ✗ (unless assigned) | ✗ (reason hidden; scheduling fields only) |

\* Last active administrator protection: an administrator cannot
deactivate or demote the last active administrator account, and cannot
change their own role. The server rejects the request with an error
message instead of applying it.

Notes
- A clinician who is not assigned to an appointment gets 403 when
  reading it, adding a note to it, or changing it — even if they guess
  the appointment's URL/id.
- A patient gets 403 on any other patient's appointment, and their
  list query filters by their own id in SQL, not just in the template.
- Clinical notes are filtered in SQL by the assigned-clinician check;
  the patient and administrator interfaces never receive note text.
- The administrator scheduling view shows the fields needed to
  schedule (patient name, type, status, scheduled time). It does not
  show the appointment reason or clinical notes.
