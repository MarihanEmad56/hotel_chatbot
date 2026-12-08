import asyncio
from types import SimpleNamespace

from app.database.models import HotelProperty
from app.services import chat_service, hotel_service


def test_hotel_list_reply_includes_every_retrieved_record_without_llm(monkeypatch):
    hotels = [
        SimpleNamespace(
            id=1, name="Rixos Alpha", data_status="VERIFIED",
            city=SimpleNamespace(name="Alexandria", name_en="Alexandria"),
        ),
        SimpleNamespace(
            id=2, name="Rixos Beta", data_status="VERIFIED",
            city=SimpleNamespace(name="Hurghada", name_en="Hurghada"),
        ),
    ]
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda **kwargs: None)
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **kwargs: hotels)
    monkeypatch.setattr(
        chat_service,
        "try_generate_grounded_reply",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("list must not be rewritten by the model")),
    )

    answer = asyncio.run(chat_service.generate_hotel_list_reply(object(), "English", "Rixos branches"))
    assert answer.count("Rixos Alpha") == 1
    assert answer.count("Rixos Beta") == 1
    assert "Alexandria" in answer and "Hurghada" in answer
    assert "Rixos Gamma" not in answer


def test_empty_hotel_list_does_not_claim_records_exist(monkeypatch):
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda **kwargs: None)
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **kwargs: [])
    answer = asyncio.run(chat_service.generate_hotel_list_reply(object(), "Arabic", "\u0625\u064a\u0647 \u0627\u0644\u0641\u0631\u0648\u0639\u061f"))
    assert answer == "\u0642\u0627\u0626\u0645\u0629 \u0641\u0646\u0627\u062f\u0642 \u0631\u064a\u0643\u0633\u0648\u0633 \u063a\u064a\u0631 \u0645\u062a\u0627\u062d\u0629 \u062d\u0627\u0644\u064a\u064b\u0627."
    assert "\u0645\u0633\u062c\u0644\u0629" not in answer
    assert "\u0641\u0631\u0639" not in answer


def test_brand_hotel_reply_returns_generated_branch_choices(monkeypatch):
    hotels = [
        SimpleNamespace(
            id=1, name="Rixos Alpha", data_status="VERIFIED",
            city=SimpleNamespace(name="Alexandria", name_en="Alexandria"),
        ),
        SimpleNamespace(
            id=2, name="Rixos Beta", data_status="VERIFIED",
            city=SimpleNamespace(name="Hurghada", name_en="Hurghada"),
        ),
    ]
    monkeypatch.setattr(chat_service, "get_hotels_for_brand", lambda **kwargs: hotels)

    answer = asyncio.run(chat_service.generate_brand_hotels_reply(
        db=object(),
        brand_name="Rixos",
        language="English",
        message="Where are your branches?",
    ))

    assert answer == chat_service.generate_branch_choices_reply(hotels, "English")


def test_active_hotel_retrieval_is_database_filtered():
    class Result:
        def unique(self):
            return self

        def all(self):
            return []

    class DB:
        statement = None

        def scalars(self, statement):
            self.statement = statement
            return Result()

    db = DB()
    hotel_service.get_all_hotels(db)
    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "hotel_properties.is_active IS true" in sql
    assert HotelProperty.__tablename__ in sql


def test_branch_reply_contains_all_active_postgresql_hotels(db):
    hotels = hotel_service.get_all_hotels(db)
    answer = asyncio.run(
        chat_service.generate_hotel_list_reply(db, "English", "Rixos branches in Egypt")
    )
    if not hotels:
        assert "not currently available" in answer
        return
    listed_names = [line[2:].split(" — ", 1)[0] for line in answer.splitlines() if line.startswith("- ")]
    assert listed_names == [hotel.name for hotel in hotels]
    assert "Rixos Imaginary" not in answer
