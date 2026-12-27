"""Exercise the persisted review workflow in an isolated SQLite database."""

import time
from fastapi.testclient import TestClient
from backend import main, example


def test_project_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB", tmp_path / "projects.db")
    monkeypatch.setattr(main, "ASSETS", tmp_path)
    with TestClient(main.app) as client:
        seed = client.get("/api/projects").json()[0]["id"]

        def ready(pid):
            for _ in range(1200):
                project = client.get("/api/projects/" + pid).json()
                if not project["job"]["active"]:
                    assert not project["job"].get("error"), project["job"]
                    return project
                time.sleep(0.05)
            raise AssertionError("Batch timeout")

        ready(seed)
        ref = (example.ROOT / "alpine-lake.jpg").read_bytes()
        photos = (example.ROOT / "loose.jpg").read_bytes()
        r = client.post(
            "/api/projects",
            data=dict(name="Review", count=220, width=68, height=48),
            files={"file": ("ref.jpg", ref)},
        )
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        path = "/api/projects/" + pid
        p = client.get(path).json()
        assert client.put(path + "/corners", json={"points": p["corners"]}).is_success
        assert (
            client.post(
                path + "/photos", files={"file": ("photo.jpg", photos)}
            ).status_code
            == 202
        )
        p = ready(pid)
        assert p["photos"] and not p["pieces"]
        assert client.post(path + "/source/segment", data={"method": "opencv"}).status_code == 202
        p = ready(pid)
        assert p["photos"][0]["pending_match"] and p["pieces"]
        assert all(not piece["candidates"] for piece in p["pieces"])
        assert client.post(path + "/source/match").status_code == 202
        p = ready(pid)
        q = p["pieces"][0]
        c = q["candidates"][0]
        piece_path = path + "/pieces/" + str(q["id"])
        assert client.patch(
            piece_path, json=dict(action="confirm", index=0, x=c["x"] + 1, angle=30)
        ).is_success
        saved = main.get(pid)["pieces"][0]
        assert saved["status"] == "confirmed" and saved["candidates"][0]["angle"] == 30

        eligible = [piece for piece in main.get(pid)["pieces"]
                    if piece["status"] != "confirmed" and piece["candidates"]]
        checked = []

        def validate(image, reference, candidate):
            checked.append(candidate.copy())
            if len(checked) == 1:
                raise main.muse.MuseVerdictError("No usable verdict.")
            return {"status": "invalid", "reason": "Different artwork."}

        monkeypatch.setattr(main.muse, "validate", validate)
        assert len(eligible) >= 2
        assert client.post(path + "/validate").json() == {"total": len(eligible)}
        validated = ready(pid)
        assert validated["job"]["done"] == len(eligible)
        assert checked == [piece["candidates"][0] for piece in eligible]
        by_id = {piece["id"]: piece for piece in validated["pieces"]}
        assert "validation" not in by_id[q["id"]]["candidates"][0]
        assert by_id[eligible[0]["id"]]["candidates"][0]["validation"]["status"] == "uncertain"
        for piece in eligible[1:]:
            candidates = by_id[piece["id"]]["candidates"]
            assert candidates[0]["validation"]["status"] == "invalid"
            assert all("validation" not in candidate for candidate in candidates[1:])
            assert client.patch(
                path + "/pieces/" + str(piece["id"]), json=dict(action="confirm", index=0)
            ).status_code == 409

        assert client.patch(piece_path, json=dict(action="reject", index=0)).is_success
        assert len(main.get(pid)["pieces"][0]["candidates"]) == len(q["candidates"]) - 1
        assert client.post(
            path + "/board", files={"file": ("board.jpg", ref)}
        ).is_success
        assert client.get(path).json()["filled"]
        assert (
            client.put(path + "/corners", json=dict(points=p["corners"])).status_code
            == 409
        )
        assert (
            client.post(
                path + "/photos", files={"file": ("bad.jpg", b"bad")}
            ).status_code
            == 422
        )

        before = main.get(pid)
        assert client.post(path + "/reference", files={"file": ("reference.jpg", ref)}).status_code == 409
        assert main.get(pid) == before
        old_source = before["photos"][0]["image"]
        assert client.get(old_source).headers["cache-control"] == "no-store"
        assert client.post(path + "/photos", files={"file": ("next.jpg", photos)}).status_code == 202
        replacement = ready(pid)
        assert len(replacement["photos"]) == 1
        assert not replacement["pieces"]
        assert client.get(old_source).status_code == 404
        with main.connect() as db:
            stored = db.execute("SELECT doc FROM projects WHERE id=?", (pid,)).fetchone()[0]
        assert "/source-images/" not in stored
