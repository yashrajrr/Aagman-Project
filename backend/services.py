import re
from datetime import datetime, timezone
from urllib.request import Request as URLRequest, urlopen
from urllib.error import URLError
import json
from flask import current_app
from .extensions import db, socketio
from .models import AuditLog, Department, Request, Visitor


FALLBACKS = {
    "Meeting someone": ["meet", "appointment", "meeting", "doctor", "principal", "teacher", "sir", "ma'am"],
    "Admission enquiry": ["admission", "enrol", "enroll", "प्रवेश", "प्रवेश", "अॅडमिशन"],
    "Fee issue": ["fee", "fees", "payment", "accounts", "शुल्क", "फी", "फीस", "भरनी", "भरायचे"],
    "Document submission": ["document", "certificate", "submit", "दस्तावेज़", "दस्तऐवज", "कागदपत्र"],
    "Complaint": ["complaint", "problem", "issue", "तक्रार", "शिकायत"],
    "General enquiry": ["enquiry", "question", "information", "माहिती", "जानकारी"],
}


def masked_phone(phone):
    return f"{phone[:2]}*****{phone[-3:]}" if phone and len(phone) == 10 else "[invalid]"


def classify_purpose(text):
    """LLM suggestions have a short timeout; visitor confirmation remains authoritative."""
    text = str(text or "")[:1500]
    cfg = current_app.config
    if cfg.get("LLM_API_URL") and cfg.get("LLM_API_KEY"):
        try:
            payload = json.dumps({"text": text, "task": "classify purpose and suggest department; answer as JSON"}).encode()
            req = URLRequest(cfg["LLM_API_URL"], data=payload, headers={"Authorization": f"Bearer {cfg['LLM_API_KEY']}", "Content-Type": "application/json"}, method="POST")
            with urlopen(req, timeout=2) as response:
                suggestion = json.loads(response.read(10000))
            purpose = suggestion.get("purpose")
            if purpose in list(FALLBACKS) + ["Other"]:
                return {"purpose": purpose, "department": suggestion.get("department"), "confidence": float(suggestion.get("confidence", .75)), "source": "llm"}
        except (URLError, TimeoutError, ValueError, KeyError, TypeError):
            pass
    lower = text.casefold()
    matches = [(purpose, [word for word in words if word in lower]) for purpose, words in FALLBACKS.items()]
    matches = [(purpose, words) for purpose, words in matches if words]
    if not matches:
        return {"purpose": "Other", "department": None, "confidence": 0.35, "source": "keyword"}
    purpose, words = max(matches, key=lambda entry: len(entry[1]))
    return {"purpose": purpose, "department": None, "confidence": min(.92, .55 + .12 * len(words)), "source": "keyword"}


def summarise(text):
    """Create an English receipt summary, with an extractive safe fallback."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()[:3000]
    if not clean:
        return {"title": "Visitor enquiry", "description": "Visitor requested assistance.", "priority": "Normal"}
    priority = "Urgent" if re.search(r"\b(emergency|accident|urgent|ambulance|life[- ]threatening)\b|आपत्कालीन|अपघात|तत्काल", clean, re.I) else "Normal"
    cfg = current_app.config
    if cfg.get("LLM_API_URL") and cfg.get("LLM_API_KEY"):
        try:
            payload = json.dumps({"text": clean, "task": "return clean English description and title under 10 words as JSON"}).encode()
            req = URLRequest(cfg["LLM_API_URL"], data=payload, headers={"Authorization": f"Bearer {cfg['LLM_API_KEY']}", "Content-Type": "application/json"}, method="POST")
            with urlopen(req, timeout=2) as response:
                result = json.loads(response.read(10000))
            title = " ".join(str(result.get("title", "Visitor enquiry")).split()[:9])
            desc = str(result.get("description", clean))[:1000]
            return {"title": title or "Visitor enquiry", "description": desc, "priority": priority}
        except (URLError, TimeoutError, ValueError, KeyError, TypeError):
            pass
    words = clean.rstrip(".!?").split()
    return {"title": " ".join(words[:8]).rstrip(",;:") or "Visitor enquiry", "description": clean, "priority": priority}


def create_registered_request(payload):
    """Create visitor and ticket atomically after the kiosk's explicit yes."""
    phone = re.sub(r"\D", "", str(payload.get("phone", "")))
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        raise ValueError("Phone must be ten digits starting with 6–9")
    name = " ".join(str(payload.get("name", "")).split())
    purpose = str(payload.get("purpose", "")).strip()
    dept_name = str(payload.get("department", "")).strip()
    if not 2 <= len(name) <= 120 or not purpose or len(purpose) > 60:
        raise ValueError("Name and a valid purpose are required")
    if not dept_name or len(dept_name) > 120:
        raise ValueError("A valid department is required")
    language = str(payload.get("language", "en-IN"))
    if language not in {"hi-IN", "mr-IN", "en-IN"}:
        raise ValueError("Unsupported language")
    organization = str(payload.get("organization_type", "school"))
    department = Department.query.filter_by(name=dept_name, organization_type=organization, is_active=True).first()
    if not department:
        raise ValueError("Department is not available for this organisation")
    visitor = Visitor(name=name, phone=phone, preferred_language=language)
    db.session.add(visitor)
    db.session.flush()
    arrival = datetime.now(timezone.utc)
    date_tag = arrival.strftime("%Y%m%d")
    prefix = f"AAG-{date_tag}-"
    db.session.flush()
    seq = db.session.query(db.func.count(Request.id)).filter(Request.ticket_number.like(f"{prefix}%")).scalar() + 1
    ticket = f"{prefix}{seq:04d}"
    for _ in range(99):
        if not Request.query.filter_by(ticket_number=ticket).first():
            break
        seq += 1
        ticket = f"{prefix}{seq:04d}"
    raw = str(payload.get("original_transcript", ""))[:4000]
    result = summarise(payload.get("summary", ""))
    row = Request(visitor_id=visitor.id, department_id=department.id, ticket_number=ticket,
                  purpose=purpose, summary=result["description"], original_transcript=raw,
                  status="Pending", priority=result["priority"], arrival_at=arrival,
                  instructions=f"Please check in at {department.name}. Estimated wait: 10–15 minutes. Keep relevant documents handy.")
    db.session.add(row)
    db.session.commit()
    notify_request("new_request", row)
    return row


def serialize_request(row):
    return {"id": row.id, "ticket": row.ticket_number, "visitor_id": row.visitor_id,
            "name": row.visitor.name, "phone": row.visitor.phone,
            "phone_masked": masked_phone(row.visitor.phone), "language": row.visitor.preferred_language,
            "purpose": row.purpose, "department": row.department.name,
            "department_id": row.department_id, "status": row.status,
            "priority": row.priority, "summary": row.summary,
            "original_transcript": row.original_transcript,
            "instructions": row.instructions, "arrival_at": row.arrival_at.isoformat(),
            "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


def notify_request(event, row, previous_department_id=None):
    if not current_app.config.get("SOCKETIO_ENABLED", True):
        return
    payload = serialize_request(row)
    socketio.emit(event, payload, namespace="/staff", to="all_staff")
    socketio.emit(event, payload, namespace="/staff", to=f"department:{row.department_id}")
    if previous_department_id and previous_department_id != row.department_id:
        socketio.emit(event, payload, namespace="/staff", to=f"department:{previous_department_id}")


def audit(staff, row, action, field=None, old=None, new=None, reason=None):
    old_text = str(old)[:1000] if old is not None else None
    new_text = str(new)[:1000] if new is not None else None
    # Do not store raw phone values in the audit log.
    if field == "phone":
        old_text, new_text = masked_phone(str(old or "")), masked_phone(str(new or ""))
    db.session.add(AuditLog(staff_user_id=staff.id if staff else None,
        request_id=row.id if row else None, action=action, field_name=field,
        old_value=old_text, new_value=new_text, reason=(str(reason)[:500] if reason else None)))
