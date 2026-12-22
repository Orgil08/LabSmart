"""Optional mail, spreadsheet and inventory services."""
import base64
import hashlib
import io
import os
import secrets
import smtplib
import ssl
import threading
import time
import zipfile
from datetime import datetime
from email.message import EmailMessage

from planning import PlanningError


def setup(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS mail_codes(
        digest TEXT PRIMARY KEY, uid INTEGER REFERENCES users(id), email TEXT,
        purpose TEXT, expires INTEGER, UNIQUE(uid,purpose));
    CREATE TABLE IF NOT EXISTS verified_email(uid INTEGER PRIMARY KEY REFERENCES users(id), email TEXT);
    CREATE TABLE IF NOT EXISTS damage_reports(
        id INTEGER PRIMARY KEY, equipment_id INTEGER REFERENCES equipment(id),
        reporter INTEGER REFERENCES users(id), note TEXT NOT NULL, photo BLOB,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)


def mail_enabled():
    return all(os.getenv(k) for k in ('LAB_SMTP_HOST', 'LAB_SMTP_FROM', 'LAB_PUBLIC_URL')) and os.environ['LAB_PUBLIC_URL'].startswith('https://')


def issue(db, uid, email, purpose):
    if not mail_enabled():
        return None
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM mail_codes WHERE expires<=?", (time.time(),))
    db.execute("INSERT OR REPLACE INTO mail_codes VALUES (?,?,?,?,?)",
               (hashlib.sha256(token.encode()).hexdigest(), uid, email, purpose, int(time.time())+1800))
    return token


def deliver(email, token, purpose):
    if not token:
        return

    def send():
        try:
            msg = EmailMessage()
            msg['From'], msg['To'] = os.environ['LAB_SMTP_FROM'], email
            msg['Subject'] = 'LabSmart · ' + ('Нууц үг сэргээх' if purpose == 'reset' else 'И-мэйл баталгаажуулах')
            msg.set_content("30 минутын дотор холбоосоо нээнэ үү.\n" +
                            os.environ['LAB_PUBLIC_URL'].rstrip('/') + '/#' + purpose + '=' + token)
            with smtplib.SMTP_SSL(os.environ['LAB_SMTP_HOST'], int(os.getenv('LAB_SMTP_PORT','465')),
                                  timeout=12, context=ssl.create_default_context()) as smtp:
                if os.getenv('LAB_SMTP_USER'):
                    smtp.login(os.environ['LAB_SMTP_USER'], os.environ['LAB_SMTP_PASSWORD'])
                smtp.send_message(msg)
        except Exception as exc:
            print('Mail delivery failed:', type(exc).__name__, flush=True)
    threading.Thread(target=send, daemon=True).start()


def redeem(db, data, hash_password):
    token = data.get('token')
    if not isinstance(token, str) or len(token) != 43:
        raise PlanningError('Холбоос буруу байна.')
    db.execute('BEGIN IMMEDIATE')
    row = db.execute("""SELECT c.* FROM mail_codes c JOIN users u ON u.id=c.uid
        WHERE c.digest=? AND c.expires>? AND c.email=u.email COLLATE NOCASE""",
        (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    if not row:
        raise PlanningError('Холбоос хүчингүй эсвэл хугацаа дууссан байна.')
    if row['purpose'] == 'reset':
        password = data.get('password')
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            raise PlanningError('Нууц үг 8–128 тэмдэгттэй байна.')
        db.execute('UPDATE users SET password=? WHERE id=?', (hash_password(password),row['uid']))
    db.execute('INSERT OR REPLACE INTO verified_email VALUES (?,?)', (row['uid'], row['email']))
    db.execute('DELETE FROM mail_codes WHERE uid=?', (row['uid'],))
    return row['uid'], row['purpose']


HEADERS = ('course','lab_no','start_at','end_at','semester_week','planned_students','planned_teams')


def spreadsheet(encoded, offset):
    import openpyxl
    from datetime import timedelta, timezone
    try:
        raw = io.BytesIO(base64.b64decode(encoded, validate=True))
        with zipfile.ZipFile(raw) as z:
            if sum(a.file_size for a in z.infolist()) > 4000000:
                raise ValueError
        book = openpyxl.load_workbook(raw, read_only=True, keep_links=False)
        try:
            sheet = book.active
            rows = sheet.iter_rows(max_col=7, max_row=202, values_only=True)
            if next(rows) != HEADERS:
                raise ValueError
            out = []
            zone = timezone(timedelta(minutes=int(offset)))
            for row in rows:
                if not any(row):
                    continue
                obj = dict(zip(HEADERS, row))
                for k in ('start_at','end_at'):
                    d = obj[k] if isinstance(obj[k], datetime) else datetime.fromisoformat(obj[k])
                    obj[k] = (d if d.tzinfo else d.replace(tzinfo=zone)).isoformat()
                out.append(obj)
            return out
        finally:
            book.close()
    except Exception:
        raise PlanningError('Excel багана болон огноог шалгана уу. ' + ', '.join(HEADERS))


def workbook(headers, rows):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    book = Workbook(write_only=True)
    sheet = book.create_sheet('LabSmart')
    sheet.append(list(headers))
    for row in rows:
        cells = []
        for value in row:
            cell = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                cell.data_type = 's'
            cells.append(cell)
        sheet.append(cells)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def qr(code):
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics import renderSVG
    d = Drawing(200,200)
    d.add(QrCodeWidget(code,barWidth=200,barHeight=200))
    return renderSVG.drawToString(d).encode()


def health(db):
    rows = db.execute("""SELECT e.id,e.name,e.code,e.location,e.status,
        (SELECT count(*) FROM loans l WHERE l.equipment_id=e.id) uses,
        (SELECT count(*) FROM maintenance m WHERE m.equipment_id=e.id) repairs,
        (SELECT count(*) FROM damage_reports d WHERE d.equipment_id=e.id) reports
        FROM equipment e WHERE e.status<>'retired' ORDER BY e.location,e.code""")
    for row in rows:
        item = dict(row)
        penalty = 50 if item['status'] in ('damaged','maintenance','lost') else 0
        item['score'] = max(0,100-penalty-min(30,item['uses']//5)-10*item['repairs']-5*item['reports'])
        yield item


def photo(encoded):
    if not encoded:
        return None
    from PIL import Image
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded,validate=True)), formats=['JPEG','PNG','WEBP']) as im:
            if im.width*im.height > 12000000:
                raise ValueError
            im.thumbnail((1024,1024))
            buf = io.BytesIO()
            im.convert('RGB').save(buf,format='JPEG',quality=80)
            return buf.getvalue()
    except Exception:
        raise PlanningError('Зургийн хэмжээ эсвэл формат буруу байна.')
