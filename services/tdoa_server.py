#!/usr/bin/env python3
# server/services/tdoa_server_window_only.py

import asyncio
import json
import math
import os
import time
import tempfile
import urllib.request
import urllib.error
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional

import numpy as np

PRINT_DEBUG: bool = True

UDP_LISTEN_IP: str = "0.0.0.0"
UDP_LISTEN_PORT: int = 50050

SAVE_LAST_JSON = os.path.join(tempfile.gettempdir(), "tdoa_last.json")

# ✅ 기준점/센서 GPS (A 기준)
REF_LAT: float = 37.560689
REF_LON: float = 127.210650
REF_ALT: float = 10.0

GPS_SENSORS = {
    "NODE_A": (37.560689, 127.210650),
    "NODE_B": (37.560803, 127.210609),
    "NODE_C": (37.560698, 127.210522),
}

MIC_Z_M = 1.5

SOUND_SPEED: float = 340.0
EVENT_WINDOW_SEC: float = 15.0

MAX_TDOA_ABS_S: float = 0.35
MAX_RESIDUAL_M: float = 30.0

Z_FIXED = MIC_Z_M
GN_MAX_ITER = 40

NODE_BIAS_NS: Dict[str, int] = {"NODE_A": 0, "NODE_B": 0, "NODE_C": 0}

R_EARTH = 6378137.0

SERVER_BASE = "http://192.168.67.154:8000"
POST_PATH = "/tdoa/save_latest"
POST_TIMEOUT_SEC = 2


def wgs84_to_enu_m(lat: float, lon: float, ref_lat: float, ref_lon: float) -> Tuple[float, float]:
    dlat = math.radians(lat - ref_lat)
    dlon = math.radians(lon - ref_lon)
    cos_lat = math.cos(math.radians(ref_lat))
    if abs(cos_lat) < 1e-8:
        cos_lat = 1e-8
    n = dlat * R_EARTH
    e = dlon * R_EARTH * cos_lat
    return (e, n)


def enu_to_wgs84(x: float, y: float, z: float, ref_lat: float, ref_lon: float, ref_alt: float) -> Tuple[float, float, float]:
    cos_lat = math.cos(math.radians(ref_lat))
    if abs(cos_lat) < 1e-8:
        cos_lat = 1e-8
    d_lat = y / R_EARTH
    d_lon = x / (R_EARTH * cos_lat)
    return (ref_lat + math.degrees(d_lat), ref_lon + math.degrees(d_lon), ref_alt + z)


def build_sensors_enu_from_gps() -> Dict[str, np.ndarray]:
    sensors = {}
    ref_lat, ref_lon = GPS_SENSORS["NODE_A"]
    for node, (lat, lon) in GPS_SENSORS.items():
        if node == "NODE_A":
            sensors[node] = np.array([0.0, 0.0, MIC_Z_M], dtype=float)
        else:
            e, n = wgs84_to_enu_m(lat, lon, ref_lat, ref_lon)
            sensors[node] = np.array([float(e), float(n), MIC_Z_M], dtype=float)
    return sensors


SENSORS_ENU: Dict[str, np.ndarray] = build_sensors_enu_from_gps()

ALIAS_TO_CANONICAL: Dict[str, str] = {
    "mic1": "NODE_A", "mic_1": "NODE_A", "mic-a": "NODE_A", "node_a": "NODE_A", "a": "NODE_A",
    "mic2": "NODE_B", "mic_2": "NODE_B", "mic-b": "NODE_B", "node_b": "NODE_B", "b": "NODE_B",
    "mic3": "NODE_C", "mic_3": "NODE_C", "mic-c": "NODE_C", "node_c": "NODE_C", "c": "NODE_C",
}


@dataclass
class Arrival:
    node: str
    sec: int
    nsec: int
    event_id: Optional[int] = None

    def as_float(self, bias_ns: int = 0) -> float:
        return (self.sec * 1_000_000_000 + self.nsec + bias_ns) * 1e-9


def _residual_xy(xy: np.ndarray, ref_pos: np.ndarray, anchors: np.ndarray, tdoa_m: np.ndarray, z_fixed: float) -> np.ndarray:
    p = np.array([xy[0], xy[1], z_fixed], dtype=float)
    d0 = np.linalg.norm(p - ref_pos)
    di = np.linalg.norm(anchors - p, axis=1)
    return (di - d0) - tdoa_m


def solve_tdoa(arrivals: List[Arrival]) -> Tuple[np.ndarray, float, str]:
    if len(arrivals) < 3:
        raise ValueError("Need >= 3 arrivals")

    arrivals_sorted = sorted(arrivals, key=lambda a: (a.sec, a.nsec))
    ref = arrivals_sorted[0]
    ref_node = ref.node

    ref_pos = np.array(SENSORS_ENU[ref.node], dtype=float)
    t0 = ref.as_float(bias_ns=NODE_BIAS_NS.get(ref.node, 0))

    anchors: List[np.ndarray] = []
    tdoa_list: List[float] = []

    if PRINT_DEBUG:
        print(f"[TDOA] Ref: {ref.node}")

    for a in arrivals_sorted[1:]:
        ti = a.as_float(bias_ns=NODE_BIAS_NS.get(a.node, 0))
        dt = ti - t0

        if PRINT_DEBUG:
            print(f"  -> vs {a.node}: dt={dt:.6f}s")

        if abs(dt) > MAX_TDOA_ABS_S:
            if PRINT_DEBUG:
                print(f"  [DROP] {a.node} dt too large (>{MAX_TDOA_ABS_S}s)")
            continue

        anchors.append(np.array(SENSORS_ENU[a.node], dtype=float))
        tdoa_list.append(SOUND_SPEED * dt)

    if len(anchors) < 2:
        raise ValueError("Not enough anchors after filter")

    anchors_np = np.stack(anchors, axis=0)
    tdoa_m = np.array(tdoa_list, dtype=float)

    x = np.mean([p[:2] for p in SENSORS_ENU.values()], axis=0).astype(float)

    for _ in range(GN_MAX_ITER):
        r = _residual_xy(x, ref_pos, anchors_np, tdoa_m, Z_FIXED)
        if np.linalg.norm(r) < 1e-4:
            break

        J = np.zeros((len(r), 2), dtype=float)
        eps = 1e-4
        for j in range(2):
            x2 = x.copy()
            x2[j] += eps
            r2 = _residual_xy(x2, ref_pos, anchors_np, tdoa_m, Z_FIXED)
            J[:, j] = (r2 - r) / eps

        try:
            dx = np.linalg.solve(J.T @ J + 1e-2 * np.eye(2), -J.T @ r)
            x += dx
            if np.linalg.norm(dx) < 1e-5:
                break
        except Exception:
            break

    res_val = float(np.mean(np.abs(_residual_xy(x, ref_pos, anchors_np, tdoa_m, Z_FIXED))))
    p = np.array([x[0], x[1], Z_FIXED], dtype=float)
    return p, res_val, ref_node


def _post_json(url: str, payload: Dict) -> Tuple[bool, str]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=POST_TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
        return True, body
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = str(e)
        return False, f"HTTPError {e.code}: {body}"
    except Exception as e:
        return False, str(e)


def post_location_to_server(res: Dict) -> None:
    url = SERVER_BASE.rstrip("/") + POST_PATH
    ok, msg = _post_json(url, res)
    if PRINT_DEBUG:
        print("[POST] OK -> /tdoa/save_latest" if ok else f"[POST] FAIL -> /tdoa/save_latest ({msg})")


class EventAssembler:
    def __init__(self):
        self.buffer: List[Tuple[float, Arrival]] = []

    def add_arrival(self, a: Arrival):
        now_mono = time.monotonic()
        self.buffer.append((now_mono, a))
        self.buffer = [b for b in self.buffer if b[0] >= now_mono - EVENT_WINDOW_SEC]

    def try_solve_once(self) -> Optional[Dict]:
        by_node: Dict[str, Tuple[float, Arrival]] = {}
        now_mono = time.monotonic()

        recent = [(ts, a) for (ts, a) in self.buffer if ts >= now_mono - EVENT_WINDOW_SEC]
        for ts, a in recent:
            cur = by_node.get(a.node)
            if (cur is None) or (ts > cur[0]):
                by_node[a.node] = (ts, a)

        need = {"NODE_A", "NODE_B", "NODE_C"}
        if not need.issubset(set(by_node.keys())):
            return None

        arrivals = [by_node["NODE_A"][1], by_node["NODE_B"][1], by_node["NODE_C"][1]]

        try:
            p_enu, res_m, ref_node = solve_tdoa(arrivals)
            if res_m > MAX_RESIDUAL_M:
                if PRINT_DEBUG:
                    print(f"[FAIL] Residual too high: {res_m:.2f}m")
                return None

            lat, lon, alt = enu_to_wgs84(float(p_enu[0]), float(p_enu[1]), float(p_enu[2]), REF_LAT, REF_LON, REF_ALT)

            return {
                "lat": float(lat),
                "lon": float(lon),
                "alt": float(alt),
                "residual_m": float(res_m),
                "timestamp": float(time.time()),
                "event_id": None,
                "ref_node": ref_node,
                "enu": {"x": float(p_enu[0]), "y": float(p_enu[1]), "z": float(p_enu[2])},
                "sensors_enu": {k: {"x": float(v[0]), "y": float(v[1]), "z": float(v[2])} for k, v in SENSORS_ENU.items()},
            }
        except Exception as e:
            if PRINT_DEBUG:
                print(f"[CALC-ERR] {e}")
            return None


class UdpTDOAServer(asyncio.DatagramProtocol):
    def __init__(self, assembler: EventAssembler):
        self.assembler = assembler

    def _resolve_node(self, raw: str) -> Optional[str]:
        if not raw:
            return None
        norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
        for k in SENSORS_ENU:
            if k.lower() == norm:
                return k
        return ALIAS_TO_CANONICAL.get(norm)

    def datagram_received(self, data: bytes, addr):
        try:
            msg = data.decode(errors="ignore").strip()
            if not msg:
                return
            obj = json.loads(msg)

            node = self._resolve_node(obj.get("node"))
            if not node:
                return

            sec = obj.get("sec")
            nsec = obj.get("nsec")

            if isinstance(sec, int) and isinstance(nsec, int):
                a = Arrival(node=node, sec=sec, nsec=nsec, event_id=obj.get("event"))
            else:
                recv_ns = time.time_ns()
                a = Arrival(node=node, sec=recv_ns // 10**9, nsec=recv_ns % 10**9, event_id=obj.get("event"))

            self.assembler.add_arrival(a)

        except Exception:
            return


async def run_server_forever():
    assembler = EventAssembler()
    loop = asyncio.get_running_loop()

    print("====== TDOA SERVER START ======")
    print("[RUNNING FILE]", __file__)
    print("[REF USED]", REF_LAT, REF_LON)

    transport, _ = await loop.create_datagram_endpoint(
        lambda: UdpTDOAServer(assembler),
        local_addr=(UDP_LISTEN_IP, UDP_LISTEN_PORT),
    )

    print(f"[SERVER] Listening UDP on {UDP_LISTEN_IP}:{UDP_LISTEN_PORT}")
    print(f"[FILE] Saving result to: {SAVE_LAST_JSON}")
    print(f"[POST] Server: {SERVER_BASE}{POST_PATH}")

    try:
        while True:
            res = assembler.try_solve_once()
            if res:
                print(
                    f"🔥 [SOUND LOCATED] Lat: {res['lat']:.6f}, Lon: {res['lon']:.6f}, "
                    f"residual={res['residual_m']:.2f}m"
                )

                post_location_to_server(res)

                try:
                    with open(SAVE_LAST_JSON, "w", encoding="utf-8") as f:
                        json.dump(res, f, ensure_ascii=False)
                except Exception as e:
                    print(f"[ERR] File write fail: {e}")

                await asyncio.sleep(0.05)
            else:
                await asyncio.sleep(0.01)

    finally:
        transport.close()


if __name__ == "__main__":
    try:
        asyncio.run(run_server_forever())
    except KeyboardInterrupt:
        pass
