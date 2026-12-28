import os
import tempfile

os.environ["HIKCOMMAND_DATA_DIR"] = tempfile.mkdtemp(prefix="hikcmd_test_")
os.environ["HIKCOMMAND_SECRET_KEY"] = "test-secret-key"

from fastapi.testclient import TestClient
from app.db import init_db
from app.main import app
from app.services.adm_cid import build_ack, sia_crc16
from app.services.rule_engine import RuleEngine
from app.models import Rule


def test_sia_crc16_and_ack():
    ack = build_ack("0001", "R0", "L0", "1234")
    assert ack.startswith(b"\n") and ack.endswith(b"\r")
    body = b'"ACK"0001R0L0#1234[]'
    expected = f"\n{sia_crc16(body):04X}{len(body):04X}".encode("ascii") + body + b"\r"
    assert ack == expected


def test_rule_engine_match_and_render():
    re_engine = RuleEngine()
    rule = Rule(
        name="Test",
        trigger_type="adm_cid.event",
        conditions_json='{"qcodes":["1130"]}',
        cooldown_sec=10.0,
        actions_json='[]',
    )
    ev = {"event_type": "adm_cid.event", "summary": "Intrusion", "payload": {"qcode": "1130", "zone_name": "Hallway"}}
    assert re_engine._matches(rule, ev) is True
    assert re_engine._render("Alert in {{zone_name}}", ev) == "Alert in Hallway"
    ev_other = {"event_type": "adm_cid.event", "summary": "Other", "payload": {"qcode": "3401"}}
    assert re_engine._matches(rule, ev_other) is False


def test_auth_and_api_key_flow():
    init_db()
    with TestClient(app) as client:
        r = client.get("/api/auth/me")
        assert r.status_code == 401

        r = client.post("/api/auth/login", json={"username": "admin", "password": "Ashleyejb15@"})
        assert r.status_code == 200
        assert r.json()["user"]["username"] == "admin"

        r = client.post("/api/keys", json={"name": "CI Key"})
        assert r.status_code == 200
        raw_key = r.json()["key"]
        assert raw_key.startswith("hikc_")

        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/auth/me", headers={"X-API-Key": raw_key}).status_code == 200
