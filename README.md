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
db/migrations/    Upgrades for databases loaded from an older schema.sql
tests/            Cross-component tests: contract consistency + schema against real MySQL
android/          Android app (Java, API 24+). Phase 1 TouchalyticsApp → Phase 2 client
server/           Python web service + trainer. Phase 1 TouchalyticsServer → Phase 2 Flask/MySQL service
docs/             Requirements book, design document, course materials
```

Planned (per the design doc): `scripts/` (Firebase migration) and a root `Makefile` with
`make test`.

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
export DATABASE_URL='mysql+pymysql://touchalytics_svc:PASSWORD@127.0.0.1:3306/touchalytics'
flask --app 'touchalytics_server:create_app()' run --host 127.0.0.1 --port 5001
```

A database loaded from an older `db/schema.sql` needs the scripts in `db/migrations/` that came
after it, in order; a new database needs only `db/schema.sql`. Without
`001_d13_training_exclusions.sql`, every stroke upload fails with an unknown-column error.
Without `002_d15_drop_image_comparison.sql`, enrollment needs 17 strokes in a use case the app
no longer offers, so no one can enroll (decisions D14, D15).

Keep it bound to `127.0.0.1` with debug off. `TOUCHALYTICS_ENROLL_MIN` (default 50) and
`TOUCHALYTICS_MODEL_DIR` are optional. `python -m touchalytics_server.trainer` trains a model by
hand (the service also trains on demand).

To evaluate the lock policy (Req 8.4.5), record sessions with a swiper label: long-press the
app's toolbar to open the session settings, enter who is swiping, and change it at each handoff.
**Enter the owner's label first:** the first label of a session is taken as the owner, and strokes
with any other label are stored but not trained on or counted (docs/decisions.md D13). When a
live session locks, its verification strokes are excluded the same way. Then replay the sessions at several (K, N)
settings:

```bash
python -m touchalytics_server.replay                  # (5,8), (3,5), (7,10) as a table
python -m touchalytics_server.replay --policy 4,6 --json
```

`replay` uses the results the phone received. To compare verifiers on the same recorded strokes,
`evaluate` re-scores them with each model, holding out whole sessions and one unseen person at a
time (docs/decisions.md D16). It takes a few minutes, and needs strokes from at least 3 people:

```bash
python -m touchalytics_server.evaluate                    # before/after D16 and both KNNs, at 5 of 8 and 7 of 10
python -m touchalytics_server.evaluate --select-features  # also redo the feature selection (slower)
```

Use the user's number as the swiper label, e.g. `23`, so the evaluation knows who swiped.

### Android app

1. Open `android/` in Android Studio and let Gradle sync. The wrapper is Gradle 9.2.1, which runs on
   Android Studio's bundled JDK (25). If Android Studio offers to upgrade the Android Gradle Plugin
   to 9.x, decline for now. That upgrade should be its own deliberate change.
2. The app talks to `http://10.0.2.2:5001/`, which is your computer as seen from the emulator.
   For a phone over USB, run `adb reverse tcp:5001 tcp:5001` and build with
   `-Ptouchalytics.serverUrl=http://127.0.0.1:5001/`, so the service can stay on localhost.
3. The emulator needs hardware graphics (Device Manager → edit the device → Graphics: Hardware).
   With software rendering it can crash on boot.

### Phase 1 only: Firebase

The Phase 1 baseline still needs Firebase (removed in Phase 2, Req 5.4.1):

- `android/app/google-services.json`, from the Firebase console
- `server/firebase_service_key.json`, the Admin SDK service account key
- `FIREBASE_DB_URL` in `server/app.py`

## Secrets

Never commit credentials (Req 9.3.4). `.gitignore` already excludes Firebase keys, `.env` files,
keystores, trained model pickles, and data exports. Keep database passwords in a local `.env`
file, which is not committed.
