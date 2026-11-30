import pytest
from fastapi.testclient import TestClient

from src.api import app, reset_state


@pytest.fixture(autouse=True)
def _reset():
    reset_state()
    yield
    reset_state()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def notes_dir(tmp_path):
    (tmp_path / "kickoff.md").write_text(
        "# Meeting: Quote portal kickoff\n"
        "Date: 2026-09-01\n"
        "Attendees: Priya Nair, Rahul Mehta, Sam Okafor\n\n"
        "## Action items\n"
        "- [ ] Priya to send the revised quote to Acme by Friday\n"
        "- [ ] Rahul to set up the staging environment\n",
        encoding="utf-8",
    )
    (tmp_path / "weekly.md").write_text(
        "# Meeting: Quote portal weekly\n"
        "Date: 2026-09-15\n"
        "Attendees: Priya Nair, Rahul Mehta, Sam Okafor\n\n"
        "## Action items\n"
        "- [x] Priya to send the revised quote to Acme\n"
        "- [ ] Sam to confirm cloud budget with finance by Friday\n",
        encoding="utf-8",
    )
    (tmp_path / "empty.md").write_text("", encoding="utf-8")
    return tmp_path


def test_ingest_endpoint_returns_per_file_results_and_counts(client, notes_dir):
    response = client.post("/notes/ingest", json={"source_dir": str(notes_dir)})

    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["parsed"] == 2
    assert body["counts"]["empty"] == 1
    assert len(body["results"]) == 3


def test_get_note_returns_note_detail(client, notes_dir):
    ingest_body = client.post("/notes/ingest", json={"source_dir": str(notes_dir)}).json()
    parsed_result = next(r for r in ingest_body["results"] if r["ingestion_status"] == "parsed")

    response = client.get(f"/notes/{parsed_result['note_id']}")

    assert response.status_code == 200
    assert response.json()["metadata_complete"] is True


def test_list_action_items_supports_owner_status_overdue_filters(client, notes_dir):
    client.post("/notes/ingest", json={"source_dir": str(notes_dir)})

    done_items = client.get("/action-items", params={"status": "done"}).json()["items"]
    assert len(done_items) == 1
    assert done_items[0]["status"] == "done"

    open_items = client.get("/action-items", params={"status": "open"}).json()["items"]
    assert all(item["status"] == "open" for item in open_items)

    rahul_items = client.get("/action-items", params={"owner": "Rahul Mehta"}).json()["items"]
    assert len(rahul_items) == 1


def test_get_action_item_detail_returns_full_history(client, notes_dir):
    client.post("/notes/ingest", json={"source_dir": str(notes_dir)})
    items = client.get("/action-items", params={"status": "done"}).json()["items"]
    thread_id = items[0]["thread_id"]

    response = client.get(f"/action-items/{thread_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["history_count"] == 2
    assert len(body["history"]) == 2


def test_patch_action_item_updates_status(client, notes_dir):
    client.post("/notes/ingest", json={"source_dir": str(notes_dir)})
    open_items = client.get("/action-items", params={"owner": "Sam Okafor"}).json()["items"]
    thread_id = open_items[0]["thread_id"]

    response = client.patch(f"/action-items/{thread_id}", json={"status": "done"})

    assert response.status_code == 200
    assert response.json()["status"] == "done"
    assert client.get(f"/action-items/{thread_id}").json()["status"] == "done"


def test_review_queue_list_and_resolve_end_to_end(client, tmp_path):
    (tmp_path / "offsite.md").write_text(
        "# Meeting: Q4 offsite\n"
        "Date: 2026-09-30\n"
        "Attendees: Priya Nair, Priya Shah, Rahul Mehta\n\n"
        "- [ ] Priya to own the hiring plan for the two QA roles\n",
        encoding="utf-8",
    )
    client.post("/notes/ingest", json={"source_dir": str(tmp_path)})

    queue = client.get("/review-queue").json()["entries"]
    assert len(queue) == 1
    entry_id = queue[0]["id"]
    assert queue[0]["reason"] == "ambiguous_owner"

    resolve_response = client.post(
        f"/review-queue/{entry_id}/resolve",
        json={"resolution": "confirm_owner", "person_id": "Priya Nair"},
    )

    assert resolve_response.status_code == 200
    assert client.get("/review-queue").json()["entries"] == []
