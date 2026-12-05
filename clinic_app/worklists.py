from datetime import date

from .timefmt import utc_to_date

PAGE_SIZE = 12


def admin_worklists(db, args, now):
    """Load bounded queues with server-side filters and clinic-wide counts."""
    search = args.get("q", "").strip()[:100]
    clinician = args.get("filter_clinician", "").strip()
    day = args.get("filter_day", "").strip()
    if day:
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            day = ""
    today = utc_to_date(now)
    statuses = {
        "requested": "a.status = 'Requested'",
        "confirmed": "a.status = 'Confirmed'",
        "closed": "a.status IN ('Completed', 'Cancelled')",
    }
    results = {}
    paging = {}
    joins = (
        " FROM appointments a JOIN users u ON u.id = a.patient_id"
        " LEFT JOIN users c ON c.id = a.clinician_id"
        " LEFT JOIN users p ON p.id = a.preferred_clinician_id"
    )
    db.create_function("london_date", 1, utc_to_date)
    for key, status in statuses.items():
        where = f" WHERE a.archived_at IS NULL AND {status}"
        params = []
        if search:
            where += " AND instr(lower(u.name), lower(?)) > 0"
            params.append(search)
        if clinician:
            where += " AND coalesce(a.clinician_id, a.preferred_clinician_id) = CAST(? AS INTEGER)"
            params.append(clinician)
        if day:
            where += " AND london_date(coalesce(a.scheduled_at, a.preferred_at, a.created_at)) = ?"
            params.append(day)
        count = db.execute("SELECT count(*)" + joins + where, params).fetchone()[0]
        pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
        try:
            page = int(args.get(key + "_page", 1))
        except ValueError:
            page = 1
        page = max(1, min(pages, page))
        orders = {"requested": "a.created_at, a.id", "confirmed": "a.scheduled_at, a.id",
                  "closed": "a.updated_at DESC, a.id DESC"}
        results[key] = db.execute(
            "SELECT a.id, a.appointment_type, a.status, a.created_at, a.scheduled_at,"
            " a.preferred_at, a.preferred_clinician_id, u.name AS patient_name,"
            " c.name AS clinician_name, p.name AS preferred_clinician"
            + joins + where + f" ORDER BY {orders[key]} LIMIT ? OFFSET ?",
            (*params, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
        paging[key] = dict(page=page, pages=pages, count=count)
    counts = db.execute(
        "SELECT count(*) FILTER (WHERE status = 'Requested') AS waiting,"
        " count(*) FILTER (WHERE status = 'Confirmed' AND london_date(scheduled_at) = ?) AS today"
        " FROM appointments WHERE archived_at IS NULL", (today,),
    ).fetchone()
    return dict(**results, paging=paging, q=search, filter_day=day,
                filter_clinician=clinician, counts=counts, today=today)
