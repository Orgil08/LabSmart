"""Scheduling, capacity and demand measurements. All intervals are half-open UTC."""
from datetime import datetime, timezone
from itertools import groupby


class PlanningError(Exception):
    def __init__(self, message, code=400):
        self.code = code
        super().__init__(message)


def normalize(row):
    try:
        def stamp(key):
            d = datetime.fromisoformat(row[key])
            if d.tzinfo is None:
                raise ValueError
            return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

        start, end = stamp('start_at'), stamp('end_at')
        course, room = row['course'].strip(), row['lab_no'].strip().upper()
        nums = [int(str(row[k])) for k in ('semester_week', 'planned_students', 'planned_teams')]
        week, students, teams = nums
        if not (0 < len(course) <= 120 and 0 < len(room) <= 60 and start < end
                and 1 <= week <= 53 and 1 <= teams <= students <= 5000):
            raise ValueError
        return course, room, start, end, week, students, teams
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise PlanningError('Хичээл, өрөө, эхлэх ба дуусах цаг, долоо хоног, оюутан болон багийн тоог шалгана уу.')


def save(db, action, sid, data, now):
    db.execute('BEGIN IMMEDIATE')
    if sid:
        old = db.execute('SELECT * FROM lab_sessions WHERE id=?', (sid,)).fetchone()
        if not old:
            raise PlanningError('Хичээл олдсонгүй.', 404)
        if old['start_at'] <= now or db.execute('SELECT 1 FROM requests WHERE session_id=?', (sid,)).fetchone():
            raise PlanningError('Эхэлсэн эсвэл хүсэлттэй хичээлийг өөрчлөх боломжгүй.', 409)
        if action == 'cancel':
            db.execute("UPDATE lab_sessions SET status='cancelled' WHERE id=?", (sid,))
            return [sid]
        if old['status'] == 'cancelled':
            raise PlanningError('Цуцлагдсан хичээл.', 409)
    rows = [data] if sid else data.get('rows', [data])
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise PlanningError('Нэг удаад 1–200 мөр оруулна уу.')
    ids = []
    for i, row in enumerate(rows, 1):
        values = normalize(row)
        _, room, start, end, *_ = values
        if start <= now:
            raise PlanningError(f'{i}-р мөрийн эхлэх цаг өнгөрсөн байна.')
        if db.execute("""SELECT 1 FROM lab_sessions WHERE upper(lab_no)=? AND id<>?
                         AND status<>'cancelled' AND start_at<? AND end_at>?""",
                      (room, sid, end, start)).fetchone():
            raise PlanningError(f'{i}-р мөрийн {room} өрөөний цаг давхцаж байна.', 409)
        if sid:
            db.execute("""UPDATE lab_sessions SET course=?,lab_no=?,start_at=?,end_at=?,
                          semester_week=?,planned_students=?,planned_teams=? WHERE id=?""", (*values, sid))
            # Retain old forecasts for audit, but never display them after rescheduling.
            db.execute("UPDATE lab_sessions SET revised_at=? WHERE id=?", (now, sid))
            ids.append(sid)
        else:
            ids.append(db.execute("""INSERT INTO lab_sessions(course,lab_no,start_at,end_at,
                semester_week,planned_students,planned_teams) VALUES(?,?,?,?,?,?,?)""", values).lastrowid)
    return ids


def free_units(db, name, start, end, credit=0, request_id=0):
    """Sweep existing bookings and outstanding loans without summing disjoint peaks."""
    total = db.execute("SELECT count(*) FROM equipment WHERE name=? AND status IN ('available','in_use')",
                       (name,)).fetchone()[0]
    events = []
    for a, b, n, rid in db.execute("""SELECT s.start_at,s.end_at,r.approved_qty-r.issued_qty,r.id
            FROM requests r JOIN lab_sessions s ON s.id=r.session_id
            WHERE r.status='approved' AND s.status<>'cancelled' AND r.equipment_name=?
            AND s.start_at<? AND s.end_at>?""", (name, end, start)):
        n -= credit if rid == request_id else 0
        events.extend([(max(a, start), n), (min(b, end), -n)])
    for due, in db.execute("""SELECT l.due_at FROM loans l JOIN equipment e ON e.id=l.equipment_id
                              WHERE e.name=? AND e.status='in_use' AND l.returned_at IS NULL""", (name,)):
        if due > start:
            events.extend([(start, 1), (min(end, due), -1)])
    used = peak = 0
    for _, group in groupby(sorted(events), key=lambda x: x[0]):
        used += sum(delta for _, delta in group)
        peak = max(peak, used)
    return max(0, total - peak)


def collect(db, cutoff):
    db.execute("""INSERT INTO demand_history(course,lab_no,session_date,semester_week,equipment_name,
            planned_students,planned_teams,requested_qty,forecast_cutoff,source)
        SELECT s.course,s.lab_no,substr(s.start_at,1,10),s.semester_week,r.equipment_name,
            s.planned_students,s.planned_teams,sum(r.requested_qty),s.end_at,'request:'||s.id
        FROM requests r JOIN lab_sessions s ON s.id=r.session_id
        WHERE s.end_at<=? AND s.status<>'cancelled' AND r.demo=0
        AND NOT EXISTS (SELECT 1 FROM demand_history h WHERE h.source='request:'||s.id
                        AND h.equipment_name=r.equipment_name)
        GROUP BY s.id,r.equipment_name""", (cutoff,))
    db.commit()


def comparison(db):
    return [dict(r) for r in db.execute("""SELECT h.session_date,h.course,h.equipment_name,
        h.requested_qty actual,p.processed_qty forecast FROM demand_history h JOIN predictions p ON p.id=(
        SELECT max(x.id) FROM predictions x JOIN lab_sessions s ON x.session_id=s.id
        WHERE h.source='request:'||s.id AND x.equipment_name=h.equipment_name AND x.generated_at<s.start_at
        AND x.generated_at>s.revised_at) ORDER BY h.session_date DESC LIMIT 100""")]
