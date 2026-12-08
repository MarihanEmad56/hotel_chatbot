from app.database.models import HotelMealPlan, MealPlanType
from app.database.sample_seed_extended import _seed_standard_meal_plan_types
from app.api.reference_data import list_meal_plan_types
from app.services.chat_service import is_standard_meal_plan_catalog_request
from app.services.hotel_operations_service import format_standard_meal_plan_types, get_hotel_meal_plans


class MemorySession:
    def __init__(self):
        self.rows = {}

    def scalar(self, statement):
        code = statement.compile().params.get("code_1")
        return self.rows.get(code)

    def add(self, row):
        self.rows[row.code] = row

    def flush(self):
        pass


def test_standard_meal_plan_seed_is_idempotent_and_bilingual():
    db = MemorySession()

    assert _seed_standard_meal_plan_types(db) == 8
    assert _seed_standard_meal_plan_types(db) == 0
    assert len(db.rows) == 8
    assert all(row.name and row.name_ar and row.description and row.description_ar for row in db.rows.values())
    assert all(not row.included_drinks for row in db.rows.values())
    assert db.rows["UAI"].name == "Ultra All Inclusive"


def test_catalog_copy_does_not_claim_hotel_availability():
    reply = format_standard_meal_plan_types([{
        "code": "UAI", "name": "Ultra All Inclusive", "name_ar": "شامل كليًا ألترا",
        "description": "Hotel-specific inclusions.", "description_ar": "تفاصيل الفندق.",
    }], "English")

    assert "availability varies by hotel" in reply
    assert "UAI" in reply


def test_hotel_availability_query_requires_verified_rows():
    class CapturingSession:
        statement = None

        def scalars(self, statement):
            self.statement = statement
            return self

        def all(self):
            return []

    db = CapturingSession()
    assert get_hotel_meal_plans(db, 123) == []
    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "hotel_meal_plans.data_status = 'VERIFIED'" in sql


def test_meal_plan_catalog_api_and_request_routing(db):
    result = list_meal_plan_types(db)
    assert result["total_meal_plan_types"] == 8
    assert {plan["code"] for plan in result["meal_plan_types"]} == {
        "RO", "BB", "HB", "FB", "AI", "UAI", "SAI", "PAI",
    }
    assert is_standard_meal_plan_catalog_request("What are the meal plan types?")
    assert is_standard_meal_plan_catalog_request("ايه انواع الوجبات عندكم؟")
    assert not is_standard_meal_plan_catalog_request("Is Ultra All Inclusive available at Radamis?")
