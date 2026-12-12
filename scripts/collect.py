#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 광명시 생활 데이터 수집기 (카카오 로컬 API).

입력
  .env.kakao (KAKAO_REST_KEY=...)          — REST 키는 이 저장소 커밋 대상이 아님
  data/dong-geo.json                       — 광명시 19개 행정동 경계(기존 index.html에서 추출)
  /workspace/livinglab/haebom-기업정보-전체.json — 해봄 사경단체 91곳

출력
  data/places.json   — 통합 장소 데이터(스키마: id…verified)
  data/stats.json    — 수집 통계

실행
  python3 scripts/collect.py            # 캐시 사용
  python3 scripts/collect.py --fresh    # 카카오 API 다시 호출
"""
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = "/workspace"
CACHE = os.path.join(BASE, ".cache", "kakao")
os.makedirs(CACHE, exist_ok=True)
FRESH = "--fresh" in sys.argv

def load_key():
    with open(os.path.join(BASE, ".env.kakao"), encoding="utf-8") as f:
        for line in f:
            if line.strip().startswith("KAKAO_REST_KEY="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("KAKAO_REST_KEY 없음: issuljido/.env.kakao 를 확인하세요")

KEY = load_key()
CALLS = {"live": 0, "cache": 0}

def api(kind, params):
    """카카오 로컬 검색 호출(디스크 캐시)."""
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    h = hashlib.md5((kind + "?" + q).encode()).hexdigest()
    fp = os.path.join(CACHE, h + ".json")
    if not FRESH and os.path.exists(fp):
        CALLS["cache"] += 1
        with open(fp, encoding="utf-8") as f:
            return json.load(f)
    url = "https://dapi.kakao.com/v2/local/search/%s.json?%s" % (kind, q)
    req = urllib.request.Request(url, headers={"Authorization": "KakaoAK " + KEY})
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.load(r)
            CALLS["live"] += 1
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            time.sleep(0.06)
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.8 * (attempt + 1))
    raise SystemExit("카카오 API 실패: %s %s (%s)" % (kind, params, last))

def pages(kind, params, max_page=45, stop_when_seen=None):
    """페이지네이션. stop_when_seen(ids)를 주면 새 결과가 0인 페이지에서 멈춘다."""
    out, page = [], 1
    while page <= max_page:
        p = dict(params, page=page, size=15)
        d = api(kind, p)
        docs = d.get("documents") or []
        if not docs:
            break
        fresh = 0
        for doc in docs:
            if stop_when_seen is not None and doc["id"] in stop_when_seen:
                continue
            fresh += 1
            out.append(doc)
            if stop_when_seen is not None:
                stop_when_seen.add(doc["id"])
        if d["meta"].get("is_end"):
            break
        if stop_when_seen is not None and fresh == 0 and page >= 2:
            break
        page += 1
    return out

# ---------------------------------------------------------------- 동 경계
DONGS = json.load(open(os.path.join(BASE, "data", "dong-geo.json"), encoding="utf-8"))
DONG_NAMES = [d["n"] for d in DONGS]

def point_in_ring(x, y, ring):
    hit = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][1], ring[i][0]  # ring: [lat, lng]
        xj, yj = ring[j][1], ring[j][0]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            hit = not hit
        j = i
    return hit

def dong_of(lat, lng):
    for d in DONGS:
        for ring in d["rings"]:
            if point_in_ring(lng, lat, ring):
                return d["n"]
    return None

# 법정동 → 행정동 보조 매핑(경계 판정 실패 시)
BEOP_TO_HAENG = {
    "광명동": None, "철산동": None, "하안동": None,  # 여러 행정동에 걸침 → 미사용
    "소하동": "소하1동", "일직동": "일직동", "학온동": "학온동",
    "노온사동": "학온동", "가학동": "학온동", "옥길동": "소하2동",
}

def dong_from_address(addr):
    m = re.search(r"광명시\s+(\S+?)(?:동|\d가)\b", addr or "")
    if not m:
        return None
    beop = m.group(1) + "동"
    for d in DONGS:
        if d["n"] == beop:
            return d["n"]
    return BEOP_TO_HAENG.get(beop)

ANCHORS = [(d["clat"], d["clng"], d["n"]) for d in DONGS] + [
    (37.4766, 126.8646, "철산역"), (37.4792, 126.8580, "광명사거리"),
    (37.4166, 126.8847, "광명역"), (37.4560, 126.8800, "하안사거리"),
]

def is_gm(doc):
    a = (doc.get("road_address_name") or "") + " " + (doc.get("address_name") or "")
    return "광명시" in a

def addr_of(doc):
    return doc.get("road_address_name") or doc.get("address_name") or ""

def phone_of(doc):
    p = (doc.get("phone") or "").strip()
    return p or None

def cat_tail(doc):
    parts = [x.strip() for x in (doc.get("category_name") or "").split(">")]
    return parts[-1] if parts else ""

def year_of(name):
    return None

# ---------------------------------------------------------------- 수집: 병의원·약국
def collect_health():
    got = {}
    for code, label in (("HP8", "병원"), ("PM9", "약국")):
        seen = set()
        for lat, lng, _ in ANCHORS:
            docs = pages("category", {
                "category_group_code": code, "x": lng, "y": lat,
                "radius": 2500, "sort": "distance"}, max_page=20, stop_when_seen=seen)
            for doc in docs:
                if is_gm(doc):
                    got.setdefault(doc["id"], doc)
    return got

# ---------------------------------------------------------------- 수집: 키워드
CARE_KW = [
    ("방문요양", "방문요양"), ("방문목욕", "방문목욕"), ("주야간보호", "주야간보호"),
    ("노인요양원", "노인요양"), ("노인복지관", "노인복지관"), ("재가노인지원센터", "재가노인지원"),
    ("지역아동센터", "지역아동센터"), ("다함께돌봄", "다함께돌봄"), ("아이돌봄", "아이돌봄"),
    ("장애인주간보호", "장애인주간보호"), ("장애인활동지원", "장애인활동지원"),
    ("장애인복지관", "장애인복지관"), ("종합사회복지관", "종합사회복지관"),
    ("치매지원센터", "치매지원"), ("가족센터", "가족지원"), ("공동육아", "공동육아"),
    ("돌봄", "돌봄"), ("요양보호사", "요양보호"),
]

REPAIR_KW = [
    ("집수리", "집수리"), ("설비", "설비"), ("방충망", "방충망"), ("도배", "도배·장판"),
    ("장판", "도배·장판"), ("입주청소", "입주청소"), ("청소업체", "청소"), ("열쇠", "열쇠·도어락"),
    ("누수", "누수탐지"), ("보일러", "보일러"), ("전기수리", "전기수리"), ("창호", "창호·샤시"),
    ("싱크대", "싱크대"), ("이사", "이사·용달"), ("곰팡이", "곰팡이·결로"),
]

def collect_keyword(kws, prefix="광명"):
    got = {}
    for kw, _label in kws:
        seen = set()
        docs = pages("keyword", {"query": "%s %s" % (prefix, kw),
                                 "x": 126.8632, "y": 37.4483, "radius": 20000,
                                 "sort": "distance"}, max_page=3, stop_when_seen=seen)
        for doc in docs:
            if is_gm(doc):
                got.setdefault(doc["id"], doc)
    return got

# ---------------------------------------------------------------- 수집: 동네가게
SHOP_CATS = [("FD6", "음식점", 14), ("CE7", "카페", 7), ("MT1", "마트", 4)]

def collect_shops():
    got = {}
    for lat, lng, dname in ANCHORS[:19]:
        for code, _label, take in SHOP_CATS:
            docs = pages("category", {
                "category_group_code": code, "x": lng, "y": lat,
                "radius": 1200, "sort": "distance"}, max_page=2)
            n = 0
            for doc in docs:
                if not is_gm(doc):
                    continue
                if doc["id"] in got:
                    continue
                got[doc["id"]] = doc
                n += 1
                if n >= take:
                    break
    return got

# ---------------------------------------------------------------- 수집: 해봄 사경단체
def norm(s):
    return re.sub(r"[\s\(\)\[\]\{\}\.,·\-_/&'\"]", "", (s or "")).lower()

def collect_haebom():
    hb = json.load(open(f"{ROOT}/livinglab/haebom-기업정보-전체.json", encoding="utf-8"))
    out = []
    for org in hb["organizations"]:
        name = org["name"].strip()
        dong = org["region"]["name"]
        rec = {
            "org": org, "name": name, "dong": dong,
            "lat": org["location"]["lat"], "lng": org["location"]["lng"],
            "matched": None,
        }
        if org.get("location", {}).get("precision") == "exact" and org["location"].get("lat"):
            rec["lat"], rec["lng"] = org["location"]["lat"], org["location"]["lng"]
        try:
            docs = pages("keyword", {"query": name, "x": 126.8632, "y": 37.4483,
                                            "radius": 20000, "sort": "distance"}, max_page=1)
        except SystemExit:
            docs = []
        best = None
        for doc in docs:
            if not is_gm(doc):
                continue
            a, b = norm(doc["place_name"]), norm(name)
            if a == b:
                best = doc
                break
            if b and (b in a or a in b) and len(a) >= 3:
                best = best or doc
        if best:
            rec["matched"] = best
            rec["lat"] = float(best["y"])
            rec["lng"] = float(best["x"])
            rec["dong"] = dong_of(rec["lat"], rec["lng"]) or dong or dong_from_address(addr_of(best)) or dong
        out.append(rec)
    return out

# ---------------------------------------------------------------- 조립
def main():
    health = collect_health()
    care_docs = collect_keyword(CARE_KW)
    repair_docs = collect_keyword(REPAIR_KW)
    shops = collect_shops()
    haebom = collect_haebom()

    places = []
    stats = {"health": 0, "care": 0, "repair": 0, "shop": 0, "se": 0,
             "se_matched": 0, "se_unmatched": 0, "opened_at": 0, "total": 0,
             "by_dong": {}, "by_sub": {}}

    # 해봄 기관 이름 — 돌봄 키워드 결과에서 사경단체와 중복되는 상호는 care로 둔다.
    used_ids = set()

    def dong_for(doc):
        lat, lng = float(doc["y"]), float(doc["x"])
        return dong_of(lat, lng) or dong_from_address(addr_of(doc)) or "미분류"

    def add(doc, category, sub, source, verified=True, extra_features=None, summary=None):
        if doc["id"] in used_ids:
            return None
        used_ids.add(doc["id"])
        nm = doc["place_name"].strip()
        feats = []
        if doc.get("category_name"):
            tail = cat_tail(doc)
            if tail and tail != sub:
                feats.append(tail)
        if phone_of(doc):
            feats.append("전화 문의")
        if source.startswith("haebom"):
            feats.append("사경단체")
        for f in (extra_features or []):
            if f and f not in feats:
                feats.append(f)
        rec = {
            "id": "k" + doc["id"],
            "name": nm,
            "category": category,
            "sub_category": sub,
            "dong": dong_for(doc),
            "address": addr_of(doc),
            "lat": round(float(doc["y"]), 6),
            "lng": round(float(doc["x"]), 6),
            "phone": phone_of(doc),
            "opened_at": None,
            "features": feats[:6],
            "summary": summary or "",
            "kakao_url": doc.get("place_url") or "",
            "source": source,
            "verified": bool(verified),
        }
        places.append(rec)
        return rec

    # 1) 건강·의료
    for pid, doc in health.items():
        tail = cat_tail(doc)
        if "동물" in tail or "동물" in (doc.get("place_name") or ""):
            continue  # 반려동물 병원·약국은 사람 건강·의료가 아니므로 제외
        sub = "약국" if doc.get("category_group_code") == "PM9" or tail == "약국" else (tail or "병의원")
        r = add(doc, "health", sub, "kakao")
        if r:
            r["summary"] = "%s · %s" % (sub, addr_of(doc).split(" ", 2)[-1]) if addr_of(doc) else sub
            stats["health"] += 1

    # 2) 돌봄
    for pid, doc in care_docs.items():
        if pid in used_ids:
            continue
        label = ""
        txt = (doc.get("place_name") or "") + " " + (doc.get("category_name") or "")
        for kw, lb in CARE_KW:
            if kw in txt:
                label = lb
                break
        r = add(doc, "care", label or "돌봄", "kakao")
        if r:
            r["summary"] = "%s · %s" % (label or "돌봄", addr_of(doc))
            stats["care"] += 1

    # 3) 집수리·청소
    for pid, doc in repair_docs.items():
        if pid in used_ids:
            continue
        label = ""
        txt = (doc.get("place_name") or "") + " " + (doc.get("category_name") or "")
        for kw, lb in REPAIR_KW:
            if kw in txt:
                label = lb
                break
        r = add(doc, "repair", label or "집수리", "kakao")
        if r:
            r["summary"] = "%s · %s" % (label or "집수리", addr_of(doc))
            stats["repair"] += 1

    # 4) 동네가게
    for pid, doc in shops.items():
        if pid in used_ids:
            continue
        code = doc.get("category_group_code")
        base = {"FD6": "음식점", "CE7": "카페", "MT1": "마트"}.get(code, "동네가게")
        tail = cat_tail(doc)
        r = add(doc, "shop", tail or base, "kakao",
                extra_features=["동네가게"])
        if r:
            r["summary"] = "%s · %s" % (tail or base, addr_of(doc))
            stats["shop"] += 1

    # 5) 사경단체(해봄)
    hb = json.load(open(f"{ROOT}/livinglab/haebom-기업정보-전체.json", encoding="utf-8"))
    for rec in haebom:
        org = rec["org"]
        sols = org["solutions"]
        sol_cats = []
        for s in sols:
            for c in s["categories"]:
                if c["label"] not in sol_cats:
                    sol_cats.append(c["label"])
        feats = [org["orgTypeLabel"]] + sol_cats[:3]
        summary = ""
        if sols:
            summary = sols[0]["summary"] or sols[0]["title"]
        if rec["matched"]:
            doc = rec["matched"]
            r = add(doc, "se", org["orgTypeLabel"], "haebom+kakao",
                    extra_features=feats + ["해봄 등록"],
                    summary=(org["name"] + " · " + (summary or org["orgTypeLabel"])))
            if r is None:
                # 같은 카카오 장소가 다른 분야(돌봄 등)로 이미 들어간 경우:
                # 사경단체 항목도 따로 남겨 분야별로 모두 보이게 한다.
                r = {
                    "id": "h" + org["id"][:8],
                    "name": org["name"],
                    "category": "se",
                    "sub_category": org["orgTypeLabel"],
                    "dong": rec["dong"],
                    "address": addr_of(doc),
                    "lat": round(float(doc["y"]), 6),
                    "lng": round(float(doc["x"]), 6),
                    "phone": phone_of(doc),
                    "opened_at": None,
                    "features": feats[:4] + ["해봄 등록"],
                    "summary": org["name"] + " · " + (summary or org["orgTypeLabel"]),
                    "kakao_url": doc.get("place_url") or "",
                    "haebom_url": org["detailUrl"],
                    "source": "haebom+kakao",
                    "verified": True,
                }
                places.append(r)
            r["kakao_url"] = doc.get("place_url") or org["detailUrl"]
            r["haebom_url"] = org["detailUrl"]
            stats["se_matched"] += 1
        else:
            r = {
                "id": "h" + org["id"][:8],
                "name": org["name"],
                "category": "se",
                "sub_category": org["orgTypeLabel"],
                "dong": rec["dong"],
                "address": "",
                "lat": round(float(rec["lat"]), 6),
                "lng": round(float(rec["lng"]), 6),
                "phone": None,
                "opened_at": None,
                "features": feats[:5] + ["동 대표좌표"],
                "summary": (org["name"] + " · " + (summary or org["orgTypeLabel"])),
                "kakao_url": "",
                "haebom_url": org["detailUrl"],
                "source": "haebom",
                "verified": False,
            }
            places.append(r)
            stats["se_unmatched"] += 1
        stats["se"] += 1

    for p in places:
        stats["by_dong"][p["dong"]] = stats["by_dong"].get(p["dong"], 0) + 1
        stats["by_sub"][p["sub_category"]] = stats["by_sub"].get(p["sub_category"], 0) + 1
        if p.get("opened_at"):
            stats["opened_at"] += 1
    stats["total"] = len(places)
    stats["api_calls"] = dict(CALLS)
    stats["collected_at"] = time.strftime("%Y-%m-%d %H:%M")

    for p in places:
        p.setdefault("haebom_url", None)
    places.sort(key=lambda p: (["health", "care", "repair", "shop", "se"].index(p["category"]),
                               p["dong"], p["name"]))

    # 이미 조사해 둔 개업일자(opened_at)는 재수집 때도 유지한다.
    prev_path = os.path.join(BASE, "data", "places.json")
    if os.path.exists(prev_path):
        try:
            prev = {x["id"]: x.get("opened_at") for x in json.load(open(prev_path, encoding="utf-8"))}
            for p in places:
                if not p.get("opened_at") and prev.get(p["id"]):
                    p["opened_at"] = prev[p["id"]]
        except Exception:  # noqa: BLE001
            pass
    stats["opened_at"] = len([p for p in places if p.get("opened_at")])

    with open(os.path.join(BASE, "data", "places.json"), "w", encoding="utf-8") as f:
        json.dump(places, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(BASE, "data", "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)

    print(json.dumps({k: v for k, v in stats.items() if k not in ("by_dong", "by_sub")},
                     ensure_ascii=False, indent=1))
    print("size: %.0f KB" % (os.path.getsize(os.path.join(BASE, "data", "places.json")) / 1024))
    print("dong:", json.dumps(stats["by_dong"], ensure_ascii=False))
    top = sorted(stats["by_sub"].items(), key=lambda x: -x[1])[:25]
    print("sub:", json.dumps(top, ensure_ascii=False))

if __name__ == "__main__":
    main()
