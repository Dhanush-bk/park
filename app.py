from datetime import datetime, timezone
import sqlite3
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request


BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "parking.db"

VEHICLE_TYPES = {
    "two_wheeler": {
        "label": "Two Wheeler",
        "capacity": 80,
        "base_rate": 15,
        "hourly_rate": 8,
    },
    "four_wheeler": {
        "label": "Four Wheeler",
        "capacity": 45,
        "base_rate": 40,
        "hourly_rate": 20,
    },
}


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(DATABASE=DATABASE)

    if test_config:
        app.config.update(test_config)

    @app.before_request
    def before_request():
        get_db()

    @app.teardown_appcontext
    def close_db(error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.route("/")
    def index():
        return render_template("index.html", vehicle_types=VEHICLE_TYPES)

    @app.get("/api/summary")
    def summary():
        return jsonify(build_summary())

    @app.get("/api/vehicles")
    def active_vehicles():
        rows = get_db().execute(
            """
            SELECT id, plate_number, vehicle_type, owner_name, phone, slot_number,
                   check_in_at
            FROM parking_entries
            WHERE check_out_at IS NULL
            ORDER BY check_in_at DESC
            """
        ).fetchall()
        return jsonify([serialize_active(row) for row in rows])

    @app.post("/api/check-in")
    def check_in():
        payload = request.get_json(silent=True) or {}
        plate_number = normalize_plate(payload.get("plate_number"))
        vehicle_type = payload.get("vehicle_type")
        owner_name = (payload.get("owner_name") or "").strip()
        phone = (payload.get("phone") or "").strip()

        if not plate_number:
            return api_error("Vehicle number is required.", 400)
        if vehicle_type not in VEHICLE_TYPES:
            return api_error("Choose two wheeler or four wheeler.", 400)

        db = get_db()
        existing = db.execute(
            """
            SELECT id FROM parking_entries
            WHERE plate_number = ? AND check_out_at IS NULL
            """,
            (plate_number,),
        ).fetchone()
        if existing:
            return api_error("This vehicle is already parked.", 409)

        occupied = count_active(vehicle_type)
        config = VEHICLE_TYPES[vehicle_type]
        if occupied >= config["capacity"]:
            return api_error(f"{config['label']} parking is full.", 409)

        slot_number = next_slot(vehicle_type)
        check_in_at = now_iso()
        db.execute(
            """
            INSERT INTO parking_entries
                (plate_number, vehicle_type, owner_name, phone, slot_number, check_in_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (plate_number, vehicle_type, owner_name, phone, slot_number, check_in_at),
        )
        db.commit()

        return jsonify(
            {
                "message": "Vehicle checked in.",
                "slot_number": slot_number,
                "summary": build_summary(),
            }
        ), 201

    @app.post("/api/check-out")
    def check_out():
        payload = request.get_json(silent=True) or {}
        plate_number = normalize_plate(payload.get("plate_number"))
        if not plate_number:
            return api_error("Vehicle number is required.", 400)

        db = get_db()
        row = db.execute(
            """
            SELECT id, plate_number, vehicle_type, owner_name, phone, slot_number,
                   check_in_at
            FROM parking_entries
            WHERE plate_number = ? AND check_out_at IS NULL
            """,
            (plate_number,),
        ).fetchone()
        if not row:
            return api_error("No active parking entry found for this vehicle.", 404)

        check_out_at = now_iso()
        bill = calculate_bill(row["vehicle_type"], row["check_in_at"], check_out_at)
        db.execute(
            """
            UPDATE parking_entries
            SET check_out_at = ?, amount = ?
            WHERE id = ?
            """,
            (check_out_at, bill["amount"], row["id"]),
        )
        db.commit()

        return jsonify(
            {
                "message": "Vehicle checked out.",
                "receipt": {
                    **serialize_active(row),
                    "check_out_at": check_out_at,
                    **bill,
                },
                "summary": build_summary(),
            }
        )

    @app.get("/api/history")
    def history():
        rows = get_db().execute(
            """
            SELECT id, plate_number, vehicle_type, owner_name, phone, slot_number,
                   check_in_at, check_out_at, amount
            FROM parking_entries
            WHERE check_out_at IS NOT NULL
            ORDER BY check_out_at DESC
            LIMIT 20
            """
        ).fetchall()
        return jsonify([serialize_history(row) for row in rows])

    with app.app_context():
        init_db()

    return app


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(get_current_app_database())
        g.db.row_factory = sqlite3.Row
    return g.db


def get_current_app_database():
    from flask import current_app

    return current_app.config["DATABASE"]


def init_db():
    db = get_db()
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS parking_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plate_number TEXT NOT NULL,
            vehicle_type TEXT NOT NULL,
            owner_name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            slot_number TEXT NOT NULL,
            check_in_at TEXT NOT NULL,
            check_out_at TEXT,
            amount INTEGER
        )
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_active_plate
        ON parking_entries (plate_number, check_out_at)
        """
    )
    db.commit()


def normalize_plate(value):
    return " ".join(str(value or "").upper().split())


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(value):
    return datetime.fromisoformat(value)


def count_active(vehicle_type):
    row = get_db().execute(
        """
        SELECT COUNT(*) AS total FROM parking_entries
        WHERE vehicle_type = ? AND check_out_at IS NULL
        """,
        (vehicle_type,),
    ).fetchone()
    return row["total"]


def next_slot(vehicle_type):
    prefix = "TW" if vehicle_type == "two_wheeler" else "FW"
    rows = get_db().execute(
        """
        SELECT slot_number FROM parking_entries
        WHERE vehicle_type = ? AND check_out_at IS NULL
        """,
        (vehicle_type,),
    ).fetchall()
    used = {row["slot_number"] for row in rows}
    for number in range(1, VEHICLE_TYPES[vehicle_type]["capacity"] + 1):
        slot = f"{prefix}-{number:03d}"
        if slot not in used:
            return slot
    raise RuntimeError("No slot available")


def calculate_bill(vehicle_type, check_in_at, check_out_at):
    config = VEHICLE_TYPES[vehicle_type]
    started = parse_iso(check_in_at)
    ended = parse_iso(check_out_at)
    total_minutes = max(1, round((ended - started).total_seconds() / 60))
    chargeable_hours = max(1, (total_minutes + 59) // 60)
    amount = config["base_rate"] + max(0, chargeable_hours - 1) * config["hourly_rate"]
    return {
        "duration_minutes": total_minutes,
        "chargeable_hours": chargeable_hours,
        "amount": amount,
    }


def build_summary():
    db = get_db()
    summary = {}
    for key, config in VEHICLE_TYPES.items():
        occupied = count_active(key)
        summary[key] = {
            **config,
            "occupied": occupied,
            "available": config["capacity"] - occupied,
        }

    revenue_row = db.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS revenue
        FROM parking_entries
        WHERE check_out_at IS NOT NULL
        """
    ).fetchone()
    active_total = sum(item["occupied"] for item in summary.values())
    return {
        "vehicle_types": summary,
        "active_total": active_total,
        "revenue": revenue_row["revenue"],
    }


def serialize_active(row):
    check_in = parse_iso(row["check_in_at"])
    parked_minutes = max(
        1, round((datetime.now(timezone.utc) - check_in).total_seconds() / 60)
    )
    return {
        "id": row["id"],
        "plate_number": row["plate_number"],
        "vehicle_type": row["vehicle_type"],
        "vehicle_label": VEHICLE_TYPES[row["vehicle_type"]]["label"],
        "owner_name": row["owner_name"],
        "phone": row["phone"],
        "slot_number": row["slot_number"],
        "check_in_at": row["check_in_at"],
        "parked_minutes": parked_minutes,
    }


def serialize_history(row):
    return {
        "id": row["id"],
        "plate_number": row["plate_number"],
        "vehicle_type": row["vehicle_type"],
        "vehicle_label": VEHICLE_TYPES[row["vehicle_type"]]["label"],
        "owner_name": row["owner_name"],
        "phone": row["phone"],
        "slot_number": row["slot_number"],
        "check_in_at": row["check_in_at"],
        "check_out_at": row["check_out_at"],
        "amount": row["amount"],
        **calculate_bill(row["vehicle_type"], row["check_in_at"], row["check_out_at"]),
    }


def api_error(message, status):
    return jsonify({"error": message}), status


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5001)
