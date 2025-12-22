# server/api/tdoa_eval.py
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from db.session import get_db
from models.tdoa_eval import TdoaEval

router = APIRouter()

@router.get("/latest")
def get_latest_eval(db: Session = Depends(get_db)):
    row = db.query(TdoaEval).order_by(TdoaEval.id.desc()).first()
    if not row:
        return {"message": "no eval data"}
    return row.as_dict()

@router.get("/ping")
def tdoa_eval_ping():
    return {"status": "ok", "msg": "tdoa_eval api alive"}
