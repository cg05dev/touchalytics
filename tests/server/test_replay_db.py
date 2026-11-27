"""The replay reads recorded sessions from MySQL (Req 8.4.5, TC-CA-06)."""
import json

from conftest import EXAMPLE_FEATURES, add_strokes, register

from touchalytics_server import ENROLL_MIN, repository, replay


def authenticate(client, user_id, sequence, label, tag="eval-1"):
    r = client.post(f"/authenticate/{user_id}", json={
        "features": EXAMPLE_FEATURES, "sessionTag": tag, "clientSequence": sequence, "swiperLabel": label})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["match"]


def test_events_come_back_per_session_in_capture_order(client, engine, sql):
    register(client, 12)
    add_strokes(client, 12, ENROLL_MIN)
    # Answers can be logged out of order; the replay must use the sequence numbers.
    matched = {seq: authenticate(client, 12, seq, label) for seq, label in [(2, "bob"), (0, "amy"), (1, "amy")]}
    client.post("/authenticate/12", json={"features": EXAMPLE_FEATURES})  # no session: not replayed

    with engine.connect() as conn:
        events = repository.list_auth_events(conn)
        metrics = repository.current_metrics(conn)
    assert [(e["client_sequence"], e["swiper_label"]) for e in events] == [(0, "amy"), (1, "amy"), (2, "bob")]
    assert [bool(e["matched"]) for e in events] == [matched[0], matched[1], matched[2]]
    assert metrics["user_count"] == 1


def test_command_line_report(client, database_url, monkeypatch, capsys):
    register(client, 12)
    add_strokes(client, 12, ENROLL_MIN)
    for seq, label in enumerate(["amy"] * 4 + ["bob"] * 6):
        authenticate(client, 12, seq, label)
    monkeypatch.setenv("DATABASE_URL", database_url)

    assert replay.main(["--json", "--policy", "5,8", "--policy", "3,5"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["labelledSessions"] == 1 and report["events"] == 10
    assert [(p["k"], p["n"]) for p in report["policies"]] == [(5, 8), (3, 5)]
    assert report["model"]["user_count"] == 1

    assert replay.main([]) == 0
    text = capsys.readouterr().out
    assert "| 5 of 8 |" in text and "| 7 of 10 |" in text and "Model version" in text
