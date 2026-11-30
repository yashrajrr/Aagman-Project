import unittest
from . import create_app
from .extensions import db
from .seed import seed_demo


class KioskFlowChecks(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "JWT_SECRET_KEY": "test-secret-for-aagman-unit-tests-32", "SECRET_KEY": "test-secret-for-aagman-unit-tests-32", "CORS_ORIGINS": ["*"]})
        self.client = self.app.test_client()
        with self.app.app_context():
            seed_demo()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_confirmed_normal_registration(self):
        response = self.client.post("/api/kiosk/register", json={"confirmed": True,
            "name": "Rohan Patil", "phone": "9876543210", "purpose": "Admission enquiry",
            "department": "Admissions Office", "organization_type": "school", "language": "en-IN",
            "summary": "Asking about the admission process.", "original_transcript": "Admission details please."})
        self.assertEqual(response.status_code, 201)
        self.assertRegex(response.json["request"]["ticket"], r"^AAG-\d{8}-\d{4}$")
        self.assertEqual(response.json["request"]["status"], "Pending")

    def test_bad_number_is_rejected_then_correction_registers(self):
        payload = {"confirmed": True, "name": "Rohan Patil", "phone": "12345", "purpose": "Fee issue",
            "department": "Accounts Office", "organization_type": "school", "language": "hi-IN",
            "summary": "मुझे फीस की रसीद चाहिए।"}
        rejected = self.client.post("/api/kiosk/register", json=payload)
        self.assertEqual(rejected.status_code, 400)
        payload["phone"] = "9876543210"  # Visitor corrects the misheard number.
        corrected = self.client.post("/api/kiosk/register", json=payload)
        self.assertEqual(corrected.status_code, 201)
        self.assertEqual(corrected.json["request"]["phone"], "9876543210")

    def test_staff_escalation_raises_socket_event(self):
        login = self.client.post("/api/staff/login", json={"username": "admin", "password": "admin123"})
        token = login.json["access_token"]
        socket_client = self.app.extensions["socketio"].test_client(self.app, namespace="/staff", auth={"token": token})
        response = self.client.post("/api/kiosk/staff-alert", json={"location": "Reception kiosk"})
        self.assertEqual(response.status_code, 202)
        self.assertTrue(any(packet["name"] == "staff_alert" for packet in socket_client.get_received("/staff")))

    def test_mixed_language_classification_after_language_switch(self):
        response = self.client.post("/api/kiosk/classify", json={"organization_type": "school",
            "utterance": "Hindi mein baat karo, mujhe admission ke baare mein puchna hai"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["purpose"], "Admission enquiry")
        self.assertEqual(response.json["department"], "Admissions Office")

    def test_registration_requires_explicit_confirmation(self):
        response = self.client.post("/api/kiosk/register", json={"confirmed": False})
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
