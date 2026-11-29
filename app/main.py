
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.hotels import router as hotels_router
from app.api.rooms import router as rooms_router
from app.api.room_search import router as room_search_router
from app.api.pricing import router as pricing_router
from app.api.reference_data import router as reference_data_router
from app.api.promotions import router as promotions_router
from app.api.chat import router as chat_router


app = FastAPI(
    title="Hotel Reservation & Customer Support API",
    description=(
        "API for hotel information, room catalog, base pricing, reference data, promotions, "
        "and customer support chat."
    ),
    version="1.0.0",
)

WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


app.include_router(hotels_router)
app.include_router(rooms_router)
app.include_router(room_search_router)
app.include_router(pricing_router)
app.include_router(reference_data_router)
app.include_router(promotions_router)
app.include_router(chat_router)


@app.get("/")
def root():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
    }
