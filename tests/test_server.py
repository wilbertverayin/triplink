import importlib
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

GOOD_SECRET = "x" * 48
LEAKED_SECRET = "triplink_secret_key_2025"


def load_server(monkeypatch, secret):
    monkeypatch.setenv("MONGO_URL", "mongodb://localhost:27017")
    monkeypatch.setenv("DB_NAME", "triplink_test")
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    sys.modules.pop("server", None)
    return importlib.import_module("server")


def fake_collection():
    collection = MagicMock()
    collection.find_one = AsyncMock(return_value=None)
    collection.insert_one = AsyncMock()
    collection.update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[])
    collection.find = MagicMock(return_value=cursor)
    return collection


def user_doc(role):
    return {"id": "u1", "name": "Ana", "email": "ana@example.com", "role": role}


def trip_doc(**overrides):
    trip = {
        "id": "t1",
        "provider_id": "p1",
        "origin": "Manila",
        "destination": "Baguio",
        "departure_time": datetime.utcnow() + timedelta(days=1),
        "vehicle_type": "bus",
        "price_per_seat": 10.0,
        "seat_capacity": 2,
        "available_seats": 2,
        "vehicle_name": "Bus 1",
        "status": "open",
    }
    trip.update(overrides)
    return trip


@pytest.fixture
def app(monkeypatch):
    server = load_server(monkeypatch, GOOD_SECRET)
    db = MagicMock()
    db.users, db.trips, db.bookings = fake_collection(), fake_collection(), fake_collection()
    monkeypatch.setattr(server, "db", db)
    return server, db, TestClient(server.app)


def auth(server, role):
    return {"Authorization": f"Bearer {server.create_jwt_token('u1', 'ana@example.com', role)}"}


def test_startup_fails_without_jwt_secret(monkeypatch):
    with pytest.raises(RuntimeError):
        load_server(monkeypatch, "")


def test_startup_refuses_the_leaked_secret(monkeypatch):
    with pytest.raises(RuntimeError):
        load_server(monkeypatch, LEAKED_SECRET)


def test_token_signed_with_leaked_secret_is_rejected(app):
    server, db, client = app
    db.users.find_one.return_value = user_doc("passenger")
    forged = jwt.encode(
        {"user_id": "u1", "email": "ana@example.com", "role": "provider",
         "exp": datetime.utcnow() + timedelta(days=1)},
        LEAKED_SECRET,
        algorithm="HS256",
    )
    response = client.get("/api/bookings/my", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_search_escapes_regex_input(app):
    server, db, client = app
    assert client.get("/api/trips/search", params={"origin": "(a+)+$"}).status_code == 200
    query = db.trips.find.call_args.args[0]
    assert query["origin"]["$regex"] == r"\(a\+\)\+\$"


def test_search_rejects_invalid_date(app):
    server, db, client = app
    assert client.get("/api/trips/search", params={"date": "not-a-date"}).status_code == 400


@pytest.mark.parametrize("seat", [0, 3])
def test_booking_rejects_seat_outside_capacity(app, seat):
    server, db, client = app
    db.users.find_one.return_value = user_doc("passenger")
    db.trips.find_one.return_value = trip_doc()
    response = client.post("/api/bookings", json={"trip_id": "t1", "seat_number": seat},
                           headers=auth(server, "passenger"))
    assert response.status_code == 400
    db.bookings.insert_one.assert_not_called()


def test_booking_rejected_when_no_seats_left(app):
    server, db, client = app
    db.users.find_one.return_value = user_doc("passenger")
    db.trips.find_one.return_value = trip_doc(available_seats=0)
    db.trips.update_one.return_value = MagicMock(modified_count=0)
    response = client.post("/api/bookings", json={"trip_id": "t1", "seat_number": 1},
                           headers=auth(server, "passenger"))
    assert response.status_code == 400
    db.bookings.insert_one.assert_not_called()


def test_booking_rejected_on_closed_trip(app):
    server, db, client = app
    db.users.find_one.return_value = user_doc("passenger")
    db.trips.find_one.return_value = trip_doc(status="completed")
    response = client.post("/api/bookings", json={"trip_id": "t1", "seat_number": 1},
                           headers=auth(server, "passenger"))
    assert response.status_code == 400


def test_checkin_rejects_cancelled_booking(app):
    server, db, client = app
    db.users.find_one.return_value = user_doc("provider")
    db.bookings.find_one.return_value = {"id": "b1", "trip_id": "t1", "status": "cancelled"}
    db.trips.find_one.return_value = trip_doc(provider_id="u1")
    db.bookings.update_one.return_value = MagicMock(modified_count=0)
    response = client.put("/api/provider/bookings/b1/checkin", headers=auth(server, "provider"))
    assert response.status_code == 400
    assert db.bookings.update_one.call_args.args[0] == {"id": "b1", "status": "reserved"}
