from pathlib import Path
from functools import lru_cache
from typing import Dict, Any

import numpy as np
import tensorflow as tf

# 🔹 Teachable Machine 에서 정의한 클래스 순서 그대로 맞추기
#   0: 구해줘, 1: 박수소리, 2: 배경 소음
LABELS = ["구해줘", "박수소리", "배경 소음"]


@lru_cache(maxsize=1)
def get_interpreter() -> tf.lite.Interpreter:
    """
    TFLite Interpreter를 1번만 로드해서 재사용.
    """
    model_path = Path(__file__).resolve().parent.parent / "soundclassifier_with_metadata.tflite"
    print(f"[TFLITE] loading model from: {model_path}")
    interpreter = tf.lite.Interpreter(model_path=str(model_path))
    interpreter.allocate_tensors()

    input_details = interpreter.get_input_details()
    output_details = interpreter.get_output_details()
    print("[TFLITE] input_details:", input_details)
    print("[TFLITE] output_details:", output_details)
    return interpreter


def _prepare_input_waveform(pcm: np.ndarray, input_info: Dict[str, Any]) -> np.ndarray:
    """
    int16 PCM (1D)를 TFLite 모델 입력 dtype/shape에 맞게 변환.
    - float32 모델: [-1, 1]로 정규화
    - int8/uint8 모델: quantization(scale, zero_point) 이용해서 양자화
    """
    if pcm.dtype != np.int16:
        pcm = pcm.astype(np.int16)

    input_shape = input_info["shape"]
    input_dtype = input_info["dtype"]  # e.g. float32, int8
    expected_len = int(input_shape[-1])

    # 1) 길이 맞추기 (잘라내기 / 0 패딩)
    audio = pcm.astype(np.float32)
    if audio.shape[0] > expected_len:
        audio = audio[:expected_len]
    elif audio.shape[0] < expected_len:
        pad = expected_len - audio.shape[0]
        audio = np.pad(audio, (0, pad), mode="constant")

    # 2) dtype별 처리
    if input_dtype == np.float32:
        # 일반적인 오디오 모델 포맷 [-1, 1]
        audio = (audio / 32768.0).astype(np.float32)

    elif input_dtype in (np.int8, np.uint8):
        scale, zero_point = input_info.get("quantization", (0.0, 0))
        if scale == 0.0:
            # quant 정보가 없으면 대충 매핑
            audio = (audio / 256.0)
            if input_dtype == np.int8:
                audio = np.clip(audio, -128, 127).astype(np.int8)
            else:
                audio = np.clip(audio + 128, 0, 255).astype(np.uint8)
        else:
            # float32 → 양자화
            audio = audio / 32768.0  # [-1,1] 근처
            q = audio / scale + zero_point
            if input_dtype == np.int8:
                q = np.clip(q, -128, 127).astype(np.int8)
            else:
                q = np.clip(q, 0, 255).astype(np.uint8)
            audio = q

    else:
        # 그 외 dtype은 일단 float32 비슷하게 맞춰봄
        audio = (audio / 32768.0).astype(input_dtype)

    # 3) shape 맞추기 (예: (1, 44032) 또는 (1,1,44032) 등)
    try:
        audio = audio.reshape(input_shape)
    except Exception as e:
        print(f"[TFLITE] reshape error {e}, fallback to (1, -1)")
        audio = audio.reshape((1, -1)).astype(input_dtype)

    return audio


def classify_pcm16(pcm: np.ndarray) -> Dict[str, Any]:
    """
    int16 PCM 모노 데이터를 받아서 모델에 넣고 결과 반환.
    pcm: np.ndarray, shape (N,), dtype int16
    """
    interpreter = get_interpreter()
    input_details = interpreter.get_input_details()
    output_details = interpreter.get_output_details()

    input_info = input_details[0]

    # 입력 준비 (dtype / shape / quantization 맞추기)
    audio = _prepare_input_waveform(pcm, input_info)

    print(f"[TFLITE] input array shape={audio.shape}, dtype={audio.dtype}")

    interpreter.set_tensor(input_info["index"], audio)
    interpreter.invoke()

    out0 = output_details[0]
    output = interpreter.get_tensor(out0["index"])

    # 출력 차원 펴주기
    out = np.squeeze(output)
    probs = out.tolist()

    if len(probs) == 0:
        return {
            "pred_label": "배경 소음",
            "pred_score": 0.0,
            "probs": [],
        }

    max_idx = int(np.argmax(out))
    if 0 <= max_idx < len(LABELS):
        pred_label = LABELS[max_idx]
    else:
        pred_label = str(max_idx)

    pred_score = float(out[max_idx])

    return {
        "pred_label": pred_label,
        "pred_score": pred_score,
        "probs": probs,
    }
