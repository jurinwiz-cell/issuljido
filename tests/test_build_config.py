#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build.py 의 서버 저장 연동 설정 주입과 새 화면(배너·의견 탭·안내판 신청) 연결을 확인한다.

실제 배포본은 건드리지 않고 임시 폴더에 build.py·parts·assets·data 를 복사해 돌린다.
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


class TestBuildConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="issuljido-config-")
        shutil.copy(os.path.join(ROOT, "build.py"), self.tmp)
        shutil.copytree(os.path.join(ROOT, "parts"), os.path.join(self.tmp, "parts"))
        if os.path.isdir(os.path.join(ROOT, "assets")):
            shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(self.tmp, "assets"))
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

    def _html(self):
        with open(os.path.join(self.tmp, "index.html"), encoding="utf-8") as f:
            return f.read()

    def _write_config(self, doc):
        with open(os.path.join(self.tmp, "data", "config.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

    def test_default_config_is_local(self):
        """config.json 이 없으면 빈 엔드포인트(이 브라우저 저장)로 빌드된다."""
        res = self._build()
        self.assertEqual(res.returncode, 0, res.stderr)
        html = self._html()
        self.assertIn("window.__ISSULJIDO_CONFIG__", html)
        self.assertIn('"sheet_endpoint":""', html)
        self.assertIn('"api_base_url":""', html)
        self.assertIn("store=local", res.stdout)
        self.assertNotIn(REST_KEY, html)

    def test_sheet_endpoint_is_injected(self):
        """시트 URL 값을 config 에 넣으면 그대로 index.html 에 심긴다(코드 수정 없이 전환)."""
        self._write_config({"sheet_endpoint": "https://script.google.com/macros/s/ABC/exec",
                            "api_base_url": "", "storage_mode": "local"})
        res = self._build()
        self.assertEqual(res.returncode, 0, res.stderr)
        html = self._html()
        self.assertIn("https://script.google.com/macros/s/ABC/exec", html)
        self.assertIn("store=sheet", res.stdout)

    def test_api_base_url_is_injected(self):
        """팀 서버로 옮길 때는 api_base_url 만 채우면 된다."""
        self._write_config({"sheet_endpoint": "", "api_base_url": "https://ongage.example"})
        res = self._build()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("https://ongage.example", self._html())
        self.assertIn("store=api", res.stdout)

    def test_storage_adapter_contract(self):
        """어댑터 규격(6가지 type, text/plain POST, 대기열, localStorage 폴백)이 배포본에 있다."""
        self.assertEqual(self._build().returncode, 0)
        html = self._html()
        for frag in ("issuljido.queue.v1", "text/plain;charset=utf-8", "owner_pass",
                     "sign_request", "favorite", "STORE.save"):
            self.assertIn(frag, html)

    def test_new_ui_is_wired(self):
        """스토리 배너·의견 탭·안내판 신청·가게주인 마이페이지가 배포본에 연결돼 있다."""
        self.assertEqual(self._build().returncode, 0)
        html = self._html()
        for frag in ("story-banner", "sbStory", "sbMap", "함께할 온가게를 찾고 있습니다",
                     "panel-ask", "tab-ask", "askSurveyChip", "의견·설문",
                     "panel-stories", "tab-stories", "ogDrawBanner", "tabStoryNum",
                     "ogStoryGuide", "ogStoryForm", "exTabCards", "exTabForm", "ex-card", "exPrev", "exNext",
                     "signModal", "signForm", "assets/ongage-qr-logo-v2.png",
                     "ownerCard", "ownerPlace", "ownerPassBenefit", "ownerFavList",
                     "favDelSel", "data-sel-fav", "data-pass-toggle", "myPassCnt"):
            self.assertIn(frag, html)
        # 마크 투표는 삭제했다 — 화면·스크립트 어디에도 남지 않는다.
        for gone in ("askVoteChip", "markPicks", "markVoteBtn", "markMsg", "og-mark"):
            self.assertNotIn(gone, html)
        # 설문안내(기프티콘) — 헤더 링크·모달·설문 안내·선택 연락처
        for frag in ("hdGift", "설문안내", "giftModal", "giftGoAsk", "ogDrawNote", "ogDrawTel",
                     "선착순 20명에게 기프티콘"):
            self.assertIn(frag, html)

    def test_map_default_scope_options(self):
        """지도 기본 범위 = 온가게+건강·돌봄·집수리, 생활가게·가맹점은 옵션 칩."""
        self.assertEqual(self._build().returncode, 0)
        html = self._html()
        for frag in ("shopsBtn", "생활가게 함께 보기", "defaultScopeCount", "STATE.shops",
                     "지정", "gmoneyBtn"):
            self.assertIn(frag, html)
        self.assertNotIn("STATE.pick", html)

    def test_official_logo_asset(self):
        """안내판 신청에 쓰는 공식 로고 파일이 저장소에 함께 배포된다."""
        p = os.path.join(ROOT, "assets", "ongage-qr-logo-v2.png")
        self.assertTrue(os.path.exists(p), "assets/ongage-qr-logo-v2.png 가 없습니다")
        self.assertGreater(os.path.getsize(p), 5000)


if __name__ == "__main__":
    unittest.main()
