"""Load the centralized hotel data into the existing database.

Run with::

    python -m app.database.load_all_hotel_data

The order creates reference records and hotels first, then loads hotel profiles,
facilities, airport and meal-plan details, and finally detailed meal services and
transfers. Existing VERIFIED records are left untouched by the loaders.
"""

from app.database.seed import seed_database
from app.database.sample_seed import seed_sample_database
from app.database.sample_seed_extended import seed_extended_data
from app.database.sample_seed_meals_transfers import seed_meals_and_transfers
from app.database.load_hotel_data import main as load_central_hotel_details


def load_all_hotel_data() -> None:
    seed_database()
    print("Sample hotel data:", seed_sample_database())
    print("Extended hotel data:", seed_extended_data())
    print("Meal and transfer details:", seed_meals_and_transfers())
    load_central_hotel_details()


if __name__ == "__main__":
    load_all_hotel_data()
