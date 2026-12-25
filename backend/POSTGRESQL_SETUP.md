# PulseRoute PostgreSQL setup (SQLite removed)

1. In pgAdmin, create a database named `smart_ambulance_db` (or choose another name and update the URL).
2. Copy `.env.example` to `.env` inside this `backend` folder.
3. Set `DATABASE_URL` to your local PostgreSQL credentials. Example:
   `postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/smart_ambulance_db`
   URL-encode special characters in the password (for example `@` becomes `%40`).
4. From the `backend` folder, activate your virtual environment and run:
   `python -m pip install -r requirements.txt`
5. Run the backend:
   `uvicorn app.main:app --reload`
6. Check `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/api/health`. Both should report PostgreSQL connected/healthy.

The app creates its ORM tables and its `events` / `hospital_alerts` tables in PostgreSQL at startup. No SQLite database file is used. Existing SQLite data is not automatically copied; export/import it separately if you need to preserve old demo records.
