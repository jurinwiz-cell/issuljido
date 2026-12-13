#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""고객정보(customer) 시트 연동 — Apps Script 코드·프런트 로그인·빌드 설정을 확인한다.

1) `scripts/apps-script-customer.gs` 를 Apps Script 없이 **QuickJS 로 실제 실행**한다.
   SpreadsheetApp·Utilities·LockService·ContentService 를 흉내 내,
   · 첫 저장 = 새 줄, 같은 customer_id = 덮어쓰기(upsert, created_at 유지)
   · 배열/객체 열은 JSON 문자열로 저장되고 GET 에서 다시 배열/객체로 풀린다
   · 기존 7개 type(news 등)과 모르는 type 처리
   를 확인한다.
2) 프런트(parts/app.js·body.html·head.html)에 로그인 UI·CUSTOMER_SYNC·저장 훅이
   붙어 있는지, 기존 설문 저장 코드가 그대로인지 확인한다.
3) build.py 가 data/config.json 의 로그인 설정을 index.html 에 넣는지 확인한다.

실행
    python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

try:
    import quickjs
except ImportError:  # pragma: no cover
    quickjs = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GS = os.path.join(ROOT, "scripts", "apps-script-customer.gs")
APP = os.path.join(ROOT, "parts", "app.js")
BODY = os.path.join(ROOT, "parts", "body.html")
HEAD = os.path.join(ROOT, "parts", "head.html")
CONFIG = os.path.join(ROOT, "data", "config.json")

CUSTOMER_HEADERS = ["customer_id", "provider", "name", "email", "dongs", "cats", "groups", "pins",
                    "favs", "pass_used", "recent", "mymode", "owner_place", "updated_at", "created_at"]

# ----------------------------------------------------------------- Apps Script 모의 환경
GAS_MOCKS = r"""
var __sheets = {}, __uuid = 0;
function __mkSheet(name) {
  var cells = [];
  return {
    name: name,
    _cells: cells,
    getLastRow: function () {
      for (var i = cells.length - 1; i >= 0; i--) {
        var row = cells[i] || [];
        for (var j = 0; j < row.length; j++) {
          if (row[j] !== '' && row[j] !== null && row[j] !== undefined) return i + 1;
        }
      }
      return 0;
    },
    getLastColumn: function () {
      var m = 0;
      for (var i = 0; i < cells.length; i++) {
        var row = cells[i] || [];
        for (var j = row.length - 1; j >= 0; j--) {
          if (row[j] !== '' && row[j] !== null && row[j] !== undefined) { if (j + 1 > m) m = j + 1; break; }
        }
      }
      return m;
    },
    getRange: function (r0, c0, nr, nc) {
      return {
        getValues: function () {
          var out = [];
          for (var r = 0; r < nr; r++) {
            var row = cells[r0 - 1 + r] || [], line = [];
            for (var c = 0; c < nc; c++) {
              var v = row[c0 - 1 + c];
              line.push(v === undefined ? '' : v);
            }
            out.push(line);
          }
          return out;
        },
        setValues: function (vals) {
          vals.forEach(function (row, r) {
            var idx = r0 - 1 + r;
            while (cells.length <= idx) cells.push([]);
            row.forEach(function (v, c) { cells[idx][c0 - 1 + c] = v; });
          });
          return this;
        },
        setNumberFormat: function () { return this; }
      };
    },
    appendRow: function (row) { cells.push(row.slice()); }
  };
}
var __ss = {
  getName: function () { return '있을지도_참여DB'; },
  getSheetByName: function (n) { return __sheets[n] || null; },
  insertSheet: function (n) { var s = __mkSheet(n); __sheets[n] = s; return s; }
};
var SpreadsheetApp = {
  getActiveSpreadsheet: function () { return __ss; },
  openById: function () { return __ss; }
};
var Utilities = {
  formatDate: function (d, tz, fmt) {
    var x = (d instanceof Date) ? d : new Date(d);
    function p(n) { return n < 10 ? '0' + n : '' + n; }
    return x.getFullYear() + '-' + p(x.getMonth() + 1) + '-' + p(x.getDate()) + ' ' +
      p(x.getHours()) + ':' + p(x.getMinutes());
  },
  getUuid: function () {
    __uuid++;
    return 'abcd0000-1111-2222-3333-' + ('00000000000' + __uuid).slice(-12);
  }
};
var LockService = { getScriptLock: function () { return { waitLock: function () {}, releaseLock: function () {} }; } };
var ContentService = {
  MimeType: { JSON: 'json' },
  createTextOutput: function (s) {
    return { _s: s, getContent: function () { return this._s; }, setMimeType: function () { return this; } };
  }
};
function __json(resp) { return JSON.parse(resp.getContent()); }
function __post(body) {
  return __json(doPost({ postData: { contents: typeof body === 'string' ? body : JSON.stringify(body) } }));
}
function __get(params) { return __json(doGet({ parameter: params })); }
function __cells(name) { return __sheets[name] ? __sheets[name]._cells : []; }
"""


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_ctx():
    ctx = quickjs.Context()
    ctx.eval(GAS_MOCKS)
    ctx.eval(read(GS))
    return ctx


def run_js(ctx, body):
    """`body` 를 함수 본문으로 실행하고 반환값을 JSON 으로 받는다."""
    wrapped = "JSON.stringify((function(){\n" + body + "\n})())"
    return json.loads(ctx.eval(wrapped))


@unittest.skipIf(quickjs is None, "quickjs 없음 — Apps Script 코드 실행 확인을 건너뜁니다")
class TestAppsScriptCustomer(unittest.TestCase):
    def setUp(self):
        self.ctx = load_ctx()

    def test_script_parses_and_has_customer(self):
        """파일이 문법에 맞고, 고객정보 탭·헤더·customer 분기가 들어 있다."""
        src = read(GS)
        self.assertIn("customer: '고객정보'", src)
        block = src[src.index("'고객정보': ["):]
        block = block[:block.index("]")]
        for name in CUSTOMER_HEADERS:
            self.assertIn("'%s'" % name, block, name)
        # 헤더 순서가 시트 A1:O1 과 같아야 한다.
        pos = [block.index("'%s'" % h) for h in CUSTOMER_HEADERS]
        self.assertEqual(pos, sorted(pos))
        self.assertIn("새 버전", src)          # 배포 안내
        self.assertEqual(run_js(self.ctx, "return __get({});")["types"],
                         ["news", "vote", "survey", "report", "owner_pass", "favorite", "sign_request", "customer"])

    def test_missing_customer_returns_null(self):
        """고객정보 탭에 없는 customer_id 는 customer: null 로 답한다."""
        out = run_js(self.ctx, """
          var s = SpreadsheetApp.getActiveSpreadsheet().insertSheet('고객정보');
          s.appendRow(%s);
          return { noSheetRow: __get({type:'customer', customer_id:'google:nobody'}),
                   noId: __get({type:'customer'}) };
        """ % json.dumps(CUSTOMER_HEADERS, ensure_ascii=False))
        self.assertEqual(out["noSheetRow"], {"ok": True, "customer": None})
        self.assertEqual(out["noId"]["ok"], True)
        self.assertIsNone(out["noId"]["customer"])

    def test_first_save_appends_row_with_json_cells(self):
        """첫 저장은 헤더 순서대로 한 줄을 더하고, 배열·객체는 JSON 문자열로 넣는다."""
        out = run_js(self.ctx, """
          var s = SpreadsheetApp.getActiveSpreadsheet().insertSheet('고객정보');
          s.appendRow(%s);
          var res = __post({ type:'customer', ts:'2026-12-14 02:10', payload:{
            customer_id:'google:123456', provider:'google', name:'채준배', email:'a@b.c',
            dongs:['철산3동','하안동'], cats:['se','health'], groups:['먹거리'],
            pins:{cat:['se'], og:[]}, favs:['h84c92b35'], pass_used:{h84c92b35:{id:'h84c92b35',when:'2026-12-14 02:00'}},
            recent:['h84c92b35'], mymode:'owner', owner_place:'h84c92b35' } });
          return { res: res, rows: __cells('고객정보') };
        """ % json.dumps(CUSTOMER_HEADERS, ensure_ascii=False))
        self.assertTrue(out["res"]["ok"], out["res"])
        self.assertTrue(out["res"]["created"])
        rows = out["rows"]
        self.assertEqual(len(rows), 2)                     # 헤더 + 1줄
        self.assertEqual(len(rows[0]), 15)
        row = dict(zip(rows[0], rows[1]))
        self.assertEqual(row["customer_id"], "google:123456")
        self.assertEqual(row["provider"], "google")
        self.assertEqual(row["name"], "채준배")
        self.assertEqual(json.loads(row["dongs"]), ["철산3동", "하안동"])
        self.assertEqual(json.loads(row["cats"]), ["se", "health"])
        self.assertEqual(json.loads(row["pins"]), {"cat": ["se"], "og": []})
        self.assertEqual(json.loads(row["favs"]), ["h84c92b35"])
        self.assertEqual(json.loads(row["pass_used"])["h84c92b35"]["id"], "h84c92b35")
        self.assertEqual(json.loads(row["recent"]), ["h84c92b35"])
        self.assertEqual(row["mymode"], "owner")
        self.assertEqual(row["owner_place"], "h84c92b35")
        self.assertEqual(row["updated_at"], "2026-12-14 02:10")
        self.assertEqual(row["created_at"], "2026-12-14 02:10")

    def test_second_save_updates_same_row_and_keeps_created_at(self):
        """같은 customer_id 는 새 줄을 만들지 않고 그 줄을 고친다(created_at 유지)."""
        out = run_js(self.ctx, """
          var s = SpreadsheetApp.getActiveSpreadsheet().insertSheet('고객정보');
          s.appendRow(%s);
          var first = __post({ type:'customer', ts:'2026-12-14 02:10', payload:{
            customer_id:'kakao:99', provider:'kakao', name:'이웃', email:'k@k.k',
            dongs:['철산3동'], favs:['a1'], mymode:'cust', owner_place:'' } });
          var second = __post({ type:'customer', ts:'2026-12-14 03:30', payload:{
            customer_id:'kakao:99', provider:'kakao', name:'이웃', email:'k@k.k',
            dongs:['철산3동','소하동'], favs:['a1','b2'], pins:{cat:['health'],og:['먹거리']},
            mymode:'owner', owner_place:'a1' } });
          var read = __get({type:'customer', customer_id:'kakao:99'});
          return { first: first, second: second, rows: __cells('고객정보'), read: read };
        """ % json.dumps(CUSTOMER_HEADERS, ensure_ascii=False))
        self.assertTrue(out["first"]["created"])
        self.assertTrue(out["second"]["updated"])
        self.assertFalse(out["second"]["created"])
        rows = out["rows"]
        self.assertEqual(len(rows), 2, rows)               # 줄이 늘지 않는다
        row = dict(zip(rows[0], rows[1]))
        self.assertEqual(row["created_at"], "2026-12-14 02:10")
        self.assertEqual(row["updated_at"], "2026-12-14 03:30")
        self.assertEqual(json.loads(row["dongs"]), ["철산3동", "소하동"])
        self.assertEqual(json.loads(row["pins"]), {"cat": ["health"], "og": ["먹거리"]})
        c = out["read"]["customer"]
        self.assertEqual(c["customer_id"], "kakao:99")
        self.assertEqual(c["dongs"], ["철산3동", "소하동"])
        self.assertEqual(c["cats"], [])
        self.assertEqual(c["pass_used"], {})
        self.assertEqual(c["mymode"], "owner")
        self.assertEqual(c["owner_place"], "a1")

    def test_read_parses_json_and_keeps_handwritten_text(self):
        """GET 은 JSON 열을 다시 배열·객체로 풀고, 손으로 적은 글은 잃지 않는다."""
        out = run_js(self.ctx, """
          var s = SpreadsheetApp.getActiveSpreadsheet().insertSheet('고객정보');
          s.appendRow(%s);
          s.appendRow(['google:7','google','손님','x@y.z','["철산3동"]','[]','[]','{}','[]','{}','[]','cust','','2026-12-14 04:00','2026-12-14 04:00']);
          s.appendRow(['google:8','google','메모','','메모: 철산동 좋아함','[]','[]','{}','[]','{}','[]','cust','','2026-12-14 04:10','2026-12-14 04:10']);
          return { a: __get({type:'customer',customer_id:'google:7'}).customer,
                   b: __get({type:'customer',customer_id:'google:8'}).customer };
        """ % json.dumps(CUSTOMER_HEADERS, ensure_ascii=False))
        self.assertEqual(out["a"]["dongs"], ["철산3동"])
        self.assertEqual(out["a"]["pins"], {})
        self.assertEqual(out["b"]["dongs"], "메모: 철산동 좋아함")

    def test_legacy_types_untouched(self):
        """기존 7개 type 은 예전 그대로 저장되고, 모르는 type 은 여전히 거절한다."""
        out = run_js(self.ctx, """
          var news = __post({ type:'news', ts:'2026-12-14 02:20', payload:{ name:'테스트 협동조합', kind:'새 상품·메뉴', text:'새 메뉴가 나왔습니다' } });
          var fav = __post({ type:'favorite', ts:'2026-12-14 02:21', payload:{ placeId:'h84c92b35', name:'가게', action:'add', uid:'g1' } });
          var favRows = __get({type:'favorite'});
          var unknown = __post({ type:'nope', payload:{} });
          var rows = __cells('오늘소식');
          return { news: news, fav: fav, favRows: favRows, unknown: unknown, newsRow: rows[1] || null };
        """)
        self.assertTrue(out["news"]["ok"], out["news"])
        self.assertEqual(out["news"]["sheet"], "오늘소식")
        self.assertTrue(out["fav"]["ok"])
        self.assertEqual(len(out["favRows"]["items"]), 1)
        self.assertEqual(out["favRows"]["items"][0]["placeId"], "h84c92b35")
        self.assertFalse(out["unknown"]["ok"])
        self.assertIn("unknown type", out["unknown"]["error"])
        self.assertEqual(out["newsRow"][3], "테스트 협동조합")

    def test_customer_request_without_id_is_rejected(self):
        """customer_id 없는 저장은 거절하고 시트를 건드리지 않는다."""
        out = run_js(self.ctx, """
          var s = SpreadsheetApp.getActiveSpreadsheet().insertSheet('고객정보');
          s.appendRow(%s);
          var r = __post({ type:'customer', payload:{ dongs:['철산3동'] } });
          return { r: r, rows: __cells('고객정보') };
        """ % json.dumps(CUSTOMER_HEADERS, ensure_ascii=False))
        self.assertFalse(out["r"]["ok"])
        self.assertEqual(out["r"]["error"], "customer_id required")
        self.assertEqual(len(out["rows"]), 1)

    def test_ping_reports_version2(self):
        """?type=ping 이 v2 임을 알려 준다(배포 확인용)."""
        out = run_js(self.ctx, "return __get({type:'ping'});")
        self.assertTrue(out["pong"])
        self.assertEqual(out["version"], 2)
        self.assertIn("customer", out["types"])


class TestFrontendLogin(unittest.TestCase):
    def setUp(self):
        self.app = read(APP)
        self.body = read(BODY)
        self.head = read(HEAD)

    def test_login_ui_markup(self):
        for frag in ("id=\"loginCard\"", "id=\"btnGoogle\"", "id=\"btnKakao\"", "id=\"loginOut\"",
                     "id=\"loginIn\"", "id=\"authBadge\"", "id=\"custSync\"", "id=\"btnSyncNow\"",
                     "id=\"btnLogout\"", "id=\"hdLogin\"", "Google로 로그인", "카카오로 로그인",
                     "로그인은 선택 — 기기 간 이어보기용",
                     "로그인하지 않아도 설문·의견·이야기·찜이 그대로 저장됩니다",
                     "로그인 없이도 모든 참여와 기록이 가능합니다",
                     "로그인(선택) — 기기 간 기록 이어보기"):
            self.assertIn(frag, self.body, frag)

    def test_logged_in_badge_and_states(self):
        for frag in ("구글시트 동기화됨", "동기화 중", "시트 미연결", "시트 연동 준비 대기",
                     "브라우저에 저장됨"):
            self.assertIn(frag, self.app, frag)

    def test_customer_sync_contract(self):
        for frag in ("var CUSTOMER_SYNC", "issuljido.auth.v1", "type: 'customer'",
                     "type=customer&customer_id=", "google_client_id", "kakao_js_key",
                     "accounts.google.com/gsi/client", "kakao_js_sdk/2.7.4/kakao.min.js",
                     "customer_id: provider + ':' + id", "600"):
            self.assertIn(frag, self.app, frag)

    def test_sync_hooks_on_every_customer_change(self):
        """관심·고정·찜·패스·최근·모드·내 가게가 바뀔 때마다 동기화 예약이 걸린다."""
        self.assertGreaterEqual(self.app.count("customerTouch()"), 7,
                                "고객 기록 저장 지점에 customerTouch 가 붙어 있지 않습니다")
        for name in ("function togglePin", "function toggleFav", "function setFavs",
                     "function setPassUsed", "function pushRecent", "function setMyMode"):
            idx = self.app.index(name)
            block = self.app[idx:idx + 900]
            self.assertIn("customerTouch()", block, name)

    def test_existing_survey_save_code_untouched(self):
        for frag in ("function savedNote(r)", "function surveySheetPayload(rec)",
                     "STORE.save('survey', surveySheetPayload(rec))",
                     "STORE.save('news'", "question_id: '온가게설문'"):
            self.assertIn(frag, self.app, frag)

    def test_logout_and_boot_wiring(self):
        self.assertIn("LOGIN.init();", self.app)
        self.assertIn("function logout(silent)", self.app)
        self.assertIn("removeItem(AUTHKEY)", self.app)

    def test_login_css(self):
        for frag in (".login-card", ".login-btn.kakao", ".auth-badge", ".login-priv"):
            self.assertIn(frag, self.head, frag)


class TestLoginConfig(unittest.TestCase):
    def _cfg(self):
        return json.loads(read(CONFIG))

    def test_config_fields(self):
        cfg = self._cfg()
        self.assertEqual(cfg["google_client_id"], "")          # 발급 전 — 버튼은 안내만
        self.assertEqual(cfg["kakao_js_key"], "80f346bbd4011e9c152e5fce65ff3900")
        self.assertEqual(cfg["kakao_redirect_uri"], "")        # 비면 현재 페이지 사용
        self.assertIn("sheet_endpoint", cfg)
        self.assertIn("api_base_url", cfg)

    def test_build_injects_login_config(self):
        tmp = tempfile.mkdtemp(prefix="issuljido-login-")
        try:
            shutil.copy(os.path.join(ROOT, "build.py"), tmp)
            shutil.copytree(os.path.join(ROOT, "parts"), os.path.join(tmp, "parts"))
            shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(tmp, "assets"))
            os.makedirs(os.path.join(tmp, "data"))
            for name in ("places.json", "stats.json", "dong-geo.json", "ongage.json", "config.json"):
                shutil.copy(os.path.join(ROOT, "data", name), os.path.join(tmp, "data", name))
            shutil.copy(os.path.join(ROOT, "survey-store.js"), tmp)
            for name in ("survey.html", "citizen-survey.html", "org-survey.html"):
                shutil.copy(os.path.join(ROOT, name), tmp)
            res = subprocess.run([sys.executable, "build.py"], cwd=tmp, capture_output=True,
                                 text=True, timeout=300)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("login=kakao", res.stdout)
            html = read(os.path.join(tmp, "index.html"))
            cfg = json.loads(html.split("window.__ISSULJIDO_CONFIG__ = ")[1].split(";\n")[0])
            self.assertEqual(cfg["kakao_js_key"], "80f346bbd4011e9c152e5fce65ff3900")
            self.assertEqual(cfg["google_client_id"], "")
            self.assertTrue(cfg["sheet_endpoint"].startswith("https://script.google.com/"))
            for frag in ("loginCard", "btnGoogle", "btnKakao", "CUSTOMER_SYNC", "issuljido.auth.v1"):
                self.assertIn(frag, html, frag)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
