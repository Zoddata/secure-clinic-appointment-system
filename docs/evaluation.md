\# Evaluation



\## 1. Appointment workflow and usability



The clinic system supports a complete appointment journey. A patient can choose a preferred clinician and suggest a time. An administrator uses the booking timetable to confirm an available slot. The assigned clinician can then add a private note and mark the consultation as completed. The patient can track the status from their dashboard.



The clinician profiles help patients choose whom to request. For administrators, patient-name search, filters and pagination make the queue easier to navigate. The 100-request test checked whether a record could be found in a busy queue. Actual staff throughput and performance under concurrent use remain unmeasured.



In my Windows browser walkthrough, I selected Dr Maya Shah from her profile, and her name was already selected when the appointment form opened.



\## 2. Security effectiveness



The app checks the user’s role and the clinician’s assignment before returning private appointment details. The access-control tests check that an unassigned clinician, a patient and an administrator are denied access to the clinician detail page. Appointment reasons and clinical notes are encrypted before storage. The audit history records the actor, action and timestamp for key changes while excluding both types of clinical text.



The booking timetable shows which slots are available. When a booking is confirmed, the system checks availability again, and the database prevents two confirmed bookings for the same clinician at the same start time. This protects against a slot being taken while an administrator still has the timetable open.



See \[Test evidence](test-evidence.md) and \[STRIDE threat model](stride-threat-model.md).



\## 3. Limitations and trade-offs



Administrator confirmation lets staff make the final scheduling decision, but patients must wait for a confirmed time. This also adds manual work when many requests arrive together.



The clinic and audit records are stored in separate SQLite files on the same machine. This separates the data for review and backup, but someone with server-level access could alter both files. There is also a consistency risk if an audit event is saved and the final clinic database commit fails. Archiving preserves closed appointments for reference and removes them from active worklists. It is a form of soft deletion.



\## 4. Future improvements



I would measure booking behaviour under concurrent use before estimating a realistic daily workload. I would also evaluate an audit store with stronger tamper protection, including how to recover when an appointment change and its audit event cannot both be saved.

