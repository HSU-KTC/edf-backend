import asyncio
import hashlib
from datetime import date, datetime
from io import BytesIO
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.datastructures import UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler

import main
from database import Base, EDFFile, User
from dev.backfill_recording_date import backfill_recording_dates


if not hasattr(SQLiteTypeCompiler, "visit_LONGTEXT"):
    SQLiteTypeCompiler.visit_LONGTEXT = SQLiteTypeCompiler.visit_TEXT


class FakeMinioClient:
    def __init__(self, objects=None):
        self.objects = objects or {}

    def upload_file(self, object_name, file_data, content_type="application/octet-stream"):
        self.objects[object_name] = file_data

    def upload_fileobj(self, object_name, fileobj, length, content_type="application/octet-stream"):
        self.objects[object_name] = fileobj.read()

    def delete_file(self, object_name):
        self.objects.pop(object_name, None)

    def download_file(self, object_name):
        if object_name not in self.objects:
            raise FileNotFoundError(object_name)
        return self.objects[object_name]


def _make_session():
    engine = create_engine("sqlite:///:memory:")
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def _make_user(db, user_id=1):
    user = User(
        id=user_id,
        email=f"user{user_id}@example.com",
        password_hash="hashed",
        name=f"user-{user_id}",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_upload_edf_saves_recording_date(monkeypatch):
    db = _make_session()
    user = _make_user(db)
    fake_minio = FakeMinioClient()

    monkeypatch.setattr(main, "validate_edf_path", lambda _: {"valid": True})
    monkeypatch.setattr(
        main,
        "extract_edf_metadata_from_path",
        lambda _: {
            "patient_id": "P001",
            "recording_date": date(2021, 3, 15),
            "recording_start_at": datetime(2021, 3, 15, 10, 5, 0),
            "start_time": "10:05:00",
            "duration": "120 seconds",
            "num_signals": 2,
            "signal_labels": "[]",
            "parse_warning": None,
        },
    )
    monkeypatch.setattr(main, "get_minio_client", lambda: fake_minio)

    upload = UploadFile(filename="sample.edf", file=BytesIO(b"fake-edf-data"))
    spooled = asyncio.run(main._spool_edf_upload(upload))
    try:
        result = asyncio.run(
            main.upload_only_edf_file(file=upload, spooled=spooled, current_user=user, db=db)
        )
    finally:
        spooled.cleanup()

    saved = db.query(EDFFile).filter(EDFFile.id == result.file_id).first()
    assert saved is not None
    assert saved.recording_date == date(2021, 3, 15)
    assert saved.recording_start_at == datetime(2021, 3, 15, 10, 5, 0)


def test_upload_edf_parsing_fail_saves_null(monkeypatch, caplog):
    db = _make_session()
    user = _make_user(db, user_id=2)
    fake_minio = FakeMinioClient()

    monkeypatch.setattr(main, "validate_edf_path", lambda _: {"valid": True})
    monkeypatch.setattr(
        main,
        "extract_edf_metadata_from_path",
        lambda _: {
            "patient_id": "Unknown",
            "recording_date": None,
            "recording_start_at": None,
            "start_time": None,
            "duration": "Unknown",
            "num_signals": 0,
            "signal_labels": "[]",
            "parse_warning": "failed to parse datetime",
        },
    )
    monkeypatch.setattr(main, "get_minio_client", lambda: fake_minio)

    upload = UploadFile(filename="broken.edf", file=BytesIO(b"broken"))
    spooled = asyncio.run(main._spool_edf_upload(upload))
    try:
        result = asyncio.run(
            main.upload_only_edf_file(file=upload, spooled=spooled, current_user=user, db=db)
        )
    finally:
        spooled.cleanup()

    saved = db.query(EDFFile).filter(EDFFile.id == result.file_id).first()
    assert saved is not None
    assert saved.recording_date is None
    assert saved.recording_start_at is None
    assert "파싱 경고" in caplog.text


def test_spool_edf_upload_sanitizes_header_and_hashes_original():
    header = bytearray(b" " * 256 + b" " * (256 * 2))
    header[0:1] = b"0"
    header[184:192] = b"768     "
    header[252:256] = b"2   "
    dim_start = 256 + 2 * 96
    header[dim_start:dim_start + 8] = "°".encode("cp949") + b"      "
    original = bytes(header) + b"\x01\x02data"

    spooled = asyncio.run(
        main._spool_edf_upload(UploadFile(filename="x.edf", file=BytesIO(original)))
    )
    try:
        saved = Path(spooled.path).read_bytes()
    finally:
        spooled.cleanup()

    assert saved[dim_start:dim_start + 8] == b"deg     "
    assert saved[768:] == original[768:]
    assert len(saved) == len(original) == spooled.size
    assert spooled.sha256 == hashlib.sha256(original).hexdigest()
    assert not Path(spooled.path).exists()


def test_files_response_includes_recording_date():
    db = _make_session()
    user = _make_user(db, user_id=3)

    db_file = EDFFile(
        filename="uuid_file.edf",
        original_filename="file.edf",
        file_size=100,
        minio_object_name="3/2026/01/01/u/file.edf",
        user_id=user.id,
        patient_id="P002",
        recording_date=date(2021, 3, 15),
        recording_start_at=datetime(2021, 3, 15, 9, 0, 0),
        start_time="09:00:00",
        duration="60 seconds",
        num_signals=1,
        signal_labels="[]",
    )
    db.add(db_file)
    db.commit()

    response = main.get_file_list(skip=0, limit=10, current_user=user, db=db)
    assert response.total == 1
    payload = response.model_dump(mode="json")

    assert payload["files"][0]["recording_date"] == "2021-03-15"
    assert payload["files"][0]["recording_start_at"].startswith("2021-03-15T09:00:00")


def test_backfill_counts_success_and_failures():
    db = _make_session()
    user = _make_user(db, user_id=4)

    has_value = EDFFile(
        filename="a.edf",
        original_filename="a.edf",
        file_size=10,
        minio_object_name="obj/a",
        user_id=user.id,
        recording_date=date(2020, 1, 1),
    )
    updatable = EDFFile(
        filename="b.edf",
        original_filename="b.edf",
        file_size=10,
        minio_object_name="obj/b",
        user_id=user.id,
        recording_date=None,
    )
    parse_fail = EDFFile(
        filename="c.edf",
        original_filename="c.edf",
        file_size=10,
        minio_object_name="obj/c",
        user_id=user.id,
        recording_date=None,
    )
    missing = EDFFile(
        filename="d.edf",
        original_filename="d.edf",
        file_size=10,
        minio_object_name="obj/d",
        user_id=user.id,
        recording_date=None,
    )
    db.add_all([has_value, updatable, parse_fail, missing])
    db.commit()

    fake_minio = FakeMinioClient(
        objects={
            "obj/b": b"ok",
            "obj/c": b"bad",
        }
    )

    def fake_extractor(content):
        if content == b"ok":
            return {
                "recording_date": date(2022, 5, 9),
                "recording_start_at": datetime(2022, 5, 9, 7, 30, 0),
                "parse_warning": None,
            }
        return {
            "recording_date": None,
            "recording_start_at": None,
            "parse_warning": "parse failed",
        }

    stats = backfill_recording_dates(
        db=db,
        minio_client=fake_minio,
        metadata_extractor=fake_extractor,
        batch_size=2,
    )

    assert stats == {
        "scanned": 4,
        "skipped_has_value": 1,
        "updated": 1,
        "missing_file": 1,
        "parse_failed": 1,
        "errors": 0,
    }

    refreshed = db.query(EDFFile).filter(EDFFile.minio_object_name == "obj/b").first()
    assert refreshed.recording_date == date(2022, 5, 9)
