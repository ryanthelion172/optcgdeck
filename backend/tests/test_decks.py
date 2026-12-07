"""Deck endpoints, run against a real Postgres (see the `database` fixture)."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

KEY_A = "a" * 40
KEY_B = "b" * 40


@pytest.fixture
def client(database):
    from app.main import app

    return TestClient(app)


def put(client, deck_id, body, key=KEY_A):
    return client.put(f"/api/decks/{deck_id}", json=body, headers={"X-Owner-Key": key})


def test_save_load_update_delete(client):
    deck_id = str(uuid.uuid4())
    body = {"name": "Zoro", "leaderId": "OP01-001", "cards": {"OP01-016": 4, "OP01-013": 2}}
    saved = put(client, deck_id, body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["cards"] == {"OP01-013": 2, "OP01-016": 4}

    body["cards"] = {"OP01-016": 3}
    body["name"] = "Zoro v2"
    assert put(client, deck_id, body).json()["cards"] == {"OP01-016": 3}

    listed = client.get("/api/decks", headers={"X-Owner-Key": KEY_A}).json()
    mine = [d for d in listed if d["id"] == deck_id]
    assert mine and mine[0]["name"] == "Zoro v2"

    assert client.delete(f"/api/decks/{deck_id}", headers={"X-Owner-Key": KEY_A}).status_code == 204
    assert all(d["id"] != deck_id for d in client.get("/api/decks", headers={"X-Owner-Key": KEY_A}).json())


def test_other_owners_cannot_see_or_change_a_deck(client):
    deck_id = str(uuid.uuid4())
    put(client, deck_id, {"name": "Mine", "cards": {}})
    assert all(d["id"] != deck_id for d in client.get("/api/decks", headers={"X-Owner-Key": KEY_B}).json())
    assert put(client, deck_id, {"name": "Stolen", "cards": {}}, key=KEY_B).status_code == 404
    assert client.delete(f"/api/decks/{deck_id}", headers={"X-Owner-Key": KEY_B}).status_code == 404


def test_only_the_key_hash_is_stored(client):
    from sqlalchemy import text

    from app.db import get_engine

    put(client, str(uuid.uuid4()), {"name": "Hash check", "cards": {}})
    with get_engine().connect() as conn:
        stored = conn.execute(text("select owner_hash from folders where owner_id is null")).scalars().all()
    assert KEY_A not in stored
    assert all(len(h) == 64 for h in stored)


def test_rejects_unknown_cards_and_missing_key(client):
    assert put(client, str(uuid.uuid4()), {"name": "x", "cards": {"ZZ99-999": 1}}).status_code == 422
    assert client.get("/api/decks").status_code == 422
    assert client.get("/api/decks", headers={"X-Owner-Key": "short"}).status_code == 422


def test_simultaneous_first_saves_of_one_deck(client):
    deck_id = str(uuid.uuid4())
    bodies = [{"name": f"v{i}", "cards": {"OP01-016": (i % 4) + 1}} for i in range(8)]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda b: put(client, deck_id, b).status_code, bodies))
    assert codes == [200] * 8
    decks = [d for d in client.get("/api/decks", headers={"X-Owner-Key": KEY_A}).json() if d["id"] == deck_id]
    assert len(decks) == 1


def folder_of(deck_id):
    from sqlalchemy import text

    from app.db import get_engine

    with get_engine().connect() as conn:
        return conn.execute(
            text("select f.id, f.name, f.parent_id from decks d join folders f on f.id = d.folder_id where d.id = :d"),
            {"d": deck_id},
        ).one()


def main_of(key=KEY_A):
    import hashlib

    from app.db import session_factory
    from app.decks import main_folder_id

    with session_factory()() as db:
        folder_id = main_folder_id(hashlib.sha256(key.encode()).hexdigest(), db)
        db.commit()
        return folder_id


def add_folder(name, parent_id=None, key=KEY_A):
    """A folder inside `parent_id`, or inside the owner's Main folder."""
    import hashlib

    from sqlalchemy import text

    from app.db import get_engine

    parent_id = parent_id or main_of(key)
    with get_engine().begin() as conn:
        return conn.execute(
            text(
                "insert into folders (id, owner_hash, parent_id, name) "
                "values (gen_random_uuid(), :h, :p, :n) returning id"
            ),
            {"h": hashlib.sha256(key.encode()).hexdigest(), "p": parent_id, "n": name},
        ).scalar_one()


def test_new_decks_go_in_the_owners_main_folder(client):
    a, b, other = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    put(client, a, {"name": "One", "cards": {}})
    saved = put(client, b, {"name": "Two", "cards": {}}).json()
    put(client, other, {"name": "Theirs", "cards": {}}, key=KEY_B)
    fa, fb, fo = folder_of(a), folder_of(b), folder_of(other)
    assert fa.name == "Main" and fa.parent_id is None
    assert fa.id == fb.id == uuid.UUID(saved["folderId"])
    assert fo.name == "Main" and fo.id != fa.id


def test_decks_can_go_in_subfolders(client):
    from sqlalchemy.exc import IntegrityError

    top = add_folder(f"Tournaments {uuid.uuid4()}")
    sub = add_folder("Regionals", parent_id=top)
    deck_id = str(uuid.uuid4())
    assert put(client, deck_id, {"name": "Sub", "cards": {}, "folderId": str(sub)}).status_code == 200
    assert folder_of(deck_id).id == sub
    # Saving without a folder leaves it where it is.
    put(client, deck_id, {"name": "Sub v2", "cards": {}})
    assert folder_of(deck_id).id == sub
    # Same name twice in one place is refused.
    with pytest.raises(IntegrityError):
        add_folder("Regionals", parent_id=top)
    # Another owner's folder can't be used.
    theirs = add_folder("Theirs", key=KEY_B)
    assert put(client, str(uuid.uuid4()), {"name": "x", "cards": {}, "folderId": str(theirs)}).status_code == 422


def test_main_is_the_only_top_level_folder(client):
    import hashlib

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.db import get_engine

    main_of()  # make sure KEY_A has its Main
    for name in ["Main", "Other"]:
        with pytest.raises(IntegrityError), get_engine().begin() as conn:
            conn.execute(
                text("insert into folders (id, owner_hash, name) values (gen_random_uuid(), :h, :n)"),
                {"h": hashlib.sha256(KEY_A.encode()).hexdigest(), "n": name},
            )


def test_deleting_a_folder_deletes_everything_inside(client):
    from sqlalchemy import text

    from app.db import get_engine

    top = add_folder(f"Old {uuid.uuid4()}")
    inner = add_folder("Inner", parent_id=top)
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    put(client, a, {"name": "In top", "cards": {"OP01-016": 2}, "folderId": str(top)})
    put(client, b, {"name": "In inner", "cards": {}, "folderId": str(inner)})
    with get_engine().begin() as conn:
        conn.execute(text("delete from folders where id = :f"), {"f": top})
        assert conn.execute(text("select count(*) from folders where id in (:t, :i)"), {"t": top, "i": inner}).scalar() == 0
        assert conn.execute(text("select count(*) from decks where id in (:a, :b)"), {"a": a, "b": b}).scalar() == 0
        assert conn.execute(text("select count(*) from deck_cards where deck_id = :a"), {"a": a}).scalar() == 0


def test_deleting_a_user_removes_their_folders_and_decks(database):
    from sqlalchemy import text

    from app.db import get_engine

    with get_engine().begin() as conn:
        user = conn.execute(
            text("insert into users (id, email) values (gen_random_uuid(), :e) returning id"), {"e": f"{uuid.uuid4()}@x"}
        ).scalar_one()
        top = conn.execute(
            text("insert into folders (id, owner_id, name) values (gen_random_uuid(), :u, 'Main') returning id"),
            {"u": user},
        ).scalar_one()
        sub = conn.execute(
            text("insert into folders (id, owner_id, parent_id, name) values (gen_random_uuid(), :u, :p, 'Sub') returning id"),
            {"u": user, "p": top},
        ).scalar_one()
        deck = conn.execute(
            text("insert into decks (id, name, folder_id) values (gen_random_uuid(), 'D', :f) returning id"), {"f": sub}
        ).scalar_one()
    with get_engine().begin() as conn:
        conn.execute(text("delete from users where id = :u"), {"u": user})
        assert conn.execute(text("select count(*) from folders where owner_id = :u"), {"u": user}).scalar() == 0
        assert conn.execute(text("select count(*) from decks where id = :d"), {"d": deck}).scalar() == 0


def test_migration_moves_existing_decks_into_main(database):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db import get_engine

    cfg = Config(str(Path(__file__).parent.parent / "alembic.ini"))
    command.downgrade(cfg, "0004_card_names")
    try:
        with get_engine().begin() as conn:
            for h, n in [("1" * 64, "A1"), ("1" * 64, "A2"), ("2" * 64, "B1")]:
                conn.execute(
                    text("insert into decks (id, owner_hash, name) values (gen_random_uuid(), :h, :n)"), {"h": h, "n": n}
                )
    finally:
        command.upgrade(cfg, "head")
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "select d.name, f.owner_hash, f.name, f.parent_id from decks d "
                "join folders f on f.id = d.folder_id where f.owner_hash in (:a, :b) order by d.name"
            ),
            {"a": "1" * 64, "b": "2" * 64},
        ).all()
        folders = conn.execute(
            text("select owner_hash from folders where owner_hash in (:a, :b)"), {"a": "1" * 64, "b": "2" * 64}
        ).scalars().all()
    assert [(r[0], r[1]) for r in rows] == [("A1", "1" * 64), ("A2", "1" * 64), ("B1", "2" * 64)]
    assert all(r[2] == "Main" and r[3] is None for r in rows)
    assert sorted(folders) == ["1" * 64, "2" * 64]
