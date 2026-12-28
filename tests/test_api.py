from datetime import UTC, datetime, timedelta

START = datetime.now(UTC) - timedelta(hours=1)


def send(client, machine, values, start=START, metric="temp"):
    readings = [
        {
            "equipment_id": machine,
            "metric": metric,
            "value": value,
            "recorded_at": (start + timedelta(seconds=i)).isoformat(),
        }
        for i, value in enumerate(values)
    ]
    return client.post("/api/readings", json={"readings": readings})


def add_rule(client, machine, **changes):
    body = {"metric": "temp", "condition": "above", "threshold": 60, "consecutive": 3} | changes
    return client.post(f"/api/equipment/{machine}/rules", json=body)


def test_writes_need_the_api_key(client):
    body = {"name": "X", "kind": "x", "location": "x"}
    for key in ("", "wrong", "kéy"):
        headers = {"X-API-Key": key.encode()}
        assert client.post("/api/equipment", json=body, headers=headers).status_code == 401


def test_duplicate_names_conflict(client, machine):
    body = {"name": "Chiller 1", "kind": "chiller", "location": "Roof"}
    assert client.post("/api/equipment", json=body).status_code == 409


def test_alert_opens_once_then_resolves(client, machine):
    add_rule(client, machine)
    assert send(client, machine, [55, 61, 62, 63, 64]).json()["alerts_opened"] == 1
    [alert] = client.get("/api/alerts").json()
    assert alert["message"] == "temp is 63, above the limit of 60"

    later = START + timedelta(minutes=1)
    result = send(client, machine, [55, 55, 55], start=later).json()
    assert result == {"accepted": 3, "alerts_opened": 0, "alerts_resolved": 1}
    assert client.get("/api/alerts").json() == []
    assert len(client.get("/api/alerts?status=resolved").json()) == 1


def test_breaches_are_counted_across_requests(client, machine):
    add_rule(client, machine)
    opened = [
        send(client, machine, [65], start=START + timedelta(seconds=i)).json()["alerts_opened"]
        for i in range(3)
    ]
    assert opened == [0, 0, 1]


def test_one_batch_can_open_resolve_and_reopen(client, machine):
    add_rule(client, machine, consecutive=1)
    result = send(client, machine, [65, 50, 65]).json()
    assert (result["alerts_opened"], result["alerts_resolved"]) == (2, 1)


def test_late_readings_are_stored_but_do_not_alert(client, machine):
    add_rule(client, machine)
    send(client, machine, [55])
    late = send(client, machine, [99, 99, 99], start=START - timedelta(hours=1))
    assert late.json()["alerts_opened"] == 0
    stored = client.get(f"/api/equipment/{machine}/readings?metric=temp").json()
    assert [r["value"] for r in stored] == [99, 99, 99, 55]


def test_unknown_equipment_rejects_the_whole_batch(client, machine):
    body = {
        "readings": [
            {"equipment_id": machine, "metric": "temp", "value": 1},
            {"equipment_id": 999, "metric": "temp", "value": 1},
        ]
    }
    assert client.post("/api/readings", json=body).status_code == 404
    assert client.get(f"/api/equipment/{machine}/readings?metric=temp").json() == []


def test_invalid_input_is_rejected(client, machine):
    assert add_rule(client, machine, condition="anomaly", threshold=0).status_code == 422
    assert add_rule(client, machine, consecutive=0).status_code == 422
    assert send(client, machine, [1], metric="Bad Metric!").status_code == 422
    assert client.post("/api/readings", json={"readings": []}).status_code == 422


def test_summary(client, machine):
    send(client, machine, [10, 20, 30])
    assert client.get(f"/api/equipment/{machine}/summary").json() == [
        {"metric": "temp", "count": 3, "minimum": 10, "maximum": 30, "average": 20}
    ]


def test_deleting_equipment_removes_its_data(client, machine):
    add_rule(client, machine, consecutive=1)
    send(client, machine, [99])
    assert client.delete(f"/api/equipment/{machine}").status_code == 204
    assert client.get("/api/alerts?status=all").json() == []
    assert client.get(f"/api/equipment/{machine}/rules").status_code == 404


def test_dashboard_and_health(client):
    assert "Equipment Monitor" in client.get("/").text
    assert client.get("/health").json() == {"status": "ok"}
