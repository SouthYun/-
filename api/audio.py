# server/api/audio.py
from fastapi import APIRouter, Request, Query, Depends
from services.sound_classifier import classify_pcm16
from pydantic import BaseModel, Field
import time
import numpy as np
from starlette.requests import ClientDisconnect
import asyncio
import math

# DB, 자동 미션 생성 관련 import
from sqlalchemy.orm import Session
from db.session import get_db
from services.mission_auto import create_mission_if_help

router = APIRouter()

# 기준 dBFS
LOUD_THRESHOLD_DBFS = -40.0


class AudioPayload(BaseModel):
    device: str = Field(..., example="esp32-A")
    rms: float = Field(..., example=0.012345)
    dbfs: float = Field(..., example=-42.3)


last_audio_state = {
    "device": None,
    "rms": 0.0,
    "dbfs": -120.0,
    "is_loud": False,
    "ts": 0.0,
}

# 업로드 동기화를 위한 전역 락 (동시 다발 업로드 시 순차 처리)
audio_lock = asyncio.Lock()


def is_finite_number(x) -> bool:
    try:
        v = float(x)
    except Exception:
        return False
    return math.isfinite(v)


def safe_float(x):
    """
    JSON 응답에서 NaN / inf 때문에 깨지지 않도록:
    - None 또는 NaN/inf면 None
    - 그 외 float 변환
    """
    if x is None:
        return None
    try:
        v = float(x)
    except Exception:
        return None
    if not math.isfinite(v):
        return None
    return v


@router.get("/")
async def audio_health():
    return {"status": "ok", "message": "audio endpoint alive"}


@router.post("/")
async def audio_ingest(p: AudioPayload):
    global last_audio_state

    is_loud = p.dbfs >= LOUD_THRESHOLD_DBFS
    now = time.time()

    last_audio_state = {
        "device": p.device,
        "rms": p.rms,
        "dbfs": p.dbfs,
        "is_loud": is_loud,
        "ts": now,
    }

    if is_loud:
        print(f"[AUDIO][LOUD] {p.device} dbfs={p.dbfs:.2f}")
    else:
        print(f"[AUDIO] {p.device} dbfs={p.dbfs:.2f}")

    return {
        "status": "ok",
        "is_loud": is_loud,
        "threshold_dbfs": LOUD_THRESHOLD_DBFS,
        "level": last_audio_state,
    }


@router.get("/state")
async def audio_state():
    return {"status": "ok", "level": last_audio_state, "threshold_dbfs": LOUD_THRESHOLD_DBFS}


@router.post("/test-mic")
async def test_mic(
    request: Request,
    node: str = Query(default="unknown"),
    true_label: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    - ESP32에서 PCM16 바디를 받아 모델에 넣어 분류
    - 동시에 여러 노드가 올 때:
      * body 읽기는 병렬
      * TFLite 추론은 audio_lock 으로 직렬
    - help / clap / noise 확률을 모두 로그/응답에 포함
    """

   
    # 1) body 읽기
    try:
        raw = await request.body()
    except ClientDisconnect:
        msg = f"[HTTP] client disconnected early (node={node})"
        print(msg)
        return {"error": "client_disconnected", "message": msg, "node": node}
    except asyncio.CancelledError:
        msg = f"[HTTP] read cancelled (node={node})"
        print(msg)
        return {"error": "read_cancelled", "message": msg, "node": node}
    except Exception as e:
        msg = f"[HTTP] body read failed (node={node}): {e}"
        print(msg)
        return {"error": "read_failed", "message": msg, "node": node}

    if not raw or len(raw) < 10:
        msg = f"[HTTP] empty/too-small payload (node={node}, len={len(raw) if raw else 0})"
        print(msg)
        return {"error": "empty_payload", "message": msg, "node": node, "len": len(raw) if raw else 0}

    # 2) PCM 변환
    try:
        pcm = np.frombuffer(raw, dtype=np.int16)
    except Exception as e:
        msg = f"[HTTP] PCM parse failed (node={node}): {e}"
        print(msg)
        return {"error": "parse_failed", "message": msg, "node": node}

    if pcm.size < 100:
        msg = f"[HTTP] PCM too short (node={node}, samples={pcm.size})"
        print(msg)
        return {"error": "pcm_too_short", "message": msg, "node": node, "samples": int(pcm.size)}

    # 3) TFLite 추론 (락)
    async with audio_lock:
        try:
            result = classify_pcm16(pcm)
        except Exception as e:
            msg = f"[AI] inference failed (node={node}): {e}"
            print(msg)
            return {"error": "inference_failed", "message": msg, "node": node}

    pred_label = result.get("pred_label")
    pred_score = result.get("pred_score")
    probs = result.get("probs", None)

    # 4) 결과 검증 
    skip_reason = None

    if probs is None:
        skip_reason = "no_probs"
        prob_help = prob_clap = prob_noise = None
    else:
        # list/np.array 모두 대응
        try:
            probs_list = list(probs)
        except Exception:
            probs_list = []

        if len(probs_list) < 3:
            skip_reason = f"probs_len_lt_3(len={len(probs_list)})"
            prob_help = prob_clap = prob_noise = None
        else:
            prob_help = probs_list[0]
            prob_clap = probs_list[1]
            prob_noise = probs_list[2]

            # NaN/inf 검출
            if not (is_finite_number(prob_help) and is_finite_number(prob_clap) and is_finite_number(prob_noise)):
                skip_reason = "probs_not_finite(NaN/inf)"
                # 응답은 JSON-safe로 내려가게 None 처리
                prob_help = prob_clap = prob_noise = None

    # 정답 비교
    correct = None
    if true_label is not None and pred_label is not None:
        correct = (pred_label == true_label)

    # 로그 
    ph = safe_float(prob_help)
    pc = safe_float(prob_clap)
    pn = safe_float(prob_noise)
    ps = safe_float(pred_score)

    print(
        f"[AI] node={node} -> {pred_label} "
        f"(p_help={ph}, p_clap={pc}, p_noise={pn}, true={true_label}, correct={correct}, skip_reason={skip_reason})"
    )

    # 5) 자동 미션 생성 (유효할 때만)
    mission = None
    if skip_reason is None:
        # 여기서는 prob_help가 반드시 finite
        try:
            mission = create_mission_if_help(
                db=db,
                sensor_id=node,
                prob_help=float(prob_help),
            )
        except Exception as e:
            print(f"[MISSION] auto mission create error (node={node}): {e}")
    else:
        print(f"[MISSION] skip auto mission (node={node}): {skip_reason}")

    # 6) JSON-safe 응답
    safe_probs = []
    if probs is not None:
        try:
            safe_probs = [safe_float(p) for p in list(probs)]
        except Exception:
            safe_probs = []

    return {
        "node": node,
        "pred_label": pred_label,
        "pred_score": ps,
        "probs": safe_probs,
        "prob_help": ph,
        "prob_clap": pc,
        "prob_noise": pn,
        "true_label": true_label,
        "correct": correct,
        "skip_reason": skip_reason,
        "auto_mission_id": mission.id if mission else None,
    }
