import tempfile
import unittest
from pathlib import Path

from app import create_app


class ParkingAppTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": Path(self.temp_dir.name) / "test.db",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_check_in_and_check_out_four_wheeler(self):
        check_in = self.client.post(
            "/api/check-in",
            json={
                "plate_number": "ka 01 ab 1234",
                "vehicle_type": "four_wheeler",
                "owner_name": "Asha",
            },
        )
        self.assertEqual(check_in.status_code, 201)
        self.assertEqual(check_in.get_json()["slot_number"], "FW-001")

        active = self.client.get("/api/vehicles").get_json()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["plate_number"], "KA 01 AB 1234")

        check_out = self.client.post(
            "/api/check-out",
            json={"plate_number": "KA 01 AB 1234"},
        )
        self.assertEqual(check_out.status_code, 200)
        receipt = check_out.get_json()["receipt"]
        self.assertEqual(receipt["amount"], 40)
        self.assertEqual(receipt["slot_number"], "FW-001")

    def test_rejects_duplicate_active_vehicle(self):
        payload = {
            "plate_number": "KA 05 XY 9000",
            "vehicle_type": "two_wheeler",
        }
        first = self.client.post("/api/check-in", json=payload)
        duplicate = self.client.post("/api/check-in", json=payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)


if __name__ == "__main__":
    unittest.main()
