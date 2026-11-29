from types import SimpleNamespace

from app.database.sample_seed import _upsert
from app.database.models import RoomType


class ExistingRecordSession:
    def __init__(self, existing):
        self.existing = existing

    def scalar(self, _statement):
        return self.existing


def test_seed_upsert_preserves_verified_official_values():
    record = SimpleNamespace(data_status="VERIFIED", name="Official Room Name")

    result = _upsert(
        ExistingRecordSession(record),
        model=RoomType,
        keys={"id": 1},
        values={"name": "Illustrative Room Name", "data_status": "SAMPLE"},
    )

    assert result is record
    assert record.name == "Official Room Name"
    assert record.data_status == "VERIFIED"


def test_seed_upsert_updates_an_existing_sample_in_place():
    record = SimpleNamespace(data_status="SAMPLE", name="Old illustrative name")

    result = _upsert(
        ExistingRecordSession(record),
        model=RoomType,
        keys={"id": 1},
        values={"name": "Updated illustrative name", "data_status": "SAMPLE"},
    )

    assert result is record
    assert record.name == "Updated illustrative name"
