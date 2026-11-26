# Touchalytics — Phase 2

EE418 Software Engineering Senior Design · Christian Garrelts, Marqus McIntosh, Brendan Kelley

Continuous authentication from touchscreen swipes, after Frank et al., *Touchalytics* (IEEE TIFS 2013).
Phase 2 replaces the Phase 1 pipeline (11 features → Firebase → Flask KNN) with 30 features, MySQL
behind a REST service, an SVM classifier evaluated against the Phase 1 baseline, and a sliding-window
session lock.

The spec is in `docs/`:

| Document | What it governs |
|---|---|
| [`docs/requirements-book-rev3-marked.pdf`](docs/requirements-book-rev3-marked.pdf) | What the system must do (numbered requirements, e.g. 4.4.4) |
| [`docs/software-design-document.pdf`](docs/software-design-document.pdf) | How each requirement is built (components, schema, endpoints) |
| [`docs/feature-definitions.md`](docs/feature-definitions.md) | Exact formulas for the 30 features, rejection rules, worked example |
| [`docs/decisions.md`](docs/decisions.md) | Implementation decisions where the spec was silent, with rejected alternatives |
| [`docs/course/`](docs/course/) | Course handouts and Phase 1 materials |

Reference requirement numbers in commits and PRs (`Req 5.4.4`) so work stays traceable.

## Repository layout

```
api/openapi.yaml  REST contract (Req 6.4.4). The single source of truth for the 30 feature names and their order
db/schema.sql     MySQL 8.4 schema (SDD 6.1). Constraints enforce the data rules (Req 5.4)
tests/            Cross-component tests: contract consistency + schema against real MySQL
android/          Android app (Java, API 24+). Phase 1 TouchalyticsApp → Phase 2 client
server/           Python web service + trainer. Phase 1 TouchalyticsServer → Phase 2 Flask/MySQL service
docs/             Requirements book, design document, course materials
```

Planned (per the design doc): `scripts/` (Firebase migration, lock-policy replay) and a root
`Makefile` with `make test`.

### Changing the contract

The feature list lives in `FeatureVector` in `api/openapi.yaml`. Its property order is FEATURE_ORDER.
The `strokes` columns in `db/schema.sql`, the app's `FeatureName` enum, and the server's
`FEATURE_ORDER` must follow it, and `tests/test_contract.py` fails if they drift apart. Change the
contract in its own PR, before code depends on it (Req 6.4.4).

## Tests

```bash
pip install -r requirements-dev.txt   # into any venv, e.g. server/.venv
pytest                                # contract tests + schema tests
```

The schema tests start a throwaway `mysql:8.4` container with Podman or Docker and remove it at the
end. To use an existing server instead, set `MYSQL_TEST_URL=mysql://user:pass@host:3306`; the tests
create and drop their own `touchalytics_test` database. With neither available, the MySQL tests are
skipped.

The tag `phase1-baseline` marks the untouched Phase 1 code. Use `git diff phase1-baseline` to see everything Phase 2 changed.

## Setup

### Server (Python 3.11+)

```bash
cd server
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # listens on :5001
```

### Android app

1. Open `android/` in Android Studio and let Gradle sync. The wrapper is Gradle 9.2.1, which runs on
   Android Studio's bundled JDK (25). If Android Studio offers to upgrade the Android Gradle Plugin
   to 9.x, decline for now. That upgrade should be its own deliberate change.
2. Set `SERVER_BASE_URL` in `Constants.java`. From the emulator, your computer is
   `http://10.0.2.2:5001/`. From a physical phone, use your computer's LAN IP.

### Phase 1 only: Firebase

The Phase 1 baseline still needs Firebase (removed in Phase 2, Req 5.4.1):

- `android/app/google-services.json`, from the Firebase console
- `server/firebase_service_key.json`, the Admin SDK service account key
- `FIREBASE_DB_URL` in `server/app.py`

## Secrets

Never commit credentials (Req 9.3.4). `.gitignore` already excludes Firebase keys, `.env` files,
keystores, trained model pickles, and data exports. Keep database passwords in a local `.env`
file, which is not committed.
