#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 「온가게」 시안 데이터 추출·병합.

입력
  data/raw/ongage-cos.json   온가게 시안(claude.ai artifact) 내부 COS 배열 210행
                             [이름, 유형, 동, 소개, 누리집, 분야, 하는 일, 가치, 주소, 출처]
  data/places.json           기존 생활지도 장소(사경단체 91곳 포함)
  data/dong-geo.json         19개 행정동 경계
  .env.kakao                 KAKAO_REST_KEY (지오코딩에만 사용, 결과물에 남기지 않음)

출력
  data/ongage.json           온가게 데이터(생활 분야·이야기·주소·좌표·연결된 장소 id)
  data/places.json           온가게 항목을 사경단체(se)로 병합(중복 제거)
  data/stats.json            집계 갱신
  data/ongage-merge-report.json  병합 결과 기록

실행
  python3 scripts/ongage.py            # 캐시 사용
  python3 scripts/ongage.py --fresh    # 카카오 API 다시 호출
"""
import json
import hashlib
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(BASE, ".cache", "kakao-og")
os.makedirs(CACHE, exist_ok=True)
FRESH = "--fresh" in sys.argv
CALLS = {"live": 0, "cache": 0}

# ---------------------------------------------------------------- 카카오 로컬
def load_key():
    with open(os.path.join(BASE, ".env.kakao"), encoding="utf-8") as f:
        for line in f:
            if line.strip().startswith("KAKAO_REST_KEY="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("KAKAO_REST_KEY 없음: issuljido/.env.kakao 를 확인하세요")


KEY = load_key()


def api(kind, params):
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
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.load(r)
            CALLS["live"] += 1
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            time.sleep(0.05)
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.7 * (attempt + 1))
    print("  ! 카카오 호출 실패 %s %s (%s)" % (kind, params, last), file=sys.stderr)
    return {"documents": []}


# ---------------------------------------------------------------- 이름 정규화
LEGAL = ["주식회사", "유한회사", "사단법인", "재단법인", "㈜", "(주)", "(사)"]


def norm(s):
    return re.sub(r"[\s\(\)\[\]\{\}\.,·\-_/&'\"’“”]", "", (s or "")).lower()


def key(s):
    t = re.sub(r"\(.*?\)", "", s or "")
    for w in LEGAL:
        t = t.replace(w, "")
    return norm(t)


# ---------------------------------------------------------------- 동 경계
DONGS = json.load(open(os.path.join(BASE, "data", "dong-geo.json"), encoding="utf-8"))
BEOP_TO_HAENG = {
    "소하동": "소하1동", "일직동": "일직동", "학온동": "학온동",
    "노온사동": "학온동", "가학동": "학온동", "옥길동": "소하2동",
    "광명동": None, "철산동": None, "하안동": None,
}


def point_in_ring(x, y, ring):
    hit = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][1], ring[i][0]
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


def dong_from_address(addr):
    m = re.search(r"광명시\s+(\S+?)(?:동|로|길)", addr or "")
    if not m:
        return None
    seg = m.group(1) + ("동" if "동" not in m.group(1) else "")
    if seg in BEOP_TO_HAENG and BEOP_TO_HAENG[seg]:
        return BEOP_TO_HAENG[seg]
    return None


# 온가게 시안의 권역 좌표(약도 기준) — 주소를 못 찾은 곳의 '동 대표 좌표'
AREAS = {"광명동": (37.4765, 126.8525), "철산동": (37.4803, 126.8678),
         "하안동": (37.4625, 126.8759), "소하동": (37.4355, 126.8870),
         "일직동": (37.4211, 126.8814), "학온동": (37.4304, 126.8542),
         "옥길동": (37.4680, 126.8260)}


def area_of(d):
    if not d:
        return ""
    if re.search(r"노온사동|가학동|학온동", d):
        return "학온동"
    a = re.sub(r"\d+동$", "동", d)
    return a if a in AREAS else ""


def admin_dong(legal, lat, lng, addr):
    if lat and lng:
        d = dong_of(lat, lng)
        if d:
            return d
    d = dong_from_address(addr)
    if d:
        return d
    if legal in [x["n"] for x in DONGS]:
        return legal
    if legal in AREAS:
        a = AREAS[legal]
        d = dong_of(a[0], a[1])
        if d:
            return d
    return BEOP_TO_HAENG.get(legal) or "미분류"


# ---------------------------------------------------------------- 1) 시안 데이터
RAW = json.load(open(os.path.join(BASE, "data", "raw", "ongage-cos.json"), encoding="utf-8"))
GROUPS_SRC = {
    "먹거리": ["먹거리"],
    "돌봄·건강": ["돌봄", "건강·의료", "고립·관계"],
    "교육·문화": ["교육", "문화·여가"],
    "환경·생활": ["환경", "주거", "안전", "교통·이동"],
    "일·디지털": ["일자리·창업", "디지털·정보격차", "권익·법률·행정"],
    "그 밖에": ["기타"],
}
GROUPS = list(GROUPS_SRC.keys())

recs, dropped = [], []
by_key = {}
for idx, a in enumerate(RAW):
    name, typ, dong, desc, home, tags, works, story, addr, src = a
    k = key(name)
    rec = {
        "name": name.strip(), "type": typ, "legal_dong": dong,
        "area": area_of(dong), "desc": desc, "home": home,
        "tags": [t for t in tags.split("|") if t],
        "works": [w for w in works.split("|") if w],
        "story": story, "addr": addr, "src": src, "raw_index": idx,
    }
    rec["groups"] = [g for g in GROUPS if any(t in GROUPS_SRC[g] for t in rec["tags"])] or ["그 밖에"]
    if k in by_key:
        # 같은 업체가 두 줄로 들어온 경우(예: 이티랩, 한국건물위생관리) 한 곳으로 합친다.
        prev = by_key[k]
        dropped.append({"name": name, "raw_index": idx, "merged_into": prev["name"]})
        for g in rec["groups"]:
            if g not in prev["groups"]:
                prev["groups"].append(g)
        for w in rec["works"]:
            if w not in prev["works"]:
                prev["works"].append(w)
        for t in rec["tags"]:
            if t not in prev["tags"]:
                prev["tags"].append(t)
        if len(desc or "") > len(prev["desc"] or ""):
            prev["desc"] = desc
        if not prev["addr"] and addr:
            prev["addr"] = addr
        if not prev["home"] and home:
            prev["home"] = home
        if not prev["legal_dong"] and dong:
            prev["legal_dong"] = dong
        if not prev["story"] and story:
            prev["story"] = story
        continue
    by_key[k] = rec
    recs.append(rec)

# ---------------------------------------------------------------- 2) 지오코딩
def geocode_addr(addr):
    q = addr if addr.startswith("경기") else ("경기 " + addr)
    d = api("address", {"query": q, "size": 1})
    for doc in d.get("documents") or []:
        return float(doc["y"]), float(doc["x"])
    return None


def geocode_name(name):
    q = re.sub(r"\(.*?\)", " ", name)
    for w in LEGAL:
        q = q.replace(w, "")
    q = "광명 " + re.sub(r"\s+", " ", q).strip()
    d = api("keyword", {"query": q, "x": 126.8632, "y": 37.4483,
                        "radius": 20000, "size": 5, "sort": "distance"})
    nk = key(name)
    best = None
    for doc in d.get("documents") or []:
        a = (doc.get("road_address_name") or "") + " " + (doc.get("address_name") or "")
        if "광명시" not in a:
            continue
        pk = key(doc["place_name"])
        if pk == nk:
            return float(doc["y"]), float(doc["x"]), doc
        if len(pk) >= 4 and len(nk) >= 4 and (pk in nk or nk in pk):
            best = best or doc
    if best:
        return float(best["y"]), float(best["x"]), best
    return None


geo = {"addr": 0, "name": 0, "none": 0}
for r in recs:
    hit = geocode_addr(r["addr"]) if r["addr"] else None
    if hit:
        r["lat"], r["lng"], r["geo"] = round(hit[0], 6), round(hit[1], 6), "addr"
        geo["addr"] += 1
        continue
    hit = geocode_name(r["name"])
    if hit:
        r["lat"], r["lng"], r["geo"] = round(hit[0], 6), round(hit[1], 6), "name"
        r["kakao_url"] = hit[2].get("place_url") or ""
        r["phone"] = (hit[2].get("phone") or "").strip() or None
        if not r["addr"]:
            r["addr"] = hit[2].get("road_address_name") or hit[2].get("address_name") or ""
        geo["name"] += 1
        continue
    r["geo"] = "none"
    geo["none"] += 1

# 동 대표 좌표: 권역 중심에서 조금씩 흩어 겹침을 줄인다(표시용 근사 좌표).
none_list = [r for r in recs if r["geo"] == "none"]
for n, r in enumerate(none_list):
    base = AREAS.get(r["area"]) or AREAS.get(r["legal_dong"]) or (37.4483, 126.8632)
    ang = (n * 137.508) * math.pi / 180.0
    rad = 0.00045 + 0.00011 * (n % 7)
    r["lat"] = round(base[0] + rad * math.sin(ang), 6)
    r["lng"] = round(base[1] + rad * math.cos(ang), 6)
    r["approx"] = True

for r in recs:
    r["dong"] = admin_dong(r["legal_dong"], r.get("lat"), r.get("lng"), r["addr"])
    r["approx"] = bool(r.get("approx"))

# ---------------------------------------------------------------- 3) 기존 91곳과 병합
places = json.load(open(os.path.join(BASE, "data", "places.json"), encoding="utf-8"))
places = [p for p in places if not str(p["id"]).startswith("o")]  # 이전 실행분 제거(재실행 대비)
se = [p for p in places if p["category"] == "se"]
seK = {}
for p in se:
    seK.setdefault(key(p["name"]), []).append(p)
used = set()
merge_log = []
for i, r in enumerate(recs):
    k = key(r["name"])
    cand = None
    if k in seK:
        for p in seK[k]:
            if p["id"] not in used:
                cand = p
                break
    if cand is None and len(k) >= 4:
        for sk, lst in seK.items():
            if len(sk) >= 4 and (sk == k or sk in k or k in sk):
                for p in lst:
                    if p["id"] not in used:
                        cand = p
                        break
                if cand:
                    break
    if cand:
        used.add(cand["id"])
        r["place_id"] = cand["id"]
        r["name"] = cand["name"]  # 지도에 이미 쓰는 이름을 유지
        r["matched"] = "existing"
        merge_log.append({"ongage": RAW[r["raw_index"]][0], "place": cand["name"], "id": cand["id"]})
    else:
        r["place_id"] = "o%03d" % i
        r["matched"] = "new"

# ---------------------------------------------------------------- 4) places.json 갱신
OG_FIELDS = ("type", "groups", "works", "story", "desc", "addr", "home", "src", "approx", "area", "legal_dong")
by_id = {p["id"]: p for p in places}
for r in recs:
    pid = r["place_id"]
    og = {"mark": True, "type": r["type"], "groups": r["groups"], "works": r["works"],
          "story": r["story"], "desc": r["desc"], "addr": r["addr"], "home": r["home"],
          "src": r["src"], "approx": r["approx"], "legal_dong": r["legal_dong"],
          "area": r["area"], "geo": r["geo"]}
    p = by_id.get(pid)
    if p:
        p["og"] = og
        if not p.get("address") and r["addr"]:
            p["address"] = r["addr"]
        continue
    feats = [r["type"]]
    if r["works"]:
        feats.append(r["works"][0])
    if r["approx"]:
        feats.append("동 대표좌표")
    else:
        feats.append("온가게")
    p = {
        "id": pid,
        "name": r["name"],
        "category": "se",
        "sub_category": r["type"],
        "dong": r["dong"],
        "address": r["addr"],
        "lat": r["lat"],
        "lng": r["lng"],
        "phone": r.get("phone"),
        "opened_at": None,
        "features": feats[:4],
        "summary": r["desc"],
        "kakao_url": r.get("kakao_url", ""),
        "haebom_url": None,
        "source": "ongage" + ("+kakao" if r["geo"] != "none" else ""),
        "verified": not r["approx"],
        "og": og,
    }
    places.append(p)
    by_id[pid] = p

# 사경단체 중 온가게 목록에 없는 곳도 분야를 추정해 온가게 뷰에서 빠지지 않게 한다.
for p in places:
    if p["category"] != "se" or p.get("og"):
        continue
    txt = (p["name"] + " " + " ".join(p.get("features", [])) + " " + (p.get("summary") or ""))
    guess = "그 밖에"
    if re.search(r"돌봄|요양|복지|아동|노인|장애|보육|방문", txt):
        guess = "돌봄·건강"
    elif re.search(r"교육|강사|학교|문화|예술|공예|음악|공연", txt):
        guess = "교육·문화"
    elif re.search(r"먹거리|식품|반찬|도시락|커피|식당|음식|농", txt):
        guess = "먹거리"
    elif re.search(r"환경|청소|재활용|에너지|정원|수리|주거", txt):
        guess = "환경·생활"
    elif re.search(r"일자리|마케팅|디자인|컨설팅|정보|디지털|법률", txt):
        guess = "일·디지털"
    p["og"] = {"mark": False, "type": p["sub_category"], "groups": [guess], "works": [],
               "story": "", "desc": p.get("summary", ""), "addr": p.get("address", ""),
               "home": "", "src": "issuljido", "approx": not p.get("verified", True),
               "legal_dong": "", "area": "", "geo": "existing"}

order = ["health", "care", "repair", "shop", "se"]
places.sort(key=lambda p: (order.index(p["category"]), p["dong"], p["name"]))

# ---------------------------------------------------------------- 5) 통계·출력
stats = json.load(open(os.path.join(BASE, "data", "stats.json"), encoding="utf-8"))
sev = [p for p in places if p["category"] == "se"]
stats["se"] = len(sev)
stats["total"] = len(places)
stats["by_dong"] = {}
stats["by_sub"] = {}
stats["opened_at"] = len([p for p in places if p.get("opened_at")])
for p in places:
    stats["by_dong"][p["dong"]] = stats["by_dong"].get(p["dong"], 0) + 1
    stats["by_sub"][p["sub_category"]] = stats["by_sub"].get(p["sub_category"], 0) + 1
stats["category"] = {c: len([p for p in places if p["category"] == c]) for c in order}
stats["ongage"] = {
    "total": len(recs), "raw_total": len(RAW), "merged_duplicate": len(dropped),
    "matched_existing": len([r for r in recs if r["matched"] == "existing"]),
    "new": len([r for r in recs if r["matched"] == "new"]),
    "geo": geo,
    "groups": {g: len([r for r in recs if g in r["groups"]]) for g in GROUPS},
    "by_dong": {},
    "stories": len([r for r in recs if r["story"]]),
}
for r in recs:
    stats["ongage"]["by_dong"][r["dong"]] = stats["ongage"]["by_dong"].get(r["dong"], 0) + 1

with open(os.path.join(BASE, "data", "places.json"), "w", encoding="utf-8") as f:
    json.dump(places, f, ensure_ascii=False, separators=(",", ":"))

ongage = {
    "updated": time.strftime("%Y-%m-%d"),
    "groups": GROUPS,
    "group_tags": GROUPS_SRC,
    "types": json.load(open(os.path.join(BASE, "data", "raw", "ongage-types.json"), encoding="utf-8")),
    "survey": json.load(open(os.path.join(BASE, "data", "raw", "ongage-survey.json"), encoding="utf-8")),
    "marks": json.load(open(os.path.join(BASE, "data", "raw", "ongage-marks.json"), encoding="utf-8")),
    "counts": stats["ongage"],
    "places": [{"id": r["place_id"], "name": r["name"], "type": r["type"], "dong": r["dong"],
                "legal_dong": r["legal_dong"], "area": r["area"], "groups": r["groups"],
                "works": r["works"], "story": r["story"], "desc": r["desc"], "addr": r["addr"],
                "home": r["home"], "src": r["src"], "approx": r["approx"], "geo": r["geo"]}
               for r in recs],
}
with open(os.path.join(BASE, "data", "ongage.json"), "w", encoding="utf-8") as f:
    json.dump(ongage, f, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(BASE, "data", "stats.json"), "w", encoding="utf-8") as f:
    json.dump(stats, f, ensure_ascii=False, indent=1)
with open(os.path.join(BASE, "data", "ongage-merge-report.json"), "w", encoding="utf-8") as f:
    json.dump({"dropped": dropped, "matched": merge_log,
               "totals": {k: v for k, v in stats["ongage"].items() if k != "by_dong"}},
              f, ensure_ascii=False, indent=1)

print(json.dumps({k: v for k, v in stats["ongage"].items() if k != "by_dong"}, ensure_ascii=False, indent=1))
print("places 총 %d · 사경단체(온가게 포함) %d · 신규 %d" %
      (len(places), len(sev), stats["ongage"]["new"]))
print("api", CALLS)
