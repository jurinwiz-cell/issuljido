#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 광명사랑화폐 가맹점 수집·매칭.

출처
  경기데이터드림 공식 오픈 API
  https://openapi.gg.go.kr/RegionMnyFacltStus?KEY=...&Type=json&SIGUN_NM=광명시&pIndex=1&pSize=1000

하는 일
  1. 광명시 지역화폐(광명사랑화폐) 가맹점을 페이지네이션으로 전부 받아 온다.
  2. 휴업(02)·폐업(03) 사업장과 좌표가 없는 행을 걸러 낸다.
  3. data/places.json 의 장소들과 상호명·도로명주소·거리로 대조해, 가맹점인 장소에
     gmoney=true · gmoney_type 을 붙인다.
  4. 주소를 몰라 '동 대표좌표'로 찍혀 있던 온가게는 API 의 정밀 좌표·도로명주소로 채운다.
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
PAGE_SIZE = 1000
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
               "TRDSTATE_CD", "TRDSTATE_NM", "SALS_STAT_CD")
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
def pair_score(place, merchant, m_addr_key):
    """장소 ↔ 가맹점 매칭 점수(0이면 남남)."""
    p_name = place.get("name") or ""
    p_addr = place.get("address") or ((place.get("og") or {}).get("addr") or "")
    p_key = road_key(p_addr)
    addr_same = bool(m_addr_key and p_key and m_addr_key == p_key)

    pn, mn = norm_name(p_name), norm_name(merchant["name"])
    exact = bool(pn) and pn == mn
    pb, mb = base_name(p_name), base_name(merchant["name"])
    base_same = bool(pb) and pb == mb
    sim = difflib.SequenceMatcher(None, pb or pn, mb or mn).ratio()

    approx = bool((place.get("og") or {}).get("approx")) or not p_addr
    dist = None
    if place.get("lat") and place.get("lng"):
        dist = haversine(place["lat"], place["lng"], merchant["lat"], merchant["lng"])
    dong_same = bool(place.get("dong") and merchant.get("dong")
                     and place["dong"] == merchant["dong"])

    # 동 대표좌표로 찍힌 곳은 실제 가게가 동 안 멀리 있을 수 있으니 거리로 자르지 않는다.
    if dist is not None and dist > 400 and not addr_same and not approx:
        return 0  # 같은 이름이라도 멀리 있으면 다른 집
    near = dist is not None and dist <= 120
    mid = dist is not None and dist <= 300

    if (exact or base_same) and addr_same:
        return 100
    if (exact or base_same) and near:
        return 95
    if (exact or base_same) and approx and dong_same:
        return 85
    if addr_same and sim >= 0.78:
        return 80
    if (exact or base_same) and dong_same and mid:
        return 75
    if sim >= 0.9 and near:
        return 70
    return 0


MATCH_MIN_SCORE = 70


def match_places(places, merchants):
    """장소 목록과 가맹점 목록을 1:1 로 잇는다. (쌍 목록, 집계) 반환."""
    by_name, by_addr = defaultdict(list), defaultdict(list)
    for i, p in enumerate(places):
        for k in name_keys(p.get("name")):
            by_name[k].append(i)
        a = road_key(p.get("address") or ((p.get("og") or {}).get("addr") or ""))
        if a:
            by_addr[a].append(i)

    pairs = []
    for mi, m in enumerate(merchants):
        m_key = road_key(m["addr"])
        cand = set()
        for k in name_keys(m["name"]):
            cand.update(by_name.get(k, ()))
        if m_key:
            cand.update(by_addr.get(m_key, ()))
        for pi in cand:
            s = pair_score(places[pi], m, m_key)
            if s >= MATCH_MIN_SCORE:
                pairs.append((s, mi, pi))

    pairs.sort(key=lambda x: (-x[0], x[1], x[2]))
    used_p, used_m, out = {}, set(), []
    for s, mi, pi in pairs:
        if mi in used_m or pi in used_p:
            continue
        used_m.add(mi)
        used_p[pi] = mi
        out.append((pi, mi, s))
    out.sort()
    stats = {
        "matched": len(out),
        "matched_addr": len([1 for _, _, s in out if s == 100]),
        "matched_near": len([1 for _, _, s in out if s in (95, 70)]),
        "matched_dong": len([1 for _, _, s in out if s in (75, 85)]),
        "matched_fuzzy": len([1 for _, _, s in out if s == 80]),
        "merchants": len(merchants),
        "places": len(places),
    }
    return out, stats


def _place_addr(p):
    return p.get("address") or ((p.get("og") or {}).get("addr") or "")


def _is_approx(p):
    og = p.get("og") or {}
    return bool(og.get("approx")) or "동 대표좌표" in (p.get("features") or []) or not _place_addr(p)


def apply_matches(places, merchants, matches):
    """매칭 결과를 places 목록에 반영한다. 좌표를 채운 곳 수를 돌려준다.

    같은 가게가 두 분류(예: 집수리·온가게)로 중복 수록된 경우, 한쪽만 이어져도
    같은 상호·같은 주소의 항목 모두에 가맹점 표시를 붙인다.
    """
    for p in places:
        p.pop("gmoney", None)
        p.pop("gmoney_type", None)

    by_place = {pi: mi for pi, mi, _s in matches}
    groups = defaultdict(list)
    for i, p in enumerate(places):
        k = (norm_name(p.get("name")), road_key(_place_addr(p)))
        if k[0]:
            groups[k].append(i)
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        src = next((i for i in idxs if i in by_place), None)
        if src is None:
            continue
        for i in idxs:
            by_place.setdefault(i, by_place[src])

    filled = 0
    for pi, mi in by_place.items():
        p, m = places[pi], merchants[mi]
        p["gmoney"] = True
        if m["type"]:
            p["gmoney_type"] = m["type"]
        p_addr = _place_addr(p)
        og = p.get("og") or {}
        if m["lat"] is not None and m["lng"] is not None and _is_approx(p):
            p["lat"] = round(m["lat"], 6)
            p["lng"] = round(m["lng"], 6)
            if m["addr"]:
                p["address"] = clean_addr(m["addr"])
            p["verified"] = True
            p["features"] = [f for f in (p.get("features") or []) if f != "동 대표좌표"]
            if og:
                og["approx"] = False
                og["geo"] = "api"
                if m["addr"]:
                    og["addr"] = m["addr"]
            filled += 1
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
        "source": SOURCE,
        "sigun": SIGUN_NM,
        "std_date": std,
        "note": "광명사랑화폐(경기지역화폐) 가맹점. 휴·폐업과 좌표 없는 곳은 뺐습니다.",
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
    "counts": {"raw": 0, "active": 0, "matched": 0},
    "by_type": {},
    "by_dong": {},
    "places": [],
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
    ap.add_argument("--pagesize", type=int, default=PAGE_SIZE)
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 본다")
    ap.add_argument("--require-key", action="store_true", help="키가 없으면 종료코드 2")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    base = args.base or BASE
    places_path = args.places or os.path.join(base, "data", "places.json")
    out_path = args.out or os.path.join(base, "data", "gmoney.json")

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
    matches, mstats = match_places(places, merchants)
    filled = apply_matches(places, merchants, matches)
    print("[매칭] 가맹점 %d곳 중 장소 %d곳과 연결 (주소 %d · 거리 %d · 동 %d · 이름유사 %d)"
          % (mstats["matched"], mstats["matched"], mstats["matched_addr"],
             mstats["matched_near"], mstats["matched_dong"], mstats["matched_fuzzy"]))
    print("[보완] 동 대표좌표 → 실제 좌표·주소 %d곳" % filled)

    doc = build_doc(merchants, counts,
                    {"matched": mstats["matched"], "coord_filled": filled,
                     "excluded_closed": counts["closed"], "excluded_holiday": counts["holiday"],
                     "excluded_no_coord": counts["no_coord"]})
    if args.dry_run:
        print("[dry-run] %s · %s 를 쓰지 않았습니다." % (places_path, out_path))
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
    with open(os.path.join(base, "data", "stats.json"), encoding="utf-8") as f:
        stats = json.load(f)
    stats["gmoney"] = {"total": doc["counts"]["active"], "matched": mstats["matched"],
                       "updated": doc["updated"], "std_date": doc["std_date"]}
    _dump(stats, os.path.join(base, "data", "stats.json"), compact=False)
    if not args.quiet:
        print("[저장] %s (가맹점 %d곳)" % (out_path, len(doc["places"])))
        print("[저장] %s (장소 %d곳 · 변경 %s)" % (places_path, len(places),
                                                 "있음" if changed else "없음"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
