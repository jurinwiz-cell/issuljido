#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""광명사랑화폐 가맹점 수집·매칭(scripts/sync_gmoney.py) 단위·모의 테스트.

실행
    cd issuljido && python3 -m unittest discover -s tests -p "test_*.py" -v

네트워크를 타지 않는다. 실제 API 대신 tests/fixtures/gmoney_sample.json 을 쓴다.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location("sync_gmoney", os.path.join(ROOT, "scripts", "sync_gmoney.py"))
gm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gm)


def load_fixture():
    with open(os.path.join(ROOT, "tests", "fixtures", "gmoney_sample.json"), encoding="utf-8") as f:
        return json.load(f)


def place(name, addr="", lat=None, lng=None, dong="", og=None, features=None, pid="t1"):
    p = {"id": pid, "name": name, "address": addr, "dong": dong,
         "lat": lat, "lng": lng, "features": features or [], "source": "test"}
    if og is not None:
        p["og"] = og
    return p


def merchant(name, addr="", lat=37.48, lng=126.86, typ="분식 · 분식", status="active"):
    return {"name": name, "type": typ, "addr": addr, "jibun": "", "tel": "",
            "lat": lat, "lng": lng, "dong": gm.dong_of(lat, lng), "status": status, "std_date": "2026-12-11"}


class TestNormalize(unittest.TestCase):
    def test_norm_name_strips_legal_and_space(self):
        self.assertEqual(gm.norm_name("(주)이티랩"), gm.norm_name("주식회사 이티랩"))
        self.assertEqual(gm.norm_name(" 배헌욱 치과의원 "), "배헌욱치과의원")
        self.assertEqual(gm.norm_name("광명공예협동조합"), gm.norm_name("광명공예 협동조합"))

    def test_base_name_drops_branch_paren(self):
        self.assertEqual(gm.base_name("파리바게뜨(철산점)"), "파리바게뜨")
        self.assertEqual(gm.base_name("(주)이티랩"), "이티랩")

    def test_road_key(self):
        self.assertEqual(gm.road_key("경기도 광명시 오리로 965"), "오리로965")
        self.assertEqual(gm.road_key("경기 광명시 사성로103번길 14"), "사성로103번길14")
        self.assertEqual(gm.road_key("경기도 광명시 디지털로 19"), gm.road_key("디지털로19"))
        self.assertEqual(gm.road_key(""), "")
        self.assertEqual(gm.road_key("경기도 광명시 철산동 100"), "")

    def test_clean_addr_city_prefix(self):
        self.assertEqual(gm.clean_addr("경기도  광명시  오리로 965"), "경기 광명시 오리로 965")


class TestStatusAndParse(unittest.TestCase):
    def test_status_codes(self):
        self.assertEqual(gm.status_of({"BIZCOND_CD": "01"}), "active")
        self.assertEqual(gm.status_of({"BIZCOND_CD": "02"}), "holiday")
        self.assertEqual(gm.status_of({"BIZCOND_CD": "03"}), "closed")
        self.assertEqual(gm.status_of({"SALS_STTS_NM": "폐업자"}), "closed")
        self.assertEqual(gm.status_of({"SALS_STTS_NM": "계속사업자"}), "active")
        self.assertEqual(gm.status_of({}), "unknown")
        # 업태명(BIZCOND_NM)은 상태가 아니다 — '휴게음식점'을 휴업으로 보면 안 된다.
        self.assertEqual(gm.status_of({"BIZCOND_NM": "휴게음식점"}), "unknown")

    def test_parse_row(self):
        row = {"CMPNM_NM": " 배헌욱치과의원 ", "INDUTYPE_NM": "치과-치과",
               "REFINE_ROADNM_ADDR": "경기도 광명시 사성로103번길 14",
               "REFINE_WGS84_LAT": "37.490495", "REFINE_WGS84_LOGT": "126.866209",
               "BIZCOND_CD": "01", "DATA_STD_DE": "2026-12-11"}
        m = gm.parse_row(row)
        self.assertEqual(m["name"], "배헌욱치과의원")
        self.assertEqual(m["addr"], "경기 광명시 사성로103번길 14")
        self.assertAlmostEqual(m["lat"], 37.490495, 6)
        self.assertEqual(m["dong"], "광명1동")
        self.assertEqual(m["status"], "active")

    def test_parse_row_rejects_bad_coords(self):
        m = gm.parse_row({"CMPNM_NM": "어딘가", "REFINE_WGS84_LAT": "0", "REFINE_WGS84_LOGT": "0"})
        self.assertIsNone(m["lat"])
        m2 = gm.parse_row({"CMPNM_NM": "어딘가", "REFINE_WGS84_LAT": "37.5"})
        self.assertIsNone(m2["lat"])
        self.assertIsNone(gm.parse_row({"CMPNM_NM": "  "}))

    def test_build_merchants_filters_and_counts(self):
        rows = load_fixture()
        merchants, counts = gm.build_merchants(rows)
        self.assertEqual(counts["raw"], len(rows))
        self.assertEqual(counts["closed"], 1)
        self.assertEqual(counts["holiday"], 1)
        self.assertEqual(counts["no_coord"], 1)
        self.assertEqual(counts["active"], len(merchants))
        self.assertTrue(all(m["status"] != "closed" for m in merchants))
        self.assertTrue(all(m["lat"] and m["lng"] for m in merchants))
        names = [m["name"] for m in merchants]
        self.assertNotIn("깔끄미청", names[:1])  # 폐업 행이 먼저 오더라도 계속사업자 행이 남는다
        self.assertIn("깔끄미청", names)


class TestMatching(unittest.TestCase):
    def test_score_addr_and_near(self):
        p = place("배헌욱치과의원", "경기 광명시 사성로103번길 14", 37.490495, 126.866209, "광명1동")
        m = merchant("배헌욱치과의원", "경기도 광명시 사성로103번길 14", 37.490495, 126.866209)
        self.assertEqual(gm.pair_score(p, m, gm.road_key(m["addr"])), 100)

    def test_score_name_far_apart_is_zero(self):
        p = place("서울플란트치과의원", "경기 광명시 오리로 965", 37.478744, 126.855820, "광명4동")
        m = merchant("서울플란트치과의원", "경기도 광명시 디지털로 19", 37.474041, 126.869687)
        self.assertEqual(gm.pair_score(p, m, gm.road_key(m["addr"])), 0)

    def test_score_approx_dong(self):
        p = place("광명시서적협동조합", "", 37.487705, 126.861077, "광명1동",
                  og={"approx": True, "geo": "none"}, features=["동 대표좌표"])
        m = merchant("광명시서적협동조합", "경기도 광명시 오리로 1", 37.490705, 126.864077)
        self.assertEqual(gm.pair_score(p, m, gm.road_key(m["addr"])), 85)

    def test_branch_disambiguation(self):
        places = [
            place("서울플란트치과의원", "경기 광명시 오리로 965", 37.478744, 126.855820, "광명4동", pid="a"),
            place("서울플란트치과의원", "경기 광명시 디지털로 19", 37.474041, 126.869687, "철산3동", pid="b"),
        ]
        merchants = [
            merchant("서울플란트치과의원", "경기도 광명시 디지털로 19", 37.474041, 126.869687),
            merchant("서울플란트치과의원", "경기도 광명시 오리로 965", 37.478744, 126.855820),
        ]
        matches, stats = gm.match_places(places, merchants)
        self.assertEqual(len(matches), 2)
        got = {pi: mi for pi, mi, _s in matches}
        self.assertEqual(got[0], 1)  # 오리로 965 ↔ 첫 상호
        self.assertEqual(got[1], 0)  # 디지털로 19 ↔ 둘째 상호

    def test_one_merchant_one_place(self):
        places = [place("누수탐지", "경기 광명시 오리로 992", 37.480026, 126.853273, "광명3동", pid="a"),
                  place("누수탐지", "경기 광명시 오리로 992", 37.480026, 126.853273, "광명3동", pid="b")]
        merchants = [merchant("누수탐지", "경기도 광명시 오리로 992", 37.480026, 126.853273)]
        matches, _ = gm.match_places(places, merchants)
        self.assertEqual(len([1 for _p, _m, _s in matches]), 1)

    def test_no_match_for_unknown_shop(self):
        places = [place("배헌욱치과의원", "경기 광명시 사성로103번길 14", 37.490495, 126.866209, "광명1동")]
        merchants = [merchant("없는가게분식", "경기도 광명시 시청로 77", 37.486500, 126.864500)]
        matches, stats = gm.match_places(places, merchants)
        self.assertEqual(matches, [])
        self.assertEqual(stats["matched"], 0)


class TestApply(unittest.TestCase):
    def test_duplicate_places_both_flagged(self):
        places = [
            place("깔끄미청", "경기 광명시 안재로10번길 24", 37.460352, 126.874067, "하안1동", pid="a"),
            place("깔끄미청", "경기 광명시 안재로10번길 24", 37.460352, 126.874067, "하안1동",
                  og={"mark": True, "approx": False}, pid="b"),
        ]
        merchants = [merchant("깔끄미청", "경기도 광명시 안재로10번길 24", 37.460352, 126.874067)]
        matches, _ = gm.match_places(places, merchants)
        gm.apply_matches(places, merchants, matches)
        self.assertTrue(all(p.get("gmoney") for p in places))

    def test_coord_fill_for_dong_center_place(self):
        p = place("광명시서적협동조합", "", 37.487705, 126.861077, "광명1동",
                  og={"mark": True, "approx": True, "geo": "none", "addr": ""},
                  features=["협동조합", "동 대표좌표"])
        m = merchant("광명시서적협동조합", "경기도 광명시 오리로 1", 37.487500, 126.861500, typ="서적 · 서적")
        gm.apply_matches([p], [m], [(0, 0, 85)])
        self.assertTrue(p["gmoney"])
        self.assertEqual(p["gmoney_type"], "서적 · 서적")
        self.assertAlmostEqual(p["lat"], 37.4875, 6)
        self.assertEqual(p["address"], "경기 광명시 오리로 1")
        self.assertTrue(p["verified"])
        self.assertFalse(p["og"]["approx"])
        self.assertEqual(p["og"]["geo"], "api")
        self.assertNotIn("동 대표좌표", p["features"])

    def test_flags_are_reset_each_run(self):
        p = place("옛가맹점", "경기 광명시 오리로 1", 37.48, 126.86, "광명1동")
        p["gmoney"] = True
        gm.apply_matches([p], [], [])
        self.assertNotIn("gmoney", p)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gmoney-test-")
        os.makedirs(os.path.join(self.tmp, "data"))
        for name in ("places.json", "stats.json", "dong-geo.json"):
            shutil.copy(os.path.join(ROOT, "data", name), os.path.join(self.tmp, "data", name))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _paths(self):
        return (os.path.join(self.tmp, "data", "places.json"),
                os.path.join(self.tmp, "data", "gmoney.json"),
                os.path.join(self.tmp, "data", "stats.json"))

    def _run(self, extra=()):
        argv = ["--mock", "--base", self.tmp, "--quiet"] + list(extra)
        return gm.main(argv)

    def test_mock_run_writes_files(self):
        places_path, out_path, stats_path = self._paths()
        self.assertEqual(self._run(), 0)
        doc = json.load(open(out_path, encoding="utf-8"))
        self.assertGreater(doc["counts"]["active"], 0)
        self.assertEqual(len(doc["places"]), doc["counts"]["active"])
        self.assertTrue(all({"n", "t", "a", "y", "x", "d"} <= set(x) for x in doc["places"]))
        self.assertEqual(doc["counts"]["closed"], 1)
        self.assertEqual(doc["counts"]["holiday"], 1)
        self.assertEqual(doc["counts"]["no_coord"], 1)
        places = json.load(open(places_path, encoding="utf-8"))
        flagged = [p["name"] for p in places if p.get("gmoney")]
        for want in ("배헌욱치과의원", "광명시서적협동조합", "(주)이티랩", "깔끄미청", "서울플란트치과의원"):
            self.assertIn(want, flagged)
        stats = json.load(open(stats_path, encoding="utf-8"))
        self.assertEqual(stats["gmoney"]["total"], doc["counts"]["active"])
        self.assertEqual(stats["gmoney"]["matched"], doc["counts"]["matched"])

    def test_second_run_is_stable(self):
        places_path, _out, _stats = self._paths()
        self._run()
        first = open(places_path, encoding="utf-8").read()
        self._run()
        second = open(places_path, encoding="utf-8").read()
        self.assertEqual(first, second)

    def test_dry_run_writes_nothing(self):
        _places, out_path, _stats = self._paths()
        self.assertEqual(self._run(["--dry-run"]), 0)
        self.assertFalse(os.path.exists(out_path))

    def test_missing_key_is_safe(self):
        _places, out_path, _stats = self._paths()
        old = os.environ.pop("GG_API_KEY", None)
        try:
            self.assertEqual(gm.main(["--base", self.tmp, "--quiet"]), 0)
            self.assertEqual(gm.main(["--base", self.tmp, "--quiet", "--require-key"]), 2)
        finally:
            if old is not None:
                os.environ["GG_API_KEY"] = old
        self.assertFalse(os.path.exists(out_path))


if __name__ == "__main__":
    unittest.main()
