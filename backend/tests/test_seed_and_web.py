"""The staff command (app.seed) and the one-service website (app.web) used by the Hugging Face deployment."""
import os
import uuid
from datetime import date

os.environ.setdefault("IRIS_DATABASE_URL", "sqlite://")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import seed
from app.db import Base
from app.models import DoctorProfile, User
from app.web import ACCESS_COOKIE, add_access_gate, serve_website


@pytest.fixture()
def factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    f = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(seed, "SessionLocal", f)
    with f() as s:
        s.add(User(id=uuid.uuid4(), email="staff@example.com", full_name="Test Staff", date_of_birth=date(1990, 1, 1)))
        s.commit()
    return f


def role(f):
    with f() as s:
        return s.scalar(select(User).where(User.email == "staff@example.com")).role


def test_promote_doctor_and_demote(factory):
    assert seed.main(["promote", "Staff@Example.com"]) == "staff@example.com is now a reviewer."
    assert seed.main(["doctor", "staff@example.com", "Psychiatry", "REG-1", "English, Hindi"]).endswith("a doctor.")
    with factory() as s:
        p = s.scalar(select(DoctorProfile))
        assert (p.specialty, p.registration_number, p.languages) == ("Psychiatry", "REG-1", ["English", "Hindi"])
        p.on_duty = True
        s.commit()
    assert seed.main(["demote", "staff@example.com"]).endswith("a user.") and role(factory) == "user"
    with factory() as s:
        assert s.scalar(select(DoctorProfile)).on_duty is False        # a former doctor is never offered cases


@pytest.mark.parametrize("argv", [[], ["promote"], ["doctor", "staff@example.com"], ["doctor", "staff@example.com", "", "REG"],
                                  ["boss", "staff@example.com"], ["promote", "nobody@example.com"]])
def test_bad_commands_change_nothing(factory, argv):
    with pytest.raises(SystemExit):
        seed.main(argv)
    assert role(factory) == "user"


def test_website_and_access_gate(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("js")
    (tmp_path / "index.html").write_text("<html>app</html>")
    app = FastAPI()

    @app.get("/api/data")
    def data():
        return {"ok": True}

    token = add_access_gate(app, "pw-123", secure=False)
    serve_website(app, str(tmp_path))
    c = TestClient(app)
    assert c.get("/").text == "<html>app</html>" and c.get("/assets/app.js").text == "js"   # public pages and files
    assert c.get("/api/data").status_code == 401 and c.get("/chat").status_code == 401       # the rest needs the password
    assert c.post("/__access", data={"password": "wrong", "next": "/chat"}).status_code == 401
    ok = c.post("/__access", data={"password": "pw-123", "next": "//evil.example"}, follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/" and c.cookies.get(ACCESS_COOKIE) == token
    assert c.get("/api/data").json() == {"ok": True} and c.get("/chat").text == "<html>app</html>"   # SPA route
    assert c.get("/api/missing").status_code == 404
