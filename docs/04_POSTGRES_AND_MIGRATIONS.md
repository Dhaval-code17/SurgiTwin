# PostgreSQL + migrations (run these on your machine - not yet verified by the author)

## A. Start PostgreSQL (pick one)
**Docker:** `cp .env.example .env` (edit the password) then `docker compose up -d`
**No Docker (Ubuntu/WSL):** `sudo apt install -y postgresql && sudo service postgresql start`
  then `sudo -u postgres psql -c "CREATE USER surgitwin WITH PASSWORD 'change-me-please';"`
  and `sudo -u postgres createdb -O surgitwin surgitwin` and `sudo -u postgres createdb -O surgitwin surgitwin_test`

With Docker the test database is: `docker compose exec db createdb -U surgitwin surgitwin_test`

## B. Create the tables with Alembic (once)
```bash
export DATABASE_URL=postgresql+psycopg://surgitwin:change-me-please@localhost:5432/surgitwin
export AUTO_CREATE_TABLES=0
alembic revision --autogenerate -m "initial schema"   # writes migrations/versions/<id>_initial_schema.py - open it and check it lists all tables
alembic upgrade head
```
Commit the generated file in `migrations/versions/`. After any later change to `models.py`: `alembic revision --autogenerate -m "what changed"` then `alembic upgrade head`.

## C. Run the API tests on PostgreSQL
```bash
export TEST_DATABASE_URL=postgresql+psycopg://surgitwin:change-me-please@localhost:5432/surgitwin_test
pytest tests/test_api.py -q
```
**Use the separate `surgitwin_test` database - the tests drop and recreate its tables.** Send me the output if anything fails.

## D. Run the API on PostgreSQL
```bash
export DATABASE_URL=postgresql+psycopg://surgitwin:change-me-please@localhost:5432/surgitwin
export AUTO_CREATE_TABLES=0
uvicorn backend.app.main:app --reload
```
