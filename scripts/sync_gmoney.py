#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 광명사랑화폐 가맹점 수집·매칭.

출처
  경기데이터드림 공식 오픈 API
  https://openapi.gg.go.kr/RegionMnyFacltStus?KEY=...&Type=json&SIGUN_NM=광명시&pIndex=1&pSize=1000

하는 일
  1. 광명시 지역화폐(광명사랑화폐) 가맹점을 페이지네이션으로 전부 받아 온다.
  2. 휴업(02)·폐업(03) 사업장과 좌표가 없는 행을 걸러 낸다.
  3. data/places.json 의 장소들과 상호명·도로명주소·거리로 대조한다.
     - 확실한 같은 가게: 기존 데이터를 그대로 두고 gmoney=true·gmoney_type·gmoney_match 만 더한다.
     - 애매한 경우: gmoney 를 붙이지 않고 gmoney_ambiguous·gmoney_note 로 '확인 필요'만 표시하고,
       후보 목록을 data/gmoney-ambiguous.json 에 따로 남긴다.
  4. 주소를 몰라 '동 대표좌표'로 찍혀 있던 온가게는 API 의 정밀 좌표·도로명주소로 채운다(확실 매칭만).
  5. 전체 가맹점 목록은 지도 레이어용 경량 파일 data/gmoney.json 에 따로 저장한다.

실행
  GG_API_KEY=발급키 python3 scripts/sync_gmoney.py        # 실제 수집
  python3 scripts/sync_gmoney.py --mock                   # 키 없이 샘플로 매칭 시험
  python3 scripts/sync_gmoney.py --input 응답.json        # 저장해 둔 API 응답으로 실행
  python3 scripts/sync_gmoney.py --dry-run                # 파일을 쓰지 않고 결과만 확인

키가 없으면 아무것도 바꾸지 않고 안내만 하고 끝난다(종료코드 0).
--require-key 를 주면 키가 없을 때 종료코드 2 로 끝난다.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API_URL = "https://openapi.gg.go.kr/RegionMnyFacltStus"
SIGUN_NM = "광명시"
# pSize=1000 은 서버가 응답을 만들다 30초 타임아웃이 나는 일이 있어 500으로 낮췄다
# (2026-12-13 실측: 500쪽 2.3초, 1000쪽 응답 없음).
PAGE_SIZE = 500
MAX_PAGES = 60
SOURCE = "경기데이터드림 지역화폐 가맹점 현황(RegionMnyFacltStus) · %s" % SIGUN_NM
FIXTURE = os.path.join(BASE, "tests", "fixtures", "gmoney_sample.json")

# 도로명주소에서 도로명 + 건물번호를 뽑는다. "사성로103번길 14", "오리로 362", "디지털로 19"
ROAD_RE = re.compile(r"([가-힣A-Za-z0-9]+(?:로|길)\s*\d*(?:번길|번가)?)\s*,?\s*(\d+(?:-\d+)?)")
LEGAL_WORDS = ("주식회사", "유한회사", "유한책임회사", "사단법인", "재단법인",
               "㈜", "(주)", "(사)", "(유)", "(재)", "주)", "(주")


# ---------------------------------------------------------------- 문자열 정규화
def norm_name(s):
    """상호 비교용: 법인 표기·공백·문장부호를 없애고 소문자로."""
    t = str(s or "")
    for w in LEGAL_WORDS:
        t = t.replace(w, "")
    t = re.sub(r"[\s\(\)\[\]\{\}\.,·\-_/&'\"’“”+~!]", "", t)
    return t.lower().strip()


def base_name(s):
    """괄호 안 지점명을 뺀 이름. '파리바게뜨(철산점)' → '파리바게뜨'."""
    t = re.sub(r"\(.*?\)", "", str(s or ""))
    return norm_name(t)


def name_keys(s):
    return {k for k in (norm_name(s), base_name(s)) if k}


def clean_addr(s):
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    t = t.replace("경기도 광명시", "경기 광명시")
    return t


def road_key(addr):
    """도로명 + 건물번호 키. '경기 광명시 오리로 965' → '오리로965'."""
    t = clean_addr(addr)
    m = ROAD_RE.search(t)
    if not m:
        return ""
    road = re.sub(r"\s+", "", m.group(1))
    return road + m.group(2)


def haversine(lat1, lng1, lat2, lng2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------- 동 경계
DONGS = []
try:
    with open(os.path.join(BASE, "data", "dong-geo.json"), encoding="utf-8") as f:
        DONGS = json.load(f)
except OSError:
    DONGS = []


def _point_in_ring(x, y, ring):
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][1], ring[i][0]
        xj, yj = ring[j][1], ring[j][0]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            hit = not hit
        j = i
    return hit


def dong_of(lat, lng):
    if lat is None or lng is None:
        return ""
    for d in DONGS:
        for ring in d.get("rings") or []:
            if _point_in_ring(lng, lat, ring):
                return d["n"]
    return ""


# ---------------------------------------------------------------- API
STATUS_KEYS = ("BIZCOND_CD", "SALS_STTS_CD", "SALS_STTS_NM", "BZSTAT_CD", "BZSTAT_NM",
               "TRDSTATE_CD", "TRDSTATE_NM", "SALS_STAT_CD",
               # 2026-12-13 실제 응답의 상태 칸. 이 칸이 없어 폐업·휴업이 걸러지지 않던 것을 고쳤다.
               "LEAD_TAX_MAN_STATE_CD", "LEAD_TAX_MAN_STATE")
ACTIVE_WORDS = ("계속사업자", "계속", "영업중", "영업", "정상", "사업중")
HOLIDAY_WORDS = ("휴업자", "휴업")
CLOSED_WORDS = ("폐업자", "폐업", "말소", "취소")


def status_of(row):
    """휴폐업 상태: active / holiday / closed / unknown.

    API 는 01(계속사업자)·02(휴업자)·03(폐업자) 코드를 쓰며, 상태 칸 이름이
    판(버전)에 따라 다를 수 있어 아는 후보를 모두 살핀다.
    상태 칸이 아예 없으면 unknown 으로 두고 가맹점으로 인정한다.
    """
    for k in STATUS_KEYS:
        v = str(row.get(k) or "").strip()
        if not v:
            continue
        if v in ACTIVE_WORDS:
            return "active"
        if v in HOLIDAY_WORDS:
            return "holiday"
        if v in CLOSED_WORDS:
            return "closed"
        if v.isdigit():
            return {"1": "active", "2": "holiday", "3": "closed"}.get(str(int(v)), "unknown")
        if v.startswith("01"):
            return "active"
        if v.startswith("02"):
            return "holiday"
        if v.startswith("03"):
            return "closed"
    return "unknown"


def _num(v):
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f


def parse_row(row):
    """API 한 행 → 가맹점 dict. 상호가 없으면 None."""
    name = clean_addr(row.get("CMPNM_NM") or row.get("BIZM_NM") or "")
    name = re.sub(r"\s+", " ", name).strip()
    if not name:
        return None
    lat = _num(row.get("REFINE_WGS84_LAT"))
    lng = _num(row.get("REFINE_WGS84_LOGT"))
    if lat is None or lng is None or not (37.0 < lat < 38.5 and 126.0 < lng < 128.0):
        lat = lng = None  # 한쪽만 있거나 광명시 밖 좌표(0·오기재)는 버린다
    addr = clean_addr(row.get("REFINE_ROADNM_ADDR") or "")
    if not addr:
        addr = clean_addr(row.get("REFINE_LOTNO_ADDR") or "")
    typ = clean_addr(row.get("INDUTYPE_NM") or row.get("BIZCOND_NM") or "")
    typ = typ.replace("-", " · ") if typ.count("-") == 1 else typ
    return {
        "name": name,
        "type": typ,
        "addr": addr,
        "jibun": clean_addr(row.get("REFINE_LOTNO_ADDR") or ""),
        "tel": clean_addr(row.get("TELNO") or ""),
        "lat": lat,
        "lng": lng,
        "dong": dong_of(lat, lng),
        "status": status_of(row),
        "std_date": str(row.get("DATA_STD_DE") or "").strip(),
    }


def build_merchants(rows):
    """행 목록 → (계속사업자 가맹점 목록, 집계)."""
    counts = {"raw": len(rows), "no_name": 0, "closed": 0, "holiday": 0,
              "no_coord": 0, "active": 0, "duplicates": 0}
    merchants, seen = [], set()
    for row in rows:
        m = parse_row(row)
        if not m:
            counts["no_name"] += 1
            continue
        if m["status"] == "closed":
            counts["closed"] += 1
            continue
        if m["status"] == "holiday":
            counts["holiday"] += 1
            continue
        if m["lat"] is None or m["lng"] is None:
            counts["no_coord"] += 1
            continue
        key = (norm_name(m["name"]), road_key(m["addr"]), round(m["lat"], 5), round(m["lng"], 5))
        if key in seen:
            counts["duplicates"] += 1
            continue
        seen.add(key)
        merchants.append(m)
    merchants.sort(key=lambda x: (x["name"], x["addr"]))
    counts["active"] = len(merchants)
    return merchants, counts


def _rows_from_payload(payload):
    """API 응답(dict) 또는 행 목록(list)에서 행 배열만 꺼낸다."""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("RegionMnyFacltStus", "Row", "row"):
        v = payload.get(key)
        if isinstance(v, list):
            rows = []
            for part in v:
                if isinstance(part, dict) and isinstance(part.get("row"), list):
                    rows.extend(part["row"])
            return rows
    if isinstance(payload.get("row"), list):
        return payload["row"]
    return []


def _api_error(payload):
    """API 응답 안의 오류 메시지(있으면)."""
    if not isinstance(payload, dict):
        return None
    parts = payload.get("RegionMnyFacltStus")
    if isinstance(parts, list):
        for part in parts:
            head = part.get("head") if isinstance(part, dict) else None
            for h in head or []:
                res = h.get("RESULT") if isinstance(h, dict) else None
                if isinstance(res, dict) and res.get("CODE") not in (None, "INFO-000", "INFO-200"):
                    return "%s %s" % (res.get("CODE"), res.get("MESSAGE"))
    res = payload.get("RESULT")
    if isinstance(res, dict) and res.get("CODE") not in (None, "INFO-000", "INFO-200"):
        return "%s %s" % (res.get("CODE"), res.get("MESSAGE"))
    svc = payload.get("OpenAPI_ServiceResponse")
    if isinstance(svc, dict):
        hdr = svc.get("cmmMsgHeader") or {}
        return "%s %s" % (hdr.get("returnReasonCode", ""), hdr.get("returnAuthMsg", ""))
    return None


def fetch_page(key, page, pagesize=PAGE_SIZE, retries=3):
    q = urllib.parse.urlencode({"KEY": key, "Type": "json", "SIGUN_NM": SIGUN_NM,
                                "pIndex": page, "pSize": pagesize},
                               quote_via=urllib.parse.quote, safe="")
    url = API_URL + "?" + q
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "issuljido-gmoney-sync/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = json.load(r)
            err = _api_error(payload)
            if err:
                raise RuntimeError("API 오류: " + err)
            rows = _rows_from_payload(payload)
            total = 0
            parts = payload.get("RegionMnyFacltStus") if isinstance(payload, dict) else None
            if isinstance(parts, list) and parts and isinstance(parts[0], dict):
                for h in parts[0].get("head") or []:
                    if isinstance(h, dict) and "list_total_count" in h:
                        total = int(h["list_total_count"] or 0)
            return rows, total
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError("가맹점 자료를 받지 못했습니다: %s" % last)


def fetch_all(key, pagesize=PAGE_SIZE):
    rows, page, total = [], 1, None
    while page <= MAX_PAGES:
        part, cnt = fetch_page(key, page, pagesize)
        if total is None:
            total = cnt
        rows.extend(part)
        if not part or len(part) < pagesize or (total and len(rows) >= total):
            break
        page += 1
    return rows


# ---------------------------------------------------------------- 매칭
# 사용자 지시(2026-12-13): "같은 것은 기존 데이터 중심으로 통합하고 애매한 건 표시만."
# 그래서 매칭을 두 단계로 나눈다.
#   확실(confirmed) — 다시 사람이 확인할 필요가 없는 근거(도로명주소·거리·정확한 상호).
#                     기존 places.json 값을 그대로 두고 gmoney 표시만 통합한다.
#   애매(likely)    — 이름이나 주소가 비슷해 가맹점일 수 있지만 단정할 수 없다.
#                     gmoney 표시를 붙이지 않고, 확인 필요 표시와 후보만 남긴다.
CONFIRMED, LIKELY = "confirmed", "likely"
MATCH_MIN_SCORE = 70   # 확실로 인정하는 최소 점수(기본값·하위 호환)
AMBIG_MIN_SCORE = 58   # 애매 후보로 남기는 최소 점수
MAX_AMBIGUOUS = 3      # 장소 하나에 남기는 후보 수
GRID = 0.004           # 후보 탐색용 좌표 격자(약 440m)


def _place_addr(p):
    return p.get("address") or ((p.get("og") or {}).get("addr") or "")


def _is_approx(p):
    og = p.get("og") or {}
    return bool(og.get("approx")) or "동 대표좌표" in (p.get("features") or []) or not _place_addr(p)


def _name_related(a, b):
    """한쪽 이름이 다른 쪽의 앞이나 뒤에 그대로 붙어 있는가.

    '광명서울안과' ⊂ '광명서울안과의원'(앞), '위드유의원' ⊂ '위드유의료…위드유의원'(뒤).
    가운데만 겹치는 경우('광명사' ⊂ '…카페 광명사거리점')는 같은 집으로 보지 않는다.
    """
    if not a or not b or a == b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 3:
        return False
    return long_.startswith(short) or long_.endswith(short)


def _grid_keys(lat, lng):
    ci, cj = int(math.floor(lat / GRID)), int(math.floor(lng / GRID))
    return {(ci + i, cj + j) for i in (-1, 0, 1) for j in (-1, 0, 1)}


def pair_evidence(place, merchant, m_addr_key, name_freq=None):
    """장소 ↔ 가맹점 판정. (점수, 단계, 근거) 를 돌려준다. 단계 None 이면 남남.

    name_freq 는 {(동, 이름키): 그 동의 가맹점 수}. 같은 이름이 한 동에 여럿이면
    동 대표좌표만으로는 어느 지점인지 가릴 수 없어 확실로 보지 않는다.
    """
    p_name = place.get("name") or ""
    # 좌표·주소를 API 가맹점 명부에서 받아 채운 곳은 그 주소·좌표를 스스로를 확인하는
    # 근거로 쓰지 않는다(같은 가맹점 정보를 되받아 확인하는 셈이므로).
    api_geom = bool(place.get("address_api"))
    p_addr = "" if api_geom else _place_addr(place)
    p_key = road_key(p_addr)
    addr_same = bool(m_addr_key and p_key and m_addr_key == p_key)

    pn, mn = norm_name(p_name), norm_name(merchant["name"])
    pb, mb = base_name(p_name), base_name(merchant["name"])
    exact = bool(pn) and pn == mn
    base_same = bool(pb) and pb == mb
    same_name = exact or base_same
    a, b = pb or pn, mb or mn
    sim = difflib.SequenceMatcher(None, a, b).ratio()
    related = _name_related(a, b)

    approx = _is_approx(place) or api_geom
    dist = None
    if not api_geom and place.get("lat") and place.get("lng"):
        dist = haversine(place["lat"], place["lng"], merchant["lat"], merchant["lng"])
    dong_same = bool(place.get("dong") and merchant.get("dong")
                     and place["dong"] == merchant["dong"])

    # 동 대표좌표로 찍힌 곳은 실제 가게가 동 안 멀리 있을 수 있으니 거리로 자르지 않는다.
    if dist is not None and dist > 400 and not addr_same and not approx:
        return 0, None, ""  # 같은 이름이라도 멀리 있으면 다른 집
    near = dist is not None and dist <= 120
    mid = dist is not None and dist <= 300

    unique_in_dong = True
    if name_freq is not None and same_name:
        unique_in_dong = all(name_freq.get((merchant.get("dong") or "", k), 0) <= 1
                             for k in name_keys(merchant["name"]))

    # ---- 확실: 같은 가게로 통합한다.
    if addr_same and same_name:
        return 100, CONFIRMED, "도로명주소 일치 · 같은 이름"
    if addr_same and (related or sim >= 0.9):
        return 90, CONFIRMED, "같은 주소 · 이름이 사실상 같음"
    if same_name and near and not approx:
        return 95, CONFIRMED, "같은 이름 · 120m 이내"
    if same_name and dong_same and mid and unique_in_dong and not approx:
        return 75, CONFIRMED, "같은 이름 · 같은 동 · 300m 이내"
    if same_name and approx and dong_same and unique_in_dong:
        return 85, CONFIRMED, "같은 이름 · 같은 동(동 대표좌표)"

    # ---- 애매: 합치지 않고 '확인 필요' 후보로만 남긴다.
    if addr_same and sim >= 0.78:
        return 80, LIKELY, "같은 주소 · 이름 유사 %d%%" % round(sim * 100)
    if same_name and dong_same:  # 같은 이름이 같은 동에 여럿 — 어느 지점인지 가릴 수 없다
        return 72, LIKELY, "같은 이름이 같은 동에 여러 곳"
    if sim >= 0.9 and near:
        return 70, LIKELY, "이름 매우 유사 · 120m 이내"
    if related and dong_same and mid:
        return 66, LIKELY, "이름이 겹침 · 같은 동 · 300m 이내"
    if approx and dong_same and sim >= 0.85:
        return 64, LIKELY, "이름 유사 · 같은 동(동 대표좌표)"
    if addr_same and sim >= 0.7:
        return 62, LIKELY, "같은 주소 · 이름 일부 유사 %d%%" % round(sim * 100)
    return 0, None, ""


def pair_score(place, merchant, m_addr_key, name_freq=None):
    """장소 ↔ 가맹점 매칭 점수(0이면 남남)."""
    return pair_evidence(place, merchant, m_addr_key, name_freq)[0]


def match_places(places, merchants):
    """장소와 가맹점을 잇는다. (확실 쌍 목록, 애매 후보, 집계) 반환.

    확실 쌍은 점수 높은 순으로 1:1 배정한다. 애매 후보는 확실 매칭에 쓰이지 않은
    장소·가맹점끼리만 남기고, 장소마다 최대 MAX_AMBIGUOUS 곳을 둔다.
    """
    name_freq = defaultdict(int)
    for m in merchants:
        for k in name_keys(m["name"]):
            name_freq[(m.get("dong") or "", k)] += 1

    by_name, by_addr = defaultdict(list), defaultdict(list)
    for mi, m in enumerate(merchants):
        for k in name_keys(m["name"]):
            by_name[k].append(mi)
        a = road_key(m["addr"])
        if a:
            by_addr[a].append(mi)

    grid = defaultdict(list)
    for mi, m in enumerate(merchants):
        if m["lat"] is not None and m["lng"] is not None:
            grid[(int(math.floor(m["lat"] / GRID)), int(math.floor(m["lng"] / GRID)))].append(mi)

    confirmed, likely = [], []
    for pi, p in enumerate(places):
        cand = set()
        for k in name_keys(p.get("name")):
            cand.update(by_name.get(k, ()))
        a = road_key(_place_addr(p))
        if a:
            cand.update(by_addr.get(a, ()))
        if p.get("lat") and p.get("lng"):
            for gk in _grid_keys(p["lat"], p["lng"]):
                cand.update(grid.get(gk, ()))
        for mi in cand:
            m = merchants[mi]
            s, tier, why = pair_evidence(p, m, road_key(m["addr"]), name_freq)
            if tier == CONFIRMED:
                confirmed.append((s, pi, mi, why))
            elif tier == LIKELY and s >= AMBIG_MIN_SCORE:
                likely.append((s, pi, mi, why))

    confirmed.sort(key=lambda x: (-x[0], x[1], x[2]))
    used_p, used_m, out = set(), set(), []
    for s, pi, mi, why in confirmed:
        if pi in used_p or mi in used_m:
            continue
        used_p.add(pi)
        used_m.add(mi)
        out.append((pi, mi, s, why))
    out.sort()

    ambiguous = {}
    for s, pi, mi, why in sorted(likely, key=lambda x: (-x[0], x[1], x[2])):
        if pi in used_p or mi in used_m:
            continue
        lst = ambiguous.setdefault(pi, [])
        if len(lst) >= MAX_AMBIGUOUS:
            continue
        if any(m == mi for _s, m, _w in lst):
            continue
        lst.append((s, mi, why))

    stats = {
        "matched": len(out),
        "confirmed": len(out),
        "ambiguous_places": len(ambiguous),
        "ambiguous_candidates": sum(len(v) for v in ambiguous.values()),
        "matched_addr": len([1 for _pi, _mi, s, _w in out if s == 100]),
        "matched_near": len([1 for _pi, _mi, s, _w in out if s in (95, 70)]),
        "matched_dong": len([1 for _pi, _mi, s, _w in out if s in (75, 85)]),
        "matched_fuzzy": len([1 for _pi, _mi, s, _w in out if s in (80, 90)]),
        "merchants": len(merchants),
        "places": len(places),
    }
    return out, ambiguous, stats


def apply_matches(places, merchants, matches, ambiguous_matches=None):
    """매칭 결과를 places 목록에 반영한다. 좌표를 채운 곳 수를 돌려준다.

    확실 매칭은 기존 데이터(상호·분류·전화·이야기)를 그대로 두고 gmoney 표시와
    매칭 근거만 더한다. 주소를 몰라 동 대표좌표로 찍힌 곳만 API 좌표·도로명주소로
    보완한다. 애매 매칭은 gmoney 를 붙이지 않고 확인 필요 표시와 후보만 남긴다.

    같은 가게가 두 분류(예: 집수리·온가게)로 중복 수록된 경우, 한쪽만 이어져도
    같은 상호·같은 주소의 항목 모두에 가맹점 표시를 붙인다.
    """
    for p in places:
        for k in ("gmoney", "gmoney_type", "gmoney_match", "gmoney_ambiguous", "gmoney_note"):
            p.pop(k, None)

    by_place = {item[0]: item[1] for item in matches}
    why_of = {item[0]: item[3] for item in matches if len(item) > 3}

    # 같은 가게가 두 항목으로 중복 수록된 경우(같은 상호 + 같은 주소 또는 200m 이내),
    # 한쪽만 이어져도 같은 가게로 보고 함께 가맹점 표시를 붙인다.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_name = defaultdict(list)
    for i, p in enumerate(places):
        n = norm_name(p.get("name"))
        if n:
            by_name[n].append(i)
    distances = {}
    for idxs in by_name.values():
        if len(idxs) < 2:
            continue
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                i, j = idxs[x], idxs[y]
                ki, kj = road_key(_place_addr(places[i])), road_key(_place_addr(places[j]))
                same = bool(ki) and ki == kj
                if not same and places[i].get("lat") and places[j].get("lat"):
                    k = (min(i, j), max(i, j))
                    if k not in distances:
                        distances[k] = haversine(places[i]["lat"], places[i]["lng"],
                                                 places[j]["lat"], places[j]["lng"])
                    same = distances[k] <= 200
                if same:
                    union(i, j)
    groups = defaultdict(list)
    for i in parent:
        groups[find(i)].append(i)
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        src = next((i for i in idxs if i in by_place), None)
        if src is None:
            continue
        for i in idxs:
            if i not in by_place:
                by_place[i] = by_place[src]
                if why_of.get(src) and i not in why_of:
                    why_of[i] = why_of[src]

    filled = 0
    for pi, mi in by_place.items():
        p, m = places[pi], merchants[mi]
        p_addr = _place_addr(p)
        og = p.get("og") or {}
        if m["lat"] is not None and m["lng"] is not None and _is_approx(p):
            p["lat"] = round(m["lat"], 6)
            p["lng"] = round(m["lng"], 6)
            if m["addr"]:
                # API 명부에서 새 주소를 받아 채운 경우, 다음 실행에서 그 주소를 매칭 근거로
                # 쓰지 않는다. 같은 도로명·건물번호가 이미 적혀 있었다면 보완일 뿐이므로 표시하지 않는다.
                if clean_addr(m["addr"]) != p_addr.strip() and road_key(m["addr"]) != road_key(p_addr):
                    p["address_api"] = True
                p["address"] = clean_addr(m["addr"])
            p["verified"] = True
            p["features"] = [f for f in (p.get("features") or []) if f != "동 대표좌표"]
            if og:
                og["approx"] = False
                og["geo"] = "api"
                if m["addr"]:
                    og["addr"] = m["addr"]
            filled += 1
        # gmoney 표시는 항상 다른 필드 뒤에 붙인다(다시 돌려도 키 순서가 같도록).
        p["gmoney"] = True
        if m["type"]:
            p["gmoney_type"] = m["type"]
        if why_of.get(pi):
            p["gmoney_match"] = why_of[pi]

    # 애매한 곳 — 가맹점으로 단정하지 않고 '확인 필요'와 후보 이름만 남긴다.
    for pi, lst in (ambiguous_matches or {}).items():
        if pi in by_place:
            continue
        p = places[pi]
        p["gmoney_ambiguous"] = True
        p["gmoney_note"] = "유사 가맹점 후보: " + ", ".join(
            "%s(%s)" % (merchants[mi]["name"], merchants[mi]["addr"] or "주소 미확인")
            for _s, mi, _w in lst[:2])
    return filled


# ---------------------------------------------------------------- 출력
def build_doc(merchants, counts, extra):
    by_type = defaultdict(int)
    by_dong = defaultdict(int)
    for m in merchants:
        if m["type"]:
            by_type[m["type"]] += 1
        if m["dong"]:
            by_dong[m["dong"]] += 1
    std = max([m["std_date"] for m in merchants if m["std_date"]] or [""])
    doc = {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "collected": time.strftime("%Y-%m-%d"),
        "source": SOURCE,
        "sigun": SIGUN_NM,
        "std_date": std,
        "note": ("광명사랑화폐(경기지역화폐) 가맹점. 휴·폐업과 좌표 없는 곳은 뺐습니다. "
                 "API 에 기준일 칸이 없어 수집일(collected)을 함께 남깁니다."),
        "counts": dict(counts, **extra),
        "by_type": dict(sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0]))[:40]),
        "by_dong": dict(sorted(by_dong.items(), key=lambda kv: (-kv[1], kv[0]))),
        "places": [{"n": m["name"], "t": m["type"], "a": m["addr"],
                    "y": round(m["lat"], 6), "x": round(m["lng"], 6), "d": m["dong"]}
                   for m in merchants],
    }
    return doc


PLACEHOLDER = {
    "updated": None,
    "source": SOURCE,
    "sigun": SIGUN_NM,
    "std_date": "",
    "note": "아직 가맹점 자료를 받지 않았습니다. GG_API_KEY 등록 뒤 sync_gmoney.py 를 실행하면 채워집니다.",
    "counts": {"raw": 0, "active": 0, "matched": 0, "ambiguous_places": 0},
    "by_type": {},
    "by_dong": {},
    "places": [],
}


def build_ambiguous_doc(places, merchants, ambiguous):
    """애매한 매칭 리포트 — 확실하지 않아 자동 통합하지 않은 장소와 후보 가맹점."""
    rows = []
    for pi in sorted(ambiguous):
        p = places[pi]
        rows.append({
            "id": p.get("id"),
            "name": p.get("name"),
            "category": p.get("category") or "",
            "address": _place_addr(p),
            "dong": p.get("dong") or "",
            "approx": _is_approx(p),
            "candidates": [{"n": merchants[mi]["name"], "a": merchants[mi]["addr"],
                             "t": merchants[mi]["type"], "s": s, "why": why}
                            for s, mi, why in ambiguous[pi]],
        })
    return {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "source": SOURCE,
        "note": ("이름·주소가 비슷해 광명사랑화폐 가맹점일 수 있지만 단정할 수 없어 "
                 "자동으로 합치지 않은 장소입니다. 가게에 직접 확인해 주세요."),
        "counts": {"places": len(rows),
                   "candidates": sum(len(r["candidates"]) for r in rows)},
        "places": rows,
    }


def _dump(obj, path, compact=True):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------- 실행
def load_rows(args):
    if args.input:
        with open(args.input, encoding="utf-8") as f:
            return _rows_from_payload(json.load(f))
    if args.mock:
        with open(FIXTURE, encoding="utf-8") as f:
            return _rows_from_payload(json.load(f))
    key = (args.key or os.environ.get("GG_API_KEY") or "").strip()
    if not key:
        return None
    print("[수집] %s · %s 페이지당 %d건" % (SIGUN_NM, API_URL, PAGE_SIZE))
    rows = fetch_all(key, args.pagesize)
    print("[수집] %d행 받음" % len(rows))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="광명사랑화폐 가맹점 수집·매칭")
    ap.add_argument("--key", help="경기데이터드림 인증키 (기본: 환경변수 GG_API_KEY)")
    ap.add_argument("--input", help="저장해 둔 API 응답 JSON 경로")
    ap.add_argument("--mock", action="store_true", help="tests/fixtures 샘플로 시험")
    ap.add_argument("--base", help="저장소 기준 경로 (기본: 이 파일의 상위 폴더)")
    ap.add_argument("--places", help="장소 파일 (기본: data/places.json)")
    ap.add_argument("--out", help="가맹점 파일 (기본: data/gmoney.json)")
    ap.add_argument("--ambiguous-out", help="확인 필요 목록 (기본: data/gmoney-ambiguous.json)")
    ap.add_argument("--pagesize", type=int, default=PAGE_SIZE)
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 본다")
    ap.add_argument("--require-key", action="store_true", help="키가 없으면 종료코드 2")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    base = args.base or BASE
    places_path = args.places or os.path.join(base, "data", "places.json")
    out_path = args.out or os.path.join(base, "data", "gmoney.json")
    amb_path = args.ambiguous_out or os.path.join(base, "data", "gmoney-ambiguous.json")

    rows = load_rows(args)
    if rows is None:
        print("SKIP  GG_API_KEY 가 없어 광명사랑화폐 가맹점 반영을 건너뜁니다.")
        print("      경기데이터드림(https://data.gg.go.kr)에서 인증키를 발급받아")
        print("      환경변수 GG_API_KEY 또는 GitHub Secrets(GG_API_KEY)에 넣어 주세요.")
        print("      키 없이 매칭을 시험하려면: python3 scripts/sync_gmoney.py --mock")
        return 2 if args.require_key else 0

    merchants, counts = build_merchants(rows)
    print("[정제] 계속사업자 %d곳 · 폐업 %d · 휴업 %d · 좌표없음 %d · 중복 %d"
          % (counts["active"], counts["closed"], counts["holiday"],
             counts["no_coord"], counts["duplicates"]))
    if not merchants:
        print("STOP  반영할 가맹점이 없습니다. 기존 파일을 그대로 둡니다.")
        return 0

    with open(places_path, encoding="utf-8") as f:
        places = json.load(f)
    matches, ambiguous, mstats = match_places(places, merchants)
    filled = apply_matches(places, merchants, matches, ambiguous)
    # 이미 API 좌표로 바뀌어 있는 곳까지 합친 값 — 다시 돌려도 같은 수가 나오게.
    api_geom = len([1 for p in places if p.get("gmoney") and (p.get("og") or {}).get("geo") == "api"])
    print("[매칭] 확실 %d곳 (주소 %d · 거리 %d · 동 %d · 이름유사 %d) / 애매 %d곳(후보 %d)"
          % (mstats["matched"], mstats["matched_addr"], mstats["matched_near"],
             mstats["matched_dong"], mstats["matched_fuzzy"],
             mstats["ambiguous_places"], mstats["ambiguous_candidates"]))
    print("[보완] 동 대표좌표 → 실제 좌표·주소 %d곳 (이번 실행 새로 %d곳)" % (api_geom, filled))

    doc = build_doc(merchants, counts,
                    {"matched": mstats["matched"], "confirmed": mstats["confirmed"],
                     "ambiguous_places": mstats["ambiguous_places"],
                     "ambiguous_candidates": mstats["ambiguous_candidates"],
                     "coord_filled": api_geom, "coord_filled_now": filled,
                     "excluded_closed": counts["closed"], "excluded_holiday": counts["holiday"],
                     "excluded_no_coord": counts["no_coord"]})
    amb_doc = build_ambiguous_doc(places, merchants, ambiguous)
    if args.dry_run:
        print("[dry-run] %s · %s · %s 를 쓰지 않았습니다." % (places_path, out_path, amb_path))
        return 0

    old_places = None
    try:
        with open(places_path, encoding="utf-8") as f:
            old_places = f.read()
    except OSError:
        pass
    new_places = json.dumps(places, ensure_ascii=False, separators=(",", ":"))
    changed = old_places is None or old_places.strip() != new_places.strip()
    _dump(places, places_path)
    _dump(doc, out_path)
    _dump(amb_doc, amb_path, compact=False)
    with open(os.path.join(base, "data", "stats.json"), encoding="utf-8") as f:
        stats = json.load(f)
    stats["gmoney"] = {"total": doc["counts"]["active"], "matched": mstats["matched"],
                       "ambiguous": mstats["ambiguous_places"],
                       "updated": doc["updated"], "std_date": doc["std_date"]}
    _dump(stats, os.path.join(base, "data", "stats.json"), compact=False)
    if not args.quiet:
        print("[저장] %s (가맹점 %d곳)" % (out_path, len(doc["places"])))
        print("[저장] %s (확인 필요 %d곳)" % (amb_path, amb_doc["counts"]["places"]))
        print("[저장] %s (장소 %d곳 · 변경 %s)" % (places_path, len(places),
                                                 "있음" if changed else "없음"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
