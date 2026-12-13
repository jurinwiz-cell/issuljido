"""설문 3종의 구글시트 자동 저장 연결 점검 (네트워크 없음).

확인하는 것
  · 공통 저장 모듈 survey-store.js 가 있는지, 시트 앱스크립트가 받는 규격(type=survey,
    Content-Type text/plain, payload {question_id, answer, respondent_id, comment})대로 보내는지
  · 설문 3종 페이지가 그 모듈을 불러오고, 완료하면 저장을 부르고, 저장 상태를 보여 주는지
  · 앱스크립트에 없는 type(store_survey·citizen_survey·org_survey)을 쓰지 않는지
  · citizen-survey.html 의 JSON payload 에 기프티콘 선착순 연락처(drawTel)가 들어가는지
  · 중복 전송 방지(지문)·실패 대기열·재전송 버튼이 있는지
  · 기존 ‘응답 복사’·‘JSON 저장’ 기능이 남아 있는지

실제 시트로의 전송은 test_app.py(Playwright, 가짜 엔드포인트)와
`curl -sSL "<sheet_endpoint>?type=ping"` 로 따로 확인한다.
"""
import json
import os
import re
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE_JS = os.path.join(BASE, "survey-store.js")
PAGES = {
    "survey.html": "상점주설문",
    "citizen-survey.html": "시민설문",
    "org-survey.html": "기관설문",
}


def read(name):
    with open(os.path.join(BASE, name), encoding="utf-8") as f:
        return f.read()


class StoreModuleTest(unittest.TestCase):
    def setUp(self):
        self.js = read("survey-store.js")

    def test_module_exists_and_exports(self):
        self.assertIn("window.ISS_SHEET", self.js)
        for fn in ("submit", "flush", "respondentId", "loadConfig"):
            self.assertIn(fn + ":", self.js)

    def test_posts_survey_type_as_apps_script_expects(self):
        self.assertIn("var TYPE = 'survey';", self.js)
        self.assertIn("'Content-Type': 'text/plain;charset=utf-8'", self.js)
        self.assertIn("body: JSON.stringify({ type: item.type, payload: item.payload, ts: item.ts })", self.js)
        self.assertIn("mode: 'cors'", self.js)

    def test_reads_sheet_endpoint_from_config(self):
        self.assertIn("data/config.json", self.js)
        self.assertIn("__ISSULJIDO_CONFIG__", self.js)
        self.assertIn("sheet_endpoint", self.js)
        self.assertIn("/api/store", self.js)  # 팀 서버(api_base_url)로도 바꿀 수 있게

    def test_duplicate_failure_and_retry(self):
        self.assertIn("issuljido.sheet.queue.v1", self.js)
        self.assertIn("issuljido.sheet.sent.v1", self.js)
        self.assertIn("fingerprint", self.js)
        # 이미 보낸 지문이면 다시 쓰지 않는다
        self.assertRegex(self.js, r"sentList\(\)\.indexOf\(fp\) >= 0")
        # 실패하면 대기열에 넣는다
        self.assertIn("enqueue(payload, fp)", self.js)

    def test_status_messages(self):
        self.assertIn("구글시트에 자동 저장되었습니다", self.js)
        self.assertIn("이미 저장된 응답", self.js)
        self.assertIn("다시 저장", self.js)

    def test_no_unsupported_types(self):
        for bad in ("store_survey", "citizen_survey", "org_survey", "'vote'"):
            self.assertNotIn(bad, self.js)


class SurveyPagesTest(unittest.TestCase):
    def test_each_page_loads_module_and_reports_state(self):
        for name, qid in PAGES.items():
            page = read(name)
            with self.subTest(page=name):
                self.assertIn('<script src="survey-store.js"></script>', page)
                self.assertIn('id="saveState"', page)
                self.assertIn('id="saveStateText"', page)
                self.assertIn('id="saveRetry"', page)
                self.assertIn("saveToSheet()", page)
                self.assertIn("ISS_SHEET.submit(", page)
                self.assertIn("question_id: '%s'" % qid, page)
                # 응답 전체(문항: 답)가 answer 로 들어간다
                self.assertIn("function sheetAnswer()", page)
                self.assertIn("answer: sheetAnswer()", page)
                # 지난 실패분은 페이지를 열 때 다시 보낸다
                self.assertIn("ISS_SHEET.flush()", page)

    def test_existing_features_kept(self):
        for name in PAGES:
            page = read(name)
            with self.subTest(page=name):
                self.assertIn("function downloadJSON()", page)
                self.assertIn('id="saveJson"', page)
                self.assertIn('id="copySummary"', page)
                self.assertIn("function buildSummaryText(", page)

    def test_citizen_payload_has_gifticon_contact(self):
        page = read("citizen-survey.html")
        block = page[page.index("function buildPayload()"):]
        block = block[:block.index("answeredCount")]
        self.assertIn("gifticonDrawContact: a.drawTel", block)
        # 9번 문항이 응답 여부·요약에도 들어간다
        self.assertIn("9: !!a.drawTel", page)
        self.assertIn("기프티콘 선착순 연락처", page)

    def test_pages_do_not_use_unknown_types(self):
        for name in PAGES:
            page = read(name)
            with self.subTest(page=name):
                self.assertNotIn("'store_survey'", page)
                self.assertNotIn("'org_survey'", page)
                self.assertNotIn("'citizen_survey'", page)


class MainAppTest(unittest.TestCase):
    """메인 지도(index.html)의 모든 참여 폼이 STORE.save 로 나가는지 — 소스 수준 점검."""

    def setUp(self):
        self.app = read("parts/app.js")

    def test_all_forms_save(self):
        expected = {
            "news": "오늘소식·가게 이야기",
            "survey": "온가게 의견(시민 설문)",
            "report": "정보 보완·제보",
            "owner_pass": "사장님 온가게 패스",
            "sign_request": "안내판·QR 신청",
            "favorite": "찜",
        }
        for typ in expected:
            self.assertIn("STORE.save('%s'" % typ, self.app, typ)

    def test_ongage_survey_keeps_draw_contact(self):
        self.assertIn("function surveySheetPayload(rec)", self.app)
        block = self.app[self.app.index("function surveySheetPayload(rec)"):]
        block = block[:block.index("function ogStats()")]
        self.assertIn("question_id: '온가게설문'", block)
        self.assertIn("rec.drawTel", block)
        self.assertIn("rec.passWant", block)
        self.assertIn("answer: lines.join('\\n')", block)
        # 시트 규격 밖의 키(그대로 보내면 버려지는 필드)를 넣지 않는다
        self.assertNotIn("good:", block.split("return {")[1])

    def test_config_drives_sheet_storage(self):
        cfg = json.load(open(os.path.join(BASE, "data", "config.json"), encoding="utf-8"))
        self.assertTrue(cfg.get("sheet_endpoint", "").startswith("https://script.google.com/macros/s/"),
                        "data/config.json 의 sheet_endpoint 가 비었습니다")


if __name__ == "__main__":
    unittest.main()
