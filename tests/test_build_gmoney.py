#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build.py 가 광명사랑화폐 정보를 넣어 index.html 을 만드는지 확인한다.

실제 배포본은 건드리지 않고 임시 폴더에 build.py·parts·data 를 복사해 돌린다.
실행
    python3 -m unittest discover -s tests -p "test_*.py" -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REST_KEY = "d6d485c9b3903c9120374e3612bf4e9f"


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="issuljido-build-")
        shutil.copy(os.path.join(ROOT, "build.py"), self.tmp)
        shutil.copytree(os.path.join(ROOT, "parts"), os.path.join(self.tmp, "parts"))
        os.makedirs(os.path.join(self.tmp, "data"))
        for name in ("places.json", "stats.json", "dong-geo.json", "ongage.json"):
            shutil.copy(os.path.join(ROOT, "data", name), os.path.join(self.tmp, "data", name))
        # build.py 가 설문 3종의 시트 연결(survey-store.js)까지 확인한다.
        shutil.copy(os.path.join(ROOT, "survey-store.js"), self.tmp)
        for name in ("survey.html", "citizen-survey.html", "org-survey.html"):
            shutil.copy(os.path.join(ROOT, name), self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _build(self):
        return subprocess.run([sys.executable, "build.py"], cwd=self.tmp,
                              capture_output=True, text=True, timeout=300)

    def _write_gmoney(self, doc):
        with open(os.path.join(self.tmp, "data", "gmoney.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))

    def _html(self):
        with open(os.path.join(self.tmp, "index.html"), encoding="utf-8") as f:
            return f.read()

    def test_build_without_gmoney_file(self):
        res = self._build()
        self.assertEqual(res.returncode, 0, res.stderr)
        html = self._html()
        self.assertIn('"gmoneyMeta":{"total":0,"matched":', html)
        self.assertIn("이쓸지도", html)
        self.assertNotIn(REST_KEY, html)

    def test_build_with_gmoney_data(self):
        places = json.load(open(os.path.join(self.tmp, "data", "places.json"), encoding="utf-8"))
        marked = places[0]["name"]
        places[0]["gmoney"] = True
        places[0]["gmoney_type"] = "치과 · 치과"
        with open(os.path.join(self.tmp, "data", "places.json"), "w", encoding="utf-8") as f:
            json.dump(places, f, ensure_ascii=False, separators=(",", ":"))
        self._write_gmoney({"updated": "2026-12-12T03:00:00+09:00", "std_date": "2026-12-11",
                            "counts": {"active": 4210}, "places": [{"n": "가", "t": "나", "a": "",
                                                                    "y": 37.48, "x": 126.86, "d": "광명1동"}]})
        res = self._build()
        self.assertEqual(res.returncode, 0, res.stderr)
        html = self._html()
        expected = len([p for p in places if p.get("gmoney")])
        self.assertIn('"gmoneyMeta":{"total":4210,"matched":%d' % expected, html)
        self.assertIn('"gmoney":true', html)
        # 가맹점 목록 자체는 index.html 에 넣지 않는다(지도 레이어가 켜질 때만 받아 간다).
        self.assertNotIn('"places":[{"n":"가"', html)
        self.assertIn(marked, html)

    def test_gmoney_ui_is_wired(self):
        self._write_gmoney({"counts": {"active": 10}, "places": []})
        self.assertEqual(self._build().returncode, 0)
        html = self._html()
        for frag in ("chip-gmoney", "gmoneyBtnOg", "data/gmoney.json", "광명사랑화폐", "gmoney-q"):
            self.assertIn(frag, html)

    def test_ambiguous_place_is_marked_but_not_matched(self):
        places = json.load(open(os.path.join(self.tmp, "data", "places.json"), encoding="utf-8"))
        target = next(p for p in places if not p.get("gmoney"))
        target["gmoney_ambiguous"] = True
        target["gmoney_note"] = "유사 가맹점 후보: 봄빛약국(경기 광명시 오리로 940)"
        with open(os.path.join(self.tmp, "data", "places.json"), "w", encoding="utf-8") as f:
            json.dump(places, f, ensure_ascii=False, separators=(",", ":"))
        self._write_gmoney({"counts": {"active": 10}, "collected": "2026-12-13", "places": []})
        self.assertEqual(self._build().returncode, 0)
        html = self._html()
        matched = len([p for p in places if p.get("gmoney")])
        ambiguous = len([p for p in places if p.get("gmoney_ambiguous") and not p.get("gmoney")])
        self.assertIn('"gmoneyMeta":{"total":10,"matched":%d,"ambiguous":%d' % (matched, ambiguous), html)
        self.assertIn('"gmoney_ambiguous":true', html)
        self.assertIn("확인 필요", html)
        # 애매한 장소에는 가맹점 표시(gmoney:true)를 붙이지 않는다.
        self.assertNotIn('"gmoney":true,"gmoney_ambiguous"', html)


if __name__ == "__main__":
    unittest.main()
