#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 카카오맵 기반 생활지도 빌더.

입력
  data/places.json    수집된 장소(스키마: id…verified)
  data/stats.json     수집 통계
  data/dong-geo.json  광명시 19개 행정동 경계([[lat,lng]…])
  data/gmoney.json    광명사랑화폐 가맹점(없으면 지도 레이어를 숨긴다)
  parts/head.html, parts/body.html, parts/app.js

출력
  index.html          단일 파일 배포본(외부 요청은 카카오 SDK와 타일뿐)

주의: 카카오 REST API 키는 절대 이 파일의 출력에 들어가지 않는다.
      JS 키(도메인 제한)만 index.html에 포함된다.
"""
import json
import math
import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))

places = json.load(open(f"{BASE}/data/places.json", encoding="utf-8"))
stats = json.load(open(f"{BASE}/data/stats.json", encoding="utf-8"))
dongs = json.load(open(f"{BASE}/data/dong-geo.json", encoding="utf-8"))
ongage = json.load(open(f"{BASE}/data/ongage.json", encoding="utf-8"))

# 광명사랑화폐 가맹점 — 목록 자체는 data/gmoney.json 으로 두고(지도 레이어가 켜질 때만
# 브라우저가 받아 간다), index.html 에는 건수만 넣어 파일이 무거워지지 않게 한다.
try:
    gmoney = json.load(open(f"{BASE}/data/gmoney.json", encoding="utf-8"))
except OSError:
    gmoney = {"counts": {}, "places": []}

# ---------------------------------------------------------------- 지도 투영
lngs, lats = [], []
for d in dongs:
    for ring in d["rings"]:
        for lat, lng in ring:
            lngs.append(lng)
            lats.append(lat)
lng_min, lng_max = min(lngs), max(lngs)
lat_min, lat_max = min(lats), max(lats)
lat_mid = (lat_min + lat_max) / 2
W, PAD = 660.0, 18.0
K = (W - 2 * PAD) / ((lng_max - lng_min) * math.cos(math.radians(lat_mid)))
H = (lat_max - lat_min) * K + 2 * PAD

def proj(lng, lat):
    x = (lng - lng_min) * math.cos(math.radians(lat_mid)) * K + PAD
    y = (lat_max - lat) * K + PAD
    return round(x, 1), round(y, 1)

def ring_area(pts):
    a = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        a += x1 * y2 - x2 * y1
    return a / 2

def centroid(pts):
    a = cx = cy = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        cr = x1 * y2 - x2 * y1
        a += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    if abs(a) < 1e-9:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    a *= 0.5
    return cx / (6 * a), cy / (6 * a)

out_dongs = []
for d in dongs:
    paths, best = [], None
    for ring in d["rings"]:
        pts = [proj(lng, lat) for lat, lng in ring]
        paths.append("M" + " L".join(f"{x} {y}" for x, y in pts) + "Z")
        a = abs(ring_area(pts))
        if best is None or a > best[0]:
            best = (a, centroid(pts))
    cx, cy = best[1]
    out_dongs.append({
        "n": d["n"], "c": d["c"], "path": " ".join(paths),
        "cx": round(cx, 1), "cy": round(cy, 1),
        # Leaflet 보조 지도에서 동 경계를 그릴 때 쓴다(위경도, 소수 5자리).
        "rings": [[[round(la, 5), round(ln, 5)] for la, ln in ring] for ring in d["rings"]],
    })

# 라벨/버블 위치를 동 이름 길이에 맞춰 보정하지 않고, 데이터가 준 중심점을 쓴다.

meta = {
    "collected": "2026.12",
    "total": len(places),
    "openedCount": len([p for p in places if p.get("opened_at")]),
    "center": {"lat": round((lat_min + lat_max) / 2, 6), "lng": round((lng_min + lng_max) / 2, 6)},
    "bounds": {"south": round(lat_min, 6), "west": round(lng_min, 6),
               "north": round(lat_max, 6), "east": round(lng_max, 6)},
    "counts": {
        "health": len([p for p in places if p["category"] == "health"]),
        "care": len([p for p in places if p["category"] == "care"]),
        "repair": len([p for p in places if p["category"] == "repair"]),
        "shop": len([p for p in places if p["category"] == "shop"]),
        "se": len([p for p in places if p["category"] == "se"]),
    },
    "ongage": {"total": ongage["counts"]["total"], "matched": ongage["counts"]["matched_existing"],
                "new": ongage["counts"]["new"], "groups": ongage["counts"]["groups"]},
    "gmoney": {
        "total": int((gmoney.get("counts") or {}).get("active") or 0),
        "matched": len([p for p in places if p.get("gmoney")]),
        # 이름·주소만으로 단정할 수 없어 '확인 필요'로만 표시한 장소(필터에는 섞지 않는다).
        "ambiguous": len([p for p in places if p.get("gmoney_ambiguous") and not p.get("gmoney")]),
        "updated": gmoney.get("updated"),
        "stdDate": gmoney.get("std_date") or "",
        "collected": gmoney.get("collected") or "",
    },
}

DATA = {"meta": meta, "places": places, "dongs": out_dongs, "ongage": ongage,
        "gmoneyMeta": meta["gmoney"], "stats": {
    k: v for k, v in stats.items() if k in ("health", "care", "repair", "shop", "se",
                                            "se_matched", "se_unmatched", "opened_at", "total")
}}

# 서버 저장 연동 자리 — data/config.json 의 값만 채우면 시트(Apps Script)나 팀 서버로 전환된다.
try:
    config_raw = json.load(open(f"{BASE}/data/config.json", encoding="utf-8"))
except (OSError, ValueError):
    config_raw = {}
# 로그인 설정 — 값만 넣으면 켜진다(코드 수정 없이).
#   google_client_id  비어 있으면 구글 버튼은 '설정 후 이용'만 안내한다.
#   kakao_js_key      카카오 JS 키(도메인 제한, 지도 SDK와 같은 키) — 공개되어도 되는 값.
#   kakao_redirect_uri 비어 있으면 현재 페이지 origin+pathname 을 쓴다.
CONFIG = {
    "sheet_endpoint": str(config_raw.get("sheet_endpoint") or ""),
    "api_base_url": str(config_raw.get("api_base_url") or ""),
    "storage_mode": str(config_raw.get("storage_mode") or "local"),
    "google_client_id": str(config_raw.get("google_client_id") or ""),
    "kakao_js_key": str(config_raw.get("kakao_js_key") or ""),
    "kakao_redirect_uri": str(config_raw.get("kakao_redirect_uri") or ""),
}

head = open(f"{BASE}/parts/head.html", encoding="utf-8").read()
body = open(f"{BASE}/parts/body.html", encoding="utf-8").read()
app = open(f"{BASE}/parts/app.js", encoding="utf-8").read()

body = body.replace('viewBox="0 0 660 1013"', f'viewBox="0 0 {round(W)} {round(H, 1)}"')

# Leaflet 1.9.4(MIT) — 카카오 SDK를 못 쓸 때의 실제 도로 지도(OSM 타일) 보조 지도.
leaflet_css = open(f"{BASE}/parts/vendor/leaflet.css", encoding="utf-8").read()
leaflet_js = open(f"{BASE}/parts/vendor/leaflet.js", encoding="utf-8").read()
head = head.replace("<!--LEAFLET_CSS-->", "<style>\n" + leaflet_css + "\n</style>")

data_js = json.dumps(DATA, ensure_ascii=False, separators=(",", ":"))
config_js = json.dumps(CONFIG, ensure_ascii=False, separators=(",", ":"))
html = (head + body + "\n<script>\n" + leaflet_js + "\n</script>\n"
        + "<script>\nwindow.__ISSULJIDO_CONFIG__ = " + config_js + ";\n</script>\n"
        + "<script>\nwindow.__ISSULJIDO__ = " + data_js + ";\n</script>\n<script>\n" + app
        + "\n</script>\n</body>\n</html>\n")

out = f"{BASE}/index.html"
open(out, "w", encoding="utf-8").write(html)

# REST 키 노출 자체 점검
REST = "d6d485c9b3903c9120374e3612bf4e9f"
assert REST not in html, "REST API 키가 index.html에 포함되었습니다!"
assert "이쓸지도" in html, "브랜드 표기(온가게 이쓸지도)가 빠졌습니다."
assert "window.__ISSULJIDO_CONFIG__" in html, "저장 어댑터 설정(window.__ISSULJIDO_CONFIG__)이 빠졌습니다."
assert REST not in config_js, "REST API 키가 설정에 들어갔습니다!"

# 로그인·고객정보 시트 동기화 — 화면·설정·코드가 한쪽만 빠지면 빌드를 실패시킨다.
for frag in ("google_client_id", "kakao_js_key", "kakao_redirect_uri"):
    assert frag in config_js, f"로그인 설정({frag})이 index.html 설정에 없습니다!"
for frag in ("loginCard", "btnGoogle", "btnKakao", "btnSyncNow", "btnLogout", "authBadge", "custSync"):
    assert frag in html, f"로그인 화면 요소({frag})가 빠졌습니다!"
for frag in ("CUSTOMER_SYNC", "issuljido.auth.v1", "'customer'"):
    assert frag in html or frag in app, f"고객 동기화 코드({frag})가 빠졌습니다!"
# 설문·소식 저장(기존 기능)은 이번 변경에서 한 줄도 망가지면 안 된다.
for frag in ("function savedNote(", "function surveySheetPayload(", "STORE.save('survey'", "STORE.save('news'"):
    assert frag in app, f"기존 저장 코드({frag})가 손상되었습니다!"
if CONFIG["kakao_js_key"] and CONFIG["kakao_js_key"] in REST:
    raise SystemExit("kakao_js_key 에 REST API 키가 들어갔습니다!")

# 설문 3종도 같은 시트(있을지도_참여DB)로 보낸다 — 공통 저장 모듈이 빠지면 빌드를 실패시킨다.
assert os.path.exists(f"{BASE}/survey-store.js"), "survey-store.js(설문 공통 저장 모듈)가 없습니다!"
for page_name in ("survey.html", "citizen-survey.html", "org-survey.html"):
    page = open(f"{BASE}/{page_name}", encoding="utf-8").read()
    assert 'src="survey-store.js"' in page, f"{page_name} 에 설문 저장 모듈(survey-store.js)이 없습니다!"
    assert 'id="saveState"' in page, f"{page_name} 에 시트 저장 상태 안내(saveState)가 없습니다!"
    assert "question_id:" in page, f"{page_name} 이 시트 payload(question_id)를 만들지 않습니다!"
    assert "'store_survey'" not in page and '"store_survey"' not in page, \
        f"{page_name} 이 시트 앱스스크립트에 없는 type(store_survey)을 씁니다!"
assert "gifticonDrawContact" in open(f"{BASE}/citizen-survey.html", encoding="utf-8").read(), \
    "citizen-survey.html 의 JSON payload 에 기프티콘 추첨 연락처(gifticonDrawContact)가 빠졌습니다!"

print(f"wrote {out}: {len(html)/1024:.0f} KB · places={len(places)} · se={meta['counts']['se']} · "
      f"ongage={ongage['counts']['total']} · gmoney={meta['gmoney']['matched']}/{meta['gmoney']['total']} "
      f"(+확인필요 {meta['gmoney']['ambiguous']}) · "
      f"opened={meta['openedCount']} · viewBox={round(W)}x{round(H,1)} · "
      f"store={'sheet' if CONFIG['sheet_endpoint'] else ('api' if CONFIG['api_base_url'] else 'local')} · "
      f"login={'google+kakao' if CONFIG['google_client_id'] and CONFIG['kakao_js_key'] else ('kakao' if CONFIG['kakao_js_key'] else ('google' if CONFIG['google_client_id'] else 'off'))}")
