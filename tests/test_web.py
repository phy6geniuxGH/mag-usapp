from fastapi.testclient import TestClient  # TTS_BACKEND=none comes from the conftest autouse fixture

from voicebot.web.server import app


def test_text_turn_keeps_session_and_redacts():
    c = TestClient(app)
    r = c.post("/api/text", data={"text": "pakiblock yung card ko 4111 1111 1111 1111"}).json()
    assert "4111" not in r["user_redacted"] and "?" in r["reply"]
    r2 = c.post("/api/text", data={"text": "opo", "session": r["session"]}).json()
    assert r2["session"] == r["session"] and "block" in r2["reply"].lower()
    assert c.get("/").status_code == 200
