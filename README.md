# Touchalytics — Phase 2

EE418 Software Engineering Senior Design · Christian Garrelts, Marqus McIntosh, Brendan Kelley

Continuous authentication from touchscreen swipes, after Frank et al., *Touchalytics* (IEEE TIFS 2013).
Phase 2 replaces the Phase 1 pipeline (11 features → Firebase → Flask KNN) with 30 features, MySQL
behind a REST service, one Isolation Forest per enrolled user that answers "is this still the user
who logged in?" (docs/decisions.md D12, tuned in D16), and a sliding-window session lock. The
Phase 1 KNN is kept as the baseline every new model is compared against.

The spec is in `docs/`:

| Document | What it governs |
|---|---|
| [`docs/requirements-book-rev4-marked.pdf`](docs/requirements-book-rev4-marked.pdf) | What the system must do (numbered requirements, e.g. 4.4.4) |
| [`docs/software-design-document.pdf`](docs/software-design-document.pdf) | How each requirement is built (components, schema, endpoints) |
| [`docs/feature-definitions.md`](docs/feature-definitions.md) | Exact formulas for the 30 features, rejection rules, worked example |
| [`docs/decisions.md`](docs/decisions.md) | Implementation decisions where the spec was silent, with rejected alternatives |
| [`docs/test-case-specification.pdf`](docs/test-case-specification.pdf) | Test cases and the requirement traceability matrix, built from [`docs/test-cases/`](docs/test-cases/) by `build.py` |
| [`docs/test-results-report.pdf`](docs/test-results-report.pdf) | Results of every test case: automated runs, inspections and the recorded sessions, built by `collect_results.py` and `build_results.py` |
| [`docs/spec-revisions/`](docs/spec-revisions/) | Scripts that revise the requirements book and SDD PDFs in place (they have no editable source) |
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

### Database (MySQL 8.4)

Any MySQL 8.4 works. The easiest is a container, with Docker (Windows, Mac) or Podman (Linux,
same commands with `podman` in place of `docker`). Pick your own passwords and never commit them:

```bash
docker run -d --name touchalytics-db -p 127.0.0.1:3306:3306 \
  -e MYSQL_ROOT_PASSWORD=ROOT_PASSWORD -e MYSQL_DATABASE=touchalytics \
  -v touchalytics-mysql:/var/lib/mysql mysql:8.4
docker logs -f touchalytics-db     # wait for "ready for connections ... port: 3306", then Ctrl+C
docker exec -i touchalytics-db mysql -uroot -pROOT_PASSWORD touchalytics < db/schema.sql
docker exec -i touchalytics-db mysql -uroot -pROOT_PASSWORD -e \
  "CREATE USER 'touchalytics_svc'@'%' IDENTIFIED BY 'SVC_PASSWORD';
   GRANT SELECT, INSERT, UPDATE, DELETE ON touchalytics.* TO 'touchalytics_svc'@'%';"
```

In Windows PowerShell, `<` does not work: use
`Get-Content db/schema.sql | docker exec -i touchalytics-db mysql -uroot -pROOT_PASSWORD touchalytics`.
After a reboot, `docker start touchalytics-db` brings it back with its data. The service account
can read and write rows but not change the schema (Req 5.4.7).

**To work on the team's recorded data** instead of an empty database, load a dump from the laptop
that ran the sessions in place of `db/schema.sql`, and copy the current model file into
`TOUCHALYTICS_MODEL_DIR` (or retrain, below). Swipe data and dumps stay out of git: keep them in
`data/`, which is ignored. Strokes recorded on two laptops end up in two separate databases, so
use one laptop as the server for anything you want to keep.

```bash
docker exec touchalytics-db mysqldump -uroot -pROOT_PASSWORD --single-transaction touchalytics > data/touchalytics.sql   # on the server laptop
docker exec -i touchalytics-db mysql -uroot -pROOT_PASSWORD touchalytics < data/touchalytics.sql
```

### Server (Python 3.11+)

```bash
cd server
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DATABASE_URL='mysql+pymysql://touchalytics_svc:SVC_PASSWORD@127.0.0.1:3306/touchalytics'
export ADMIN_TOKEN='any-long-random-string'   # optional: enables POST /model/retrain
flask --app 'touchalytics_server:create_app()' run --host 127.0.0.1 --port 5001
```

A database loaded from an older `db/schema.sql` needs the scripts in `db/migrations/` that came
after it, in order; a new database needs only `db/schema.sql`. Without
`001_d13_training_exclusions.sql`, every stroke upload fails with an unknown-column error.
Without `002_d15_drop_image_comparison.sql`, enrollment needs 17 strokes in a use case the app
no longer offers, so no one can enroll (decisions D14, D15).

Keep it bound to `127.0.0.1` with debug off. `curl http://127.0.0.1:5001/health` shows the
database status and the model version being served. `TOUCHALYTICS_ENROLL_MIN` (default 50) and
`TOUCHALYTICS_MODEL_DIR` (default `server/models/`) are optional.

The service trains on its own when a newly enrolled user first authenticates. To retrain by hand,
run `python -m touchalytics_server.trainer`, or with `ADMIN_TOKEN` set:
`curl -X POST -H "X-Admin-Token: $ADMIN_TOKEN" http://127.0.0.1:5001/model/retrain`. Without
`ADMIN_TOKEN` that endpoint always answers 401 (D10). A new model becomes current only if it
separates unseen people better than the Phase 1 KNN, or was trained on fewer than 3 users;
otherwise it is kept as a candidate (D16).

To evaluate the lock policy (Req 8.4.5), record sessions with a swiper label: long-press the
app's toolbar to open the session settings, enter who is swiping, and change it at each handoff.
The evaluation phone runs the lock at **7 of 10**, set in the same dialog; the app's default stays
5 of 8 because Req 8.4.3 fixes it (D16).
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

1. In Android Studio, open the **`android/`** folder (File → Open), not the repository root: the
   root has no Gradle project, so Studio finds nothing to run there. Let Gradle sync. The wrapper
   is Gradle 9.2.1, which runs on Android Studio's bundled JDK. If Studio offers to upgrade the
   Android Gradle Plugin to 9.x, decline for now. That upgrade should be its own deliberate change.
2. By default the app talks to `http://10.0.2.2:5001/`, which is your computer as seen from the
   emulator. It cannot reach the server from a real phone.
3. The emulator needs hardware graphics (Device Manager → edit the device → Graphics: Hardware).
   With software rendering it can crash on boot.

#### A phone over USB

The phone reaches the service through the USB cable, so the service can stay on localhost:

1. Turn on Developer options and USB debugging on the phone, plug it in, and accept the prompt.
   Set the USB mode to File transfer if `adb devices` does not list it.
2. Build the app for that address. Add this line to your **global** Gradle properties, so it is
   never committed: `~/.gradle/gradle.properties` (Windows:
   `C:\Users\<you>\.gradle\gradle.properties`). In Studio it appears as Gradle Scripts →
   gradle.properties (Global Properties) once the file exists. Sync afterwards.

   ```properties
   touchalytics.serverUrl=http://127.0.0.1:5001/
   ```

   From the command line, `-Ptouchalytics.serverUrl=http://127.0.0.1:5001/` does the same.
3. Forward the port, **again after every replug**: `adb reverse tcp:5001 tcp:5001` (adb is in
   the SDK's `platform-tools`). To have Studio do it on each Run: Run → Edit Configurations →
   app → Before launch → + → Run External tool → +, with Program the adb path and Arguments
   `reverse tcp:5001 tcp:5001`. With an emulator running as well, adb reports "more than one
   device"; close the emulator.
4. Select **app** and the phone in the toolbar and press Run. To see and control the phone from
   Studio, open View → Tool Windows → Running Devices and add the phone (Settings → Tools →
   Device Mirroring can start it automatically).

If Studio offers to uninstall the app first, the phone has a build signed on another laptop.
Uninstalling deletes strokes still waiting to upload, so check that the status strip shows
`Pending 0` first. Command-line builds need a full JDK: if Gradle fails with "does not provide
the required capabilities: [JAVA_COMPILER]", set `JAVA_HOME` to Studio's bundled one
(`<Android Studio>/jbr`).

### Phase 1 only: Firebase

The Phase 1 baseline still needs Firebase (removed in Phase 2, Req 5.4.1):

- `android/app/google-services.json`, from the Firebase console
- `server/firebase_service_key.json`, the Admin SDK service account key
- `FIREBASE_DB_URL` in `server/app.py`

## Secrets

Never commit credentials (Req 9.3.4). `.gitignore` already excludes Firebase keys, `.env` files,
keystores, trained model pickles, and data exports. Keep database passwords in a local `.env`
file, which is not committed.
