\# STRIDE threat model



\## Trust boundaries



\- Browser to Flask: Patients and staff submit login details and appointment forms. Flask checks their identity, role and permissions.

\- Flask to the clinic database: Flask stores accounts and appointments. Appointment reasons and clinical notes are encrypted before storage.

\- Flask to the audit database: Flask records who acted, what changed and when. Audit records exclude appointment reasons and clinical notes.



\## Threats and controls



| Category | Example in the clinic app | Control | Evidence to check |

| --- | --- | --- | --- |

| Spoofing | Someone tries to sign in as a clinician. | The app verifies passwords and limits repeated failed logins. | Failed-login and rate-limit tests. |

| Tampering | A patient tries to cancel someone else’s appointment. | The server checks ownership and appointment status before updating the record. | Test that a patient cannot cancel another patient’s booking. |

| Repudiation | An administrator disputes cancelling a booking. | The audit history records the actor, action and timestamp. | Check the audit entry after cancelling a fictional booking. |

| Information disclosure | A patient opens a clinician’s private notes page. | The server checks the role and clinician assignment. Notes are encrypted in storage. | Access-denial and encrypted-storage tests. |

| Denial of service | Repeated login attempts put pressure on the app. | Login rate limiting restricts repeated attempts. | Rate-limit tests. Wider traffic capacity still needs testing. |

| Elevation of privilege | Someone tries to create an admin account through public registration. | The server always assigns the Patient role during public registration. | Test that public registration creates only patient accounts. |



\## Remaining risks



The clinic and audit databases are separate files on the same machine. Someone with server-level access could still alter both. The login rate limit protects the sign-in route, and production capacity has not been established.

