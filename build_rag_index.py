# run from the project root:  python -m scripts.build_rag_index   (or python build_rag_index.py)
from app.database.session import SessionLocal
from app.services.rag_service import build_index

db = SessionLocal()
try:
    print("chunks indexed:", build_index(db))
finally:
    db.close()
