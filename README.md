# TripLink

Seat booking for shared trips: providers publish trips, passengers book a seat and get a QR ticket.
FastAPI and MongoDB backend in `backend/`, React frontend in `frontend/`.

## Backend setup

```sh
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
```

Set these in `backend/.env` or the environment:

| Variable | Required | Meaning |
|---|---|---|
| `MONGO_URL` | yes | MongoDB connection string |
| `DB_NAME` | yes | database name |
| `JWT_SECRET_KEY` | yes | token signing key, at least 32 random characters. The server refuses to start without it |
| `CORS_ORIGINS` | no | comma-separated allowed origins, for example `https://triplink.example.com`. Defaults to `*` |

Generate a key with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

Run the API with `.venv/bin/uvicorn server:app --reload` from `backend/`.

## Tests

```sh
backend/.venv/bin/python -m pytest tests
```

The unit tests mock MongoDB, so no database is needed. `backend_test.py` and `backend_test_curl.sh`
are integration scripts against a running deployment and need `REACT_APP_BACKEND_URL`.
