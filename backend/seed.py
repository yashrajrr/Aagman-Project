from datetime import datetime, timedelta, timezone
import os
from .extensions import bcrypt, db
from .models import Department, Request, StaffUser, Visitor

DEPARTMENTS = {
    "school": ["Admissions Office", "Accounts Office", "Principal’s Office", "Academic Office", "General Reception"],
    "college": ["Admissions Office", "Accounts Office", "Registrar’s Office", "Student Affairs", "General Reception"],
    "hospital": ["Emergency & Triage", "Outpatient Department", "Accounts & Billing", "Medical Records", "General Enquiry"],
    "office": ["Human Resources", "Accounts & Finance", "Administration", "Information Technology", "General Enquiry"],
    "government": ["Citizen Services", "Document Centre", "Accounts & Revenue", "Public Grievances", "General Enquiry"],
}
SAMPLES = [
    ("Meera Kulkarni", "9876543210", "Admission enquiry", "The parent would like information about Grade 6 admission dates and required documents.", "en-IN"),
    ("Arjun Deshpande", "9123456789", "Fee issue", "Online payment was made but the fee receipt is not visible in the parent portal.", "en-IN"),
    ("सुनिता शर्मा", "9988776655", "Meeting someone", "मुख्याध्यापक से मुलाक़ात के बारे में पूछना है।", "hi-IN"),
    ("Rahul Patil", "8877665544", "Document submission", "Submitting the original transfer certificate and recent photographs.", "en-IN"),
    ("Farah Khan", "7654321098", "Complaint", "The school bus did not arrive at the assigned stop this morning.", "en-IN"),
    ("गणेश पाटील", "7654321098", "Fee issue", "वार्षिक शुल्क भरण्यासाठी हप्त्याची माहिती हवी आहे.", "mr-IN"),
    ("Anjali Rao", "8765432109", "Admission enquiry", "Enquiry about nursery admissions and the documents required.", "en-IN"),
    ("Dev Shah", "9987654321", "Meeting someone", "Scheduled appointment with the school counsellor.", "en-IN"),
    ("प्रिया देशमुख", "9123456701", "General enquiry", "शाळेच्या वेळापत्रकाबद्दल माहिती हवी आहे.", "mr-IN"),
    ("Kavita Joshi", "9012345678", "Document submission", "Submitting the student's birth certificate for admission.", "en-IN"),
    ("Amit Verma", "9345678012", "Fee issue", "I need a copy of last month's tuition payment receipt.", "en-IN"),
    ("शेखर पाटील", "9765432108", "Admission enquiry", "मुलाच्या प्रवेशासाठी अर्ज कुठे मिळेल?", "mr-IN"),
    ("Nisha Mehta", "8456789012", "Complaint", "The classroom projector has not been working for several weeks.", "en-IN"),
    ("रमेश कुमार", "8654321097", "General enquiry", "मुझे स्कूल बस का समय जानना है।", "hi-IN"),
    ("Ishita Sen", "7987654321", "Meeting someone", "I have an appointment with the academic coordinator.", "en-IN"),
    ("विजया जाधव", "9876501234", "Document submission", "शाळा सोडल्याचा दाखला सादर करायचा आहे.", "mr-IN"),
    ("Kabir Malhotra", "6543210987", "General enquiry", "Asking about the library's weekend opening hours.", "en-IN"),
    ("साक्षी पवार", "8765432190", "Admission enquiry", "पहिलीच्या प्रवेशासाठी वयाची अट काय आहे?", "mr-IN"),
    ("Rohan Patil", "7654321089", "Fee issue", "Please help me understand the transport fee on the bill.", "en-IN"),
    ("Neha Kulkarni", "9876509876", "Meeting someone", "Parent teacher meeting with class teacher.", "en-IN"),
    ("अजय यादव", "9987654012", "General enquiry", "विद्यालय का कार्यालय कितने बजे बंद होता है?", "hi-IN"),
    ("Pooja Nair", "8876501234", "Complaint", "A dangerous damaged step near the entrance needs urgent attention.", "en-IN"),
    ("मकरंद शिंदे", "9123409876", "Meeting someone", "मुख्याध्यापकांची भेट घ्यायची आहे.", "mr-IN"),
    ("Sara Thomas", "7654321987", "Admission enquiry", "Asking about the application deadline for the new academic year.", "en-IN"),
    ("काजल शर्मा", "8234567890", "Fee issue", "मुझे फीस की रसीद चाहिए।", "hi-IN"),
    ("Yash Agarwal", "9765401238", "Document submission", "Handing in two passport size photos and a residence proof document.", "en-IN"),
    ("दिपाली मोरे", "8432109876", "Complaint", "शाळेच्या मैदानातील दिवे चालत नाहीत.", "mr-IN"),
    ("Anil Bhosale", "7890123456", "General enquiry", "Please point me toward the school's lost property desk.", "en-IN"),
    ("रीना सिंह", "9678123450", "Admission enquiry", "नए दाखिले की प्रक्रिया के बारे में जानकारी चाहिए।", "hi-IN"),
    ("Vikram Iyer", "6890123457", "Meeting someone", "I am here for my scheduled meeting with the principal.", "en-IN"),
    ("माया कुलकर्णी", "7891234560", "Document submission", "विद्यार्थ्याचे ओळखपत्र कार्यालयात जमा करायचे आहे.", "mr-IN"),
    ("Fatima Ali", "9712345680", "Other", "A visitor needs help finding the correct campus entrance.", "en-IN"),
]


def seed_demo():
    db.create_all()
    departments = {}
    for org, names in DEPARTMENTS.items():
        for name in names:
            row = Department.query.filter_by(name=name, organization_type=org).first()
            if not row:
                row = Department(name=name, organization_type=org)
                db.session.add(row)
            departments[(org, name)] = row
    db.session.flush()
    school = DEPARTMENTS["school"]
    defaults = [
        (os.getenv("BOOTSTRAP_ADMIN_USERNAME", "admin"), os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "admin123"), "Admin", None),
        (os.getenv("BOOTSTRAP_RECEPTIONIST_USERNAME", "receptionist"), os.getenv("BOOTSTRAP_RECEPTIONIST_PASSWORD", "front123"), "Receptionist", None),
        (os.getenv("BOOTSTRAP_STAFF_USERNAME", "staff"), os.getenv("BOOTSTRAP_STAFF_PASSWORD", "staff123"), "Department Staff", departments[("school", school[0])].id),
    ]
    for username, password, role, department_id in defaults:
        if not StaffUser.query.filter_by(username=username).first():
            db.session.add(StaffUser(username=username, password_hash=bcrypt.generate_password_hash(password).decode(), role=role, department_id=department_id))
    if Request.query.count() < 32:
        from random import Random
        rng = Random(45)
        statuses = ["Pending", "In Progress", "Completed", "Pending", "In Progress", "Completed"]
        purposes = ["Meeting someone", "Admission enquiry", "Fee issue", "Document submission", "Complaint", "General enquiry", "Other"]
        now = datetime.now(timezone.utc)
        for index, (name, phone, purpose, summary, language) in enumerate(SAMPLES):
            visitor = Visitor.query.filter_by(name=name, phone=phone).first()
            if not visitor:
                visitor = Visitor(name=name, phone=phone, preferred_language=language)
                db.session.add(visitor)
                db.session.flush()
            org = "school" if index % 5 != 4 else "college"
            purpose = purpose if purpose in purposes else purposes[index % len(purposes)]
            if purpose == "Meeting someone":
                department_name = DEPARTMENTS[org][2] if org == "school" else DEPARTMENTS[org][3]
            elif purpose in {"Admission enquiry", "Document submission"}: department_name = DEPARTMENTS[org][0]
            elif purpose == "Fee issue": department_name = DEPARTMENTS[org][1]
            elif purpose == "Complaint": department_name = DEPARTMENTS[org][4]
            else: department_name = DEPARTMENTS[org][4]
            arrival = now - timedelta(days=(index // 7), minutes=index * 8)
            ticket = f"AAG-{arrival.strftime('%Y%m%d')}-{index + 1:04d}"
            if Request.query.filter_by(ticket_number=ticket).first():
                continue
            dept = departments[(org, department_name)]
            db.session.add(Request(visitor=visitor, department=dept, ticket_number=ticket, purpose=purpose,
                summary=summary, original_transcript=summary, status=statuses[index % len(statuses)],
                priority="Urgent" if index == 21 else "Normal", arrival_at=arrival,
                instructions=f"Please check in at {department_name}. Estimated wait: 10–15 minutes. Keep relevant documents handy."))
    db.session.commit()
