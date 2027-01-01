from app.llm import LLMError
from conftest import PHOTOSYNTHESIS, SESSION_A, SESSION_B


def upload(client, headers, name="plants.txt", text=PHOTOSYNTHESIS):
    return client.post("/api/upload", headers=headers, files={"file": (name, text.encode(), "text/plain")})


def test_health(client):
    body = client.get("/api/health", headers=SESSION_A).json()
    assert body["status"] == "healthy"
    assert body["api_key_configured"] is True
    assert body["document_indexed"] is False


def test_session_header_required(client):
    assert client.get("/api/stats").status_code == 400
    assert client.get("/api/stats", headers={"X-Session-ID": "bad id!"}).status_code == 400


def test_upload_ask_flow(client):
    res = upload(client, SESSION_A)
    assert res.status_code == 200, res.text
    assert res.json()["filename"] == "plants.txt"
    assert client.get("/api/health", headers=SESSION_A).json()["document_indexed"] is True

    res = client.post("/api/ask", headers=SESSION_A, json={"question": "What is photosynthesis?"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["answer"].startswith("ANSWER")
    assert (body["mode"], body["notice"]) == ("ai", None)
    assert body["sources"][0]["source"] == "plants.txt"
    assert body["sources"][0]["text"].startswith("Photosynthesis")


def test_other_session_cannot_see_documents(client):
    upload(client, SESSION_A)
    assert client.get("/api/stats", headers=SESSION_B).json()["indexed"] is False
    res = client.post("/api/ask", headers=SESSION_B, json={"question": "photosynthesis?"})
    assert res.status_code == 400


def test_clear_documents(client):
    upload(client, SESSION_A)
    assert client.delete("/api/documents", headers=SESSION_A).json() == {"status": "cleared"}
    assert client.get("/api/stats", headers=SESSION_A).json()["indexed"] is False


def test_rejects_unsupported_type(client):
    assert upload(client, SESSION_A, name="data.csv").status_code == 415


def test_rejects_large_upload(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 100)
    assert upload(client, SESSION_A).status_code == 413


def test_rejects_empty_and_unreadable(client):
    assert upload(client, SESSION_A, text="").status_code == 400
    assert upload(client, SESSION_A, text="   \n ").status_code == 422


def test_question_validation(client):
    upload(client, SESSION_A)
    assert client.post("/api/ask", headers=SESSION_A, json={"question": ""}).status_code == 422
    assert client.post("/api/ask", headers=SESSION_A, json={"question": "x", "top_k": 50}).status_code == 422
    assert client.post("/api/ask", headers=SESSION_A, json={"question": "   "}).status_code == 422


def test_llm_errors_fall_back_to_quoted_passages(client, llm):
    upload(client, SESSION_A)
    llm.fail_with = LLMError("The AI service is busy (rate limit).", status_code=429)
    res = client.post("/api/ask", headers=SESSION_A, json={"question": "Which plants use sunlight and water?"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mode"] == "passages"
    assert body["notice"].startswith("The AI service is busy")
    assert "green plants use sunlight" in body["answer"]
    assert "(plants.txt)" in body["answer"]


def test_works_without_an_api_key(client, engine):
    engine.llm = None
    upload(client, SESSION_A)
    assert client.get("/api/health", headers=SESSION_A).json()["api_key_configured"] is False
    body = client.post("/api/ask", headers=SESSION_A, json={"question": "Which plants use sunlight?"}).json()
    assert body["mode"] == "passages"
    assert "switched off" in body["notice"]
    assert "sunlight" in body["answer"]


def test_configure_endpoint_removed(client):
    assert client.post("/api/configure", json={"api_key": "x"}).status_code in (404, 405)


def test_cors_allows_only_known_origins(client):
    ok = client.options(
        "/api/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(
        "/api/health",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers
