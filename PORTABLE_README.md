# SetadScope Portable

## For the employee using the application

1. Extract the complete `SetadScope-Portable.zip` to a normal writable folder (for example, Desktop or Documents).
2. Double-click `Start-SetadScope.bat`.
3. Wait for the browser to open. The local dashboard is served at `http://127.0.0.1:18081`.
4. Keep the black console window open while using the application. Closing it stops SetadScope.

No Docker, PostgreSQL server, Node.js, or separately installed Python is required on the target computer.

## Where the data is stored

All persistent data is kept beside the launcher, inside the `data` folder:

- `data/setadscope.db` — SQLite database containing imported auctions, tenders, settings, and collection history.
- `data/raw/` — collector response snapshots and checkpoints.

To back up the application data, stop SetadScope and copy the entire `data` folder. Do not delete `setadscope.db` or the raw-data folder unless you intentionally want to reset local history.

The application starts with an empty local database. It does not import the developer's PostgreSQL volume; the employee collects records directly from Setad.

## Build instructions (developer)

Build on 64-bit Windows with:

- Python 3.12 (64-bit) and pip
- Node.js 22 and npm
- Internet access to download the official Python embeddable runtime and Python package wheels

From the repository root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build-portable.ps1
```

The script builds the React frontend, bundles the Python runtime and backend dependencies, and produces:

- `dist/SetadScope-Portable/`
- `dist/SetadScope-Portable.zip`

The generated package is intended for Windows x64.

## Database architecture

PostgreSQL remains the default backend for Docker/server deployments. The portable launcher explicitly selects SQLite and stores its database in the local `data` directory. Both backends use the same SQLAlchemy models and ingestion logic.

SQLite mode bootstraps its schema from ORM metadata. PostgreSQL continues to use the existing Alembic migrations. The portable package is designed for one local user and does not provide shared multi-user access.
