"""Fictional profiles for two optional clinician accounts."""

DEMO_PROFILES = {
    "maya.shah@clinic.example": (
        "Dr Maya Shah", "General practice",
        "Supports patients with routine reviews, preventive care and ongoing health concerns.",
        "maya.webp",
    ),
    "daniel.reed@clinic.example": (
        "Dr Daniel Reed", "General practice",
        "Helps patients with medication reviews, follow-up consultations and referrals.",
        "daniel.webp",
    ),
}


def clinicians_for_patients(db, include_demo=False):
    rows = db.execute(
        "SELECT id, name, email FROM users WHERE role = 'clinician'"
        " AND is_active = 1 ORDER BY name, id"
    ).fetchall()
    clinicians = []
    for row in rows:
        profile = DEMO_PROFILES.get(row["email"])
        name, specialty, bio, photo = profile or (
            row["name"], "Clinic clinician",
            "Accepts appointment requests through the clinic.", None,
        )
        clinicians.append(dict(id=row["id"], name=name, specialty=specialty,
                               bio=bio, photo=photo))
    if include_demo:
        active_emails = {row["email"] for row in rows}
        for email, (name, specialty, bio, photo) in DEMO_PROFILES.items():
            if email not in active_emails:
                clinicians.append(dict(id=None, name=name, specialty=specialty,
                                       bio=bio, photo=photo))
    return clinicians
