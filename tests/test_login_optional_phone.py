# -*- coding: utf-8 -*-
"""로그인 없이 참여 안내 + 기프티콘 전화번호 필수화 (2026-12-14).

화면 문구·입력 규격·제출 전 검증이 한 곳만 빠져도 잡히게 소스 수준에서 확인한다.
시트 저장 규격(drawTel·gifticonDrawContact·tel)은 바꾸지 않았는지도 함께 본다.
"""
import os
import re
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SURVEYS = ("survey.html", "citizen-survey.html", "org-survey.html")
NO_LOGIN = "로그인 없이 참여할 수 있어요. 응답은 익명으로 저장됩니다."
TEL_LABEL = "기프티콘 받으실 전화번호"
TEL_HINT = "기프티콘을 받으시려면 전화번호를 꼭 남겨 주세요."


def read(name):
    with open(os.path.join(BASE, name), encoding="utf-8") as f:
        return f.read()


def field_block(page, field_id):
    """입력 하나가 들어 있는 <label class="field">…</label> 또는 <div class="field">…</div> 조각."""
    i = page.index('id="%s"' % field_id)
    start = page.rfind('<label class="field"', 0, i)
    start2 = page.rfind('<div class="field"', 0, i)
    start = max(start, start2)
    end = page.index("</label>" if start == start or page[start:start + 13] == '<label class="f' else "</div>", i)
    return page[start:end]


class LoginOptionalTest(unittest.TestCase):
    def test_login_card_says_optional(self):
        body = read("parts/body.html")
        self.assertIn("로그인은 선택 — 기기 간 이어보기용", body)
        self.assertIn("로그인하지 않아도 설문·의견·이야기·찜이 그대로 저장됩니다", body)
        self.assertIn("로그인 없이도 모든 참여와 기록이 가능합니다", body)
        self.assertIn('title="로그인(선택) — 기기 간 기록 이어보기"', body)

    def test_app_paints_optional_copy(self):
        app = read("parts/app.js")
        self.assertIn("로그인은 선택 — 기기 간 이어보기용", app)
        self.assertIn("로그인 없이도 모든 참여와 기록이 가능합니다", app)
        self.assertIn("로그인(선택) — 기기 간 기록 이어보기", app)

    def test_surveys_and_main_card_announce_no_login(self):
        self.assertIn(NO_LOGIN, read("parts/body.html"))       # 메인 설문 카드 · 기프티콘 모달
        for name in SURVEYS:
            with self.subTest(page=name):
                self.assertIn(NO_LOGIN, read(name))


class GifticonPhoneTest(unittest.TestCase):
    """모든 기프티콘 연락처 입력이 '전화번호' 하나로 통일되고, 형식 검증이 붙었는지."""

    def assertPhoneField(self, page, field_id):
        block = field_block(page, field_id)
        self.assertIn('type="tel"', block, field_id)
        self.assertIn('inputmode="tel"', block, field_id)
        self.assertIn('autocomplete="tel"', block, field_id)
        self.assertIn('placeholder="010-0000-0000"', block, field_id)
        self.assertNotIn('type="text"', block, field_id)
        self.assertNotIn("이메일", block, field_id)
        self.assertNotIn('maxlength="60"', block, field_id)

    def test_main_phone_fields(self):
        body = read("parts/body.html")
        for fid in ("ogStoryTel", "ogDrawTel", "askStoryTel"):
            with self.subTest(field=fid):
                self.assertPhoneField(body, fid)
        self.assertGreaterEqual(body.count(TEL_LABEL), 3)
        self.assertGreaterEqual(body.count(TEL_HINT), 2)

    def test_survey_phone_fields(self):
        self.assertPhoneField(read("survey.html"), "drawTel")
        self.assertPhoneField(read("citizen-survey.html"), "drawTel")
        self.assertPhoneField(read("org-survey.html"), "contact")
        for name in SURVEYS:
            with self.subTest(page=name):
                page = read(name)
                self.assertIn(TEL_LABEL, page)
                self.assertIn(TEL_HINT, page)

    def test_main_validation_before_submit(self):
        app = read("parts/app.js")
        self.assertIn("function telOk(", app)
        self.assertIn("d.length >= 9 && d.length <= 11", app)
        self.assertIn("전화번호를 다시 확인해 주세요. (예: 010-0000-0000)", app)
        # 세 폼 모두 제출 전에 검사한다 (이야기 · 의견)
        self.assertEqual(app.count("telFieldCheck('#ogStoryTel')"), 1)
        self.assertEqual(app.count("telFieldCheck('#askStoryTel')"), 1)
        self.assertEqual(app.count("telFieldCheck('#ogDrawTel')"), 1)

    def test_survey_validation_before_submit(self):
        for name, fid in (("survey.html", "#drawTel"), ("citizen-survey.html", "#drawTel"),
                          ("org-survey.html", "#contact")):
            with self.subTest(page=name):
                page = read(name)
                self.assertIn("function telBad(sel)", page)
                self.assertIn("d.length < 9 || d.length > 11", page)
                self.assertIn("if(telBad('%s'))" % fid, page)
                self.assertIn("전화번호를 다시 확인해 주세요. (예: 010-0000-0000)", page)

    def test_sheet_field_names_unchanged(self):
        """시트로 나가는 필드 이름은 그대로 — 저장 구조를 바꾸지 않는다."""
        self.assertIn("drawTel: val('drawTel')", read("survey.html"))
        self.assertIn("gifticonDrawContact: a.drawTel", read("citizen-survey.html"))
        app = read("parts/app.js")
        self.assertIn("rec.drawTel", app)
        self.assertRegex(app, r"drawTel: drawTelEl \? drawTelEl\.value\.trim\(\) : ''")


if __name__ == "__main__":
    unittest.main()
