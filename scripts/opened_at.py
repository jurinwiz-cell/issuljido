#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""있을지도 — 개업일자(인허가일) 보완.

지방행정인허가 공개 데이터(localdata.go.kr / data.go.kr 파일데이터)는 로그인·인증키가
필요해 내려받을 수 없었다. 대신 인허가 정보를 공개 조회로 보여 주는 오픈체크(inhu.kr)의
검색 결과에서 상호 + '경기 광명시' 로 매칭해 인허가일을 가져온다(캐시 저장, 중단 후 재개).

사용
  python3 scripts/opened_at.py --limit 300     # 한 번에 300건까지 조회(캐시에 누적)
  python3 scripts/opened_at.py --apply         # 마지막에 places.json/stats.json 반영
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from html import unescape

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(BASE, ".cache", "inhu")
os.makedirs(CACHE, exist_ok=True)
UA = "Mozilla/5.0 (compatible; issuljido-datacollector/1.0)"

def fetch(q):
    key = re.sub(r"[^0-9a-zA-Z가-힣]", "_", q)[:80]
    fp = os.path.join(CACHE, key + ".html")
    if os.path.exists(fp):
        return open(fp, encoding="utf-8").read()
    url = "https://inhu.kr/search?" + urllib.parse.urlencode({"q": q, "status": "all"})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                html = r.read().decode("utf-8", "ignore")
            open(fp, "w", encoding="utf-8").write(html)
            time.sleep(0.3)
            return html
        except Exception:  # noqa: BLE001
            time.sleep(1.5 * (attempt + 1))
    return ""

ROW = re.compile(r'<a class="prow" href="(/permits/\d+)">(.*?)</a>', re.S)

def parse(html):
    out = []
    for m in ROW.finditer(html):
        pid, body = m.group(1), m.group(2)
        nm = re.search(r'class="prow-name">(.*?)</b>', body, re.S)
        cat = re.search(r'class="prow-cat">(.*?)</span>', body, re.S)
        whr = re.search(r'class="prow-where">(.*?)</span>', body, re.S)
        day = re.search(r'<i>인허가일</i><b>(.*?)</b>', body, re.S)
        st = re.search(r'class="badge[^"]*">(.*?)</span>', body, re.S)
        if not (nm and day):
            continue
        clean = lambda s: re.sub(r"<[^>]+>", "", unescape(s or "")).strip()
        out.append({
            "id": pid, "name": clean(nm.group(1)), "cat": clean(cat.group(1) if cat else ""),
            "where": clean(whr.group(1) if whr else ""), "date": clean(day.group(1)),
            "status": clean(st.group(1) if st else ""),
        })
    return out

def norm(s):
    return re.sub(r"[\s\(\)\[\]\{\}\.,·\-_/&'\"]", "", (s or "")).lower()

DATE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})")

def pick(rows, name, sub):
    cands = [r for r in rows if r["where"].startswith("경기 광명")]
    exact = [r for r in cands if norm(r["name"]) == norm(name)]
    if not exact:
        return None
    open_ = [r for r in exact if "정상" in r["status"]] or exact
    if len(open_) > 1 and sub:
        s = norm(sub)
        filt = [r for r in open_ if s and (s in norm(r["cat"]) or any(t in norm(r["cat"]) for t in [s[:2]] if len(s) >= 2))]
        if len(filt) >= 1:
            open_ = filt
    if len(open_) != 1:
        return None
    m = DATE.search(open_[0]["date"])
    if not m:
        return None
    return "%s-%s-%s" % m.groups()

def save(places):
    json.dump(places, open(os.path.join(BASE, "data", "places.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))


def main():
    limit = 10 ** 9
    workers = 3
    for i, a in enumerate(sys.argv):
        if a == "--limit":
            limit = int(sys.argv[i + 1])
        if a == "--workers":
            workers = int(sys.argv[i + 1])
    from concurrent.futures import ThreadPoolExecutor
    places = json.load(open(os.path.join(BASE, "data", "places.json"), encoding="utf-8"))
    order = {"shop": 0, "health": 1, "care": 2, "repair": 3}
    todo = [p for p in places if p["category"] != "se" and not p.get("opened_at")]
    todo = [p for p in todo if len(re.sub(r"\s+", " ", p["name"]).strip()) >= 2]
    todo.sort(key=lambda p: order.get(p["category"], 9))
    todo = todo[:limit]
    done = 0

    def work(p):
        html = fetch(re.sub(r"\s+", " ", p["name"]).strip())
        if not html:
            return None
        return pick(parse(html), p["name"], p["sub_category"])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for p, d in zip(todo, ex.map(work, todo)):
            done += 1
            if d:
                p["opened_at"] = d
            if done % 100 == 0:
                save(places)
                print("  … %d/%d (found %d)" % (done, len(todo),
                      len([x for x in places if x.get("opened_at")])), flush=True)

    save(places)
    found = len([x for x in places if x.get("opened_at")])
    print("queried %d, places with opened_at = %d / %d" % (done, found, len(places)))
    json.dump(places, open(os.path.join(BASE, "data", "places.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))

    st = json.load(open(os.path.join(BASE, "data", "stats.json"), encoding="utf-8"))
    st["opened_at"] = found
    st["opened_at_by_cat"] = {}
    for p in places:
        if p.get("opened_at"):
            st["opened_at_by_cat"][p["category"]] = st["opened_at_by_cat"].get(p["category"], 0) + 1
    json.dump(st, open(os.path.join(BASE, "data", "stats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
