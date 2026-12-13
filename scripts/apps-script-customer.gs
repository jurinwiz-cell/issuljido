/**
 * 있을지도_참여DB — Apps Script 웹앱 (v2, 2026-12-14 · 고객정보(customer) 추가)
 *
 * 「온가게 이쓸지도」 (https://jurinwiz-cell.github.io/issuljido/) 의 저장소입니다.
 * v1(2026-12-12)에 있던 7가지 type(news·vote·survey·report·owner_pass·favorite·
 * sign_request)은 **손대지 않고 그대로** 두고, 구글·카카오 로그인 고객의 기록을 담는
 * `customer` 를 더했습니다. 이 파일 하나를 그대로 붙여넣으면 v2가 됩니다.
 *
 * 대상 스프레드시트: 있을지도_참여DB
 *   https://docs.google.com/spreadsheets/d/1kaxKOzrt13GPUJ9AbT3_8CNDPIQfe4zoTLa5EyBMVKE/edit
 *
 * ── 새 버전 웹앱 배포 방법 (v1 → v2) ──────────────────────────────────────
 *  1) 위 스프레드시트를 열고 → 확장 프로그램 → Apps Script
 *     (시트에 붙은(bound) 스크립트면 아래 SPREADSHEET_ID 는 비워 둡니다. 그대로 두세요.)
 *  2) 편집기에서 Code.gs 를 열어 **이 파일 내용 전체로 바꿔 붙여넣기** → 저장(Ctrl+S)
 *     · v1 코드에 다른 함수를 더 만들어 두었다면, 이 파일의 doGet/doPost 와 이름이
 *       겹치지 않는지 확인하세요(이 파일은 doGet/doPost 를 각각 하나만 둡니다).
 *  3) 배포 → **배포 관리** → 오른쪽 위 연필(편집) → 버전: **새 버전** → 배포
 *     · "다음 사용자로 실행": 나
 *     · "액세스 권한": 모든 사용자  (익명 방문자도 제보·찜·고객 기록을 남길 수 있어야 함)
 *     · ⚠️ '새 배포'로 만들면 /exec 주소가 **바뀝니다**. 꼭 '배포 관리 → 편집 → 새 버전'으로
 *       올려야 지금 쓰는 주소(.../exec)가 그대로 유지됩니다.
 *  4) 배포 후 주소가 그대로인지 확인:
 *       https://script.google.com/macros/s/AKfycbzbDqhe3s-ta3lQFX6YJMtLSPPFwybn8Fh-A0xk5WJubVv7qvrRpWKTEwOFjFdbYmR9/exec?type=ping
 *     → {"ok":true,"pong":true,...,"types":[... "customer"]} 가 보이면 v2 배포 완료.
 *  5) 웹 화면(issuljido)은 새 주소를 넣을 필요 없이 바로 'customer' 를 쓰기 시작합니다.
 *     (v2 배포 전에는 서버가 {"ok":false,"error":"unknown type: customer"} 를 돌려주고,
 *      화면은 "브라우저에 저장됨 (시트 연동 준비 대기)" 로 조용히 넘어갑니다.)
 *
 * ── 고객정보 시트 (탭 이름: 고객정보) ─────────────────────────────────────
 *  1행 헤더(이 순서 그대로, A1:O1):
 *    customer_id  provider  name  email  dongs  cats  groups  pins  favs
 *    pass_used    recent    mymode  owner_place  updated_at  created_at
 *  · customer_id = "google:<sub>" 또는 "kakao:<회원번호>" — 한 사람 = 한 줄(upsert).
 *  · 배열/객체 열(dongs·cats·groups·pins·favs·pass_used·recent)은 **JSON 문자열**로 저장하고,
 *    조회할 때 다시 배열/객체로 풀어서 돌려줍니다.
 *
 * ── 규격 ─────────────────────────────────────────────────────────────────
 * POST  Content-Type: text/plain;charset=utf-8   (CORS 사전요청 회피용, 프론트 규격)
 *   { "type": "customer",
 *     "payload": { "customer_id": "google:123...", "provider": "google", "name": "...",
 *                  "email": "...", "dongs": [], "cats": [], "groups": [], "pins": {...},
 *                  "favs": [], "pass_used": {...}, "recent": [], "mymode": "cust",
 *                  "owner_place": "" },
 *     "ts": "2026-12-14 02:10" }
 *   → { "ok": true, "id": "customer:google:123...", "sheet": "고객정보",
 *       "created": true|false, "updated": true|false }
 *   · customer_id 가 이미 있으면 그 줄을 **덮어쓰기(upsert)** 하고 created_at 은 그대로 둡니다.
 *   · 새 고객이면 줄을 더하고 created_at = updated_at = ts 로 채웁니다.
 *
 * GET   ?type=customer&customer_id=google:123...
 *   → { "ok": true, "customer": { customer_id, provider, name, email, dongs:[...], cats:[...],
 *        groups:[...], pins:{...}, favs:[...], pass_used:{...}, recent:[...], mymode,
 *        owner_place, updated_at, created_at } }
 *   · 그런 customer_id 가 없으면 { "ok": true, "customer": null }
 *   · customer_id 없이 부르면 { "ok": true, "customer": null, "note": "customer_id required" }
 *
 * GET   ?type=customer&all=1   → { "ok": true, "count": 12, "items": [ {customer_id, provider,
 *        name, updated_at, created_at}, ... ] }   (관리용 요약 — 개인 기록 본문은 넣지 않음)
 *
 * 기존 규격(그대로 유지)
 *   POST { "type": "news|vote|survey|report|owner_pass|favorite|sign_request", "payload": {...}, "ts": "..." }
 *   GET  ?type=news|vote|survey|report|owner_pass|favorite|sign_request  → { ok:true, items:[...] }
 *   GET  ?type=ping → { ok:true, pong:true, sheet:"있을지도_참여DB", time:"..." }
 *   GET  (type 없음) → { ok:true, sheet:"...", types:[...] }  (설치 확인용)
 ******************************************************************************/

/* ── 대상 스프레드시트 ────────────────────────────────────────────────────
 * 시트에 붙인(bound) 스크립트로 배포하면 '' 로 두세요(권장).
 * 독립 스크립트(standalone)에서 쓰려면 이 줄에 위 스프레드시트 ID 를 넣으세요. */
var SPREADSHEET_ID = '';

/* ── 탭 이름 ─────────────────────────────────────────────────────────────── */
var SHEETS = {
  news: '오늘소식',
  vote: '마크투표',
  survey: '시민설문',
  report: '정보제보',
  owner_pass: '가게패스_찜',   /* 가게주인 온가게 패스 설정 — 찜과 같은 탭, action 으로 구분 */
  favorite: '가게패스_찜',     /* 방문자 찜(즐겨찾기) — 프론트 syncFav */
  sign_request: '안내판QR신청',
  customer: '고객정보'          /* v2 — 구글·카카오 로그인 고객의 관심·찜·패스 기록 */
};

/* ── 탭별 1행 헤더 (시트에 이미 있으면 그대로 쓰고, 비어 있으면 이 값으로 채운다) ── */
var HEADERS = {
  '오늘소식': ['id', 'ts', 'store_id', 'store_name', 'title', 'body', 'image_url', 'author', 'status'],
  '마크투표': ['id', 'ts', 'store_id', 'store_name', 'mark', 'voter_id', 'comment'],
  '시민설문': ['id', 'ts', 'question_id', 'answer', 'respondent_id', 'comment'],
  '정보제보': ['id', 'ts', 'store_name', 'dong', 'address', 'phone', 'hours', 'reporter', 'note', 'status'],
  '가게패스_찜': ['id', 'ts', 'store_id', 'store_name', 'user_id', 'action', 'placeId', 'nick', 'memo', 'note'],
  '안내판QR신청': ['id', 'ts', 'store_name', 'owner_name', 'phone', 'address', 'install_place', 'note', 'status'],
  '고객정보': ['customer_id', 'provider', 'name', 'email', 'dongs', 'cats', 'groups', 'pins',
              'favs', 'pass_used', 'recent', 'mymode', 'owner_place', 'updated_at', 'created_at']
};

/* 찜으로 기록하는 action 값 — 이 값들만 favorite 조회에 포함한다. */
var FAV_ACTIONS = ['add', 'favorite', 'fav', 'on'];
var FAV_REMOVE = ['remove', 'unfavorite', 'off', 'delete'];

/* 고객정보 열 가운데 JSON 으로 넣고 빼는 열 — 타입은 'array' 또는 'object'. */
var CUSTOMER_JSON_COLS = {
  dongs: 'array', cats: 'array', groups: 'array', pins: 'object',
  favs: 'array', pass_used: 'object', recent: 'array'
};
/* 이 열들은 문자열 그대로 쓴다. */
var CUSTOMER_TEXT_COLS = ['customer_id', 'provider', 'name', 'email', 'mymode', 'owner_place', 'updated_at', 'created_at'];

/* ── POST ────────────────────────────────────────────────────────────────── */
function doPost(e) {
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(20000);
  } catch (lockErr) {
    return json_({ ok: false, error: 'busy: ' + lockErr });
  }
  try {
    var raw = (e && e.postData && e.postData.contents) || '';
    if (!raw && e && e.parameter && e.parameter.payload) raw = e.parameter.payload;

    var data = {};
    try {
      data = JSON.parse(raw || '{}');
    } catch (parseErr) {
      return json_({ ok: false, error: 'bad json: ' + parseErr });
    }
    if (typeof data === 'string') data = JSON.parse(data); /* 이중 인코딩 방어 */

    var type = String(data.type || '').trim();
    var payload = (data.payload && typeof data.payload === 'object') ? data.payload : {};
    var ts = data.ts || nowText_();

    /* v2 — 고객정보는 한 줄을 찾아 고쳐 쓰는 upsert 라서 다른 type 과 따로 처리한다. */
    if (type === 'customer') return saveCustomer_(payload, ts);

    if (!SHEETS[type]) return json_({ ok: false, error: 'unknown type: ' + type });

    var id = makeId_(type);

    var sheetName = SHEETS[type];
    var sheet = getSheet_(sheetName);
    var headers = ensureHeaders_(sheet, sheetName);

    var built = buildRow_(type, id, ts, payload, headers);

    var row = headers.map(function (h) { return built.values[h] === undefined ? '' : built.values[h]; });
    sheet.appendRow(row);
    if (sheet.getLastRow() === 2) { /* 첫 데이터 행이 들어오면 id 열은 글자로 고정 */
      try { sheet.getRange(2, 1, 1, headers.length).setNumberFormat('@'); } catch (fmtErr) {}
    }

    return json_({ ok: true, id: id, sheet: sheetName, dropped: built.dropped });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  } finally {
    try { lock.releaseLock(); } catch (e2) {}
  }
}

/* ── GET ─────────────────────────────────────────────────────────────────── */
function doGet(e) {
  try {
    var type = String((e && e.parameter && e.parameter.type) || '').trim();
    var ss = targetSheet_();

    if (type === 'ping') {
      return json_({ ok: true, pong: true, sheet: ss.getName(), time: nowText_(),
                     types: Object.keys(SHEETS), version: 2 });
    }
    if (!type) {
      return json_({ ok: true, sheet: ss.getName(), types: Object.keys(SHEETS), version: 2 });
    }
    if (!SHEETS[type]) return json_({ ok: false, error: 'unknown type: ' + type });

    /* v2 — 고객 한 사람의 기록 */
    if (type === 'customer') return json_(readCustomer_(e));

    var sheet = getSheet_(SHEETS[type]);
    var headers = ensureHeaders_(sheet, SHEETS[type]);
    var rows = readRows_(sheet, headers);

    if (type === 'favorite') return json_({ ok: true, items: favorites_(rows) });
    if (type === 'owner_pass') {
      return json_({ ok: true, items: rows.filter(function (r) {
        var a = String(r.action || '');
        return a === 'pass_on' || a === 'pass_off';
      }) });
    }
    return json_({ ok: true, items: rows });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  }
}

/* ── 고객정보: 읽기 ──────────────────────────────────────────────────────── */
function readCustomer_(e) {
  var p = (e && e.parameter) || {};
  var sheetName = SHEETS.customer;
  var sheet = getSheet_(sheetName);
  var headers = ensureHeaders_(sheet, sheetName);
  var grid = customerGrid_(sheet, headers);

  /* 관리용 요약 — 개인 기록 본문(찜·관심)은 돌려주지 않는다. */
  if (String(p.all || '') === '1') {
    var items = [];
    grid.rows.forEach(function (row) {
      var rec = customerRecord_(headers, row);
      if (!rec.customer_id) return;
      items.push({ customer_id: rec.customer_id, provider: rec.provider || '',
                   name: rec.name || '', mymode: rec.mymode || '',
                   updated_at: rec.updated_at || '', created_at: rec.created_at || '' });
    });
    return { ok: true, count: items.length, items: items };
  }

  var cid = String(p.customer_id || '').trim();
  if (!cid) return { ok: true, customer: null, note: 'customer_id required' };

  var found = null;
  grid.rows.forEach(function (row) {
    if (found) return;
    if (String(row[grid.idCol] || '').trim() === cid) found = row;
  });
  if (!found) return { ok: true, customer: null };
  return { ok: true, customer: customerRecord_(headers, found) };
}

/* ── 고객정보: 저장(upsert) ──────────────────────────────────────────────── */
function saveCustomer_(p, ts) {
  p = (p && typeof p === 'object') ? p : {};
  var cid = String(p.customer_id || '').trim();
  if (!cid) return json_({ ok: false, error: 'customer_id required' });

  var sheetName = SHEETS.customer;
  var sheet = getSheet_(sheetName);
  var headers = ensureHeaders_(sheet, sheetName);
  var grid = customerGrid_(sheet, headers);
  if (grid.idCol < 0) return json_({ ok: false, error: 'header missing: customer_id' });

  var provider = String(p.provider || '').trim();
  if (!provider) provider = cid.split(':')[0] || '';

  var now = ts || nowText_();
  var rowIndex = findRowIndex_(grid, cid);   /* 1부터 세는 시트 줄 번호, 없으면 -1 */
  var isNew = rowIndex < 0;
  var created = now;
  if (!isNew) {
    /* created_at 은 처음 만든 시각을 그대로 둔다. */
    var old = customerRecord_(headers, grid.rows[rowIndex - grid.startRow]);
    if (old && old.created_at) created = old.created_at;
  }

  /* 헤더 순서대로 한 줄을 만든다 — 모르는 열은 빈 칸. */
  var values = {
    customer_id: cid,
    provider: provider,
    name: str_(p.name),
    email: str_(p.email),
    dongs: jsonCell_(p.dongs, 'array'),
    cats: jsonCell_(p.cats, 'array'),
    groups: jsonCell_(p.groups, 'array'),
    pins: jsonCell_(p.pins, 'object'),
    favs: jsonCell_(p.favs, 'array'),
    pass_used: jsonCell_(p.pass_used, 'object'),
    recent: jsonCell_(p.recent, 'array'),
    mymode: str_(p.mymode),
    owner_place: str_(p.owner_place),
    updated_at: now,
    created_at: created
  };
  var row = headers.map(function (h) { return values[h] === undefined ? '' : values[h]; });

  var width = Math.max(sheet.getLastColumn(), headers.length, 1);
  while (row.length < width) row.push('');

  if (isNew) {
    sheet.appendRow(row);
    if (sheet.getLastRow() === 2) {
      try { sheet.getRange(2, 1, 1, width).setNumberFormat('@'); } catch (fmtErr) {}
    }
  } else {
    /* 기존 줄은 헤더 폭만큼만 다시 쓴다(오른쪽에 따로 적어 둔 메모는 건드리지 않는다). */
    sheet.getRange(rowIndex, 1, 1, headers.length).setValues([row.slice(0, headers.length)]);
  }

  return json_({ ok: true, id: 'customer:' + cid, customer_id: cid, sheet: sheetName,
                 created: isNew, updated: !isNew });
}

/* customer_id 가 있는 줄 번호(1부터). 없으면 -1. */
function findRowIndex_(grid, cid) {
  for (var i = 0; i < grid.rows.length; i++) {
    if (String(grid.rows[i][grid.idCol] || '').trim() === cid) return grid.startRow + i;
  }
  return -1;
}

/* 고객정보 시트의 헤더·데이터 행(customer_id 열 위치 포함) */
function customerGrid_(sheet, headers) {
  var idCol = headers.indexOf('customer_id');
  var rows = [];
  var lastRow = sheet.getLastRow();
  if (idCol >= 0 && lastRow >= 2) {
    var width = Math.max(sheet.getLastColumn(), headers.length, 1);
    rows = sheet.getRange(2, 1, lastRow - 1, width).getValues().filter(function (r) {
      return r.some(function (c) { return c !== '' && c !== null; });
    });
  }
  return { idCol: idCol, startRow: 2, rows: rows };
}

/* 시트 한 줄 → 고객 객체 (JSON 열은 풀고, 날짜는 글자로) */
function customerRecord_(headers, row) {
  var rec = {};
  headers.forEach(function (h, i) {
    if (!h) return;
    var v = row[i];
    if (v instanceof Date) v = Utilities.formatDate(v, 'Asia/Seoul', 'yyyy-MM-dd HH:mm');
    if (CUSTOMER_JSON_COLS[h]) rec[h] = jsonParse_(v, CUSTOMER_JSON_COLS[h]);
    else rec[h] = (v === undefined || v === null) ? '' : v;
  });
  /* 사본에 없던 열도 프론트가 기대하는 모양으로 채운다. */
  Object.keys(CUSTOMER_JSON_COLS).forEach(function (k) {
    if (rec[k] === undefined) rec[k] = jsonParse_('', CUSTOMER_JSON_COLS[k]);
  });
  CUSTOMER_TEXT_COLS.forEach(function (k) {
    if (rec[k] === undefined || rec[k] === null) rec[k] = '';
  });
  return rec;
}

/* 빈 칸이면 기본값, JSON 이면 풀고, 깨진 문자열이면 원문 그대로 둔다. */
function jsonParse_(v, kind) {
  var empty = (kind === 'object') ? {} : [];
  if (v === undefined || v === null) return empty;
  var s = String(v).trim();
  if (!s) return empty;
  try {
    var parsed = JSON.parse(s);
    if (parsed === null || parsed === undefined) return empty;
    if (kind === 'array') return (Object.prototype.toString.call(parsed) === '[object Array]') ? parsed : [parsed];
    return (typeof parsed === 'object' && Object.prototype.toString.call(parsed) !== '[object Array]') ? parsed : { value: parsed };
  } catch (e) {
    return s;   /* 사람이 손으로 적은 글은 잃지 않는다 */
  }
}

/* 값 → 시트에 넣을 JSON 문자열 (이미 문자열이면 그대로) */
function jsonCell_(v, kind) {
  if (v === undefined || v === null || v === '') return '';
  if (typeof v === 'string') return v;
  if (Object.prototype.toString.call(v) === '[object Array]') return JSON.stringify(v);
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

function str_(v) {
  if (v === undefined || v === null) return '';
  if (Object.prototype.toString.call(v) === '[object Array]') return v.join(', ');
  return String(v);
}

/* ── 프론트 payload → 시트 한 줄 (기존 7개 type) ─────────────────────────── */
function buildRow_(type, id, ts, p, headers) {
  var values = { id: id, ts: ts };
  var consumed = { when: 1 };  /* when 은 ts 열로 옮겨 담는다 */

  function put(col, val) {
    if (val === undefined || val === null || val === '') return;
    if (headers.indexOf(col) < 0) return;
    values[col] = val;
  }
  function take(keys) {
    (keys || []).forEach(function (k) { consumed[k] = 1; });
  }
  function text(v) {
    if (v === undefined || v === null) return '';
    if (Object.prototype.toString.call(v) === '[object Array]') return v.join(', ');
    return String(v);
  }

  if (type === 'news') {
    /* 오늘소식 폼: {name, kind, text, tel} · 가게이야기 3문항: {name, kind:'가게 이야기', start, value, word, tel} */
    var body = text(p.body) || text(p.text);
    if (p.start || p.value || p.word) {
      body = [p.start ? '계기: ' + text(p.start) : '',
              p.value ? '가치: ' + text(p.value) : '',
              p.word ? '한마디: ' + text(p.word) : ''].filter(String).join('\n');
    }
    put('store_id', text(p.store_id));
    put('store_name', text(p.store_name || p.name));
    put('title', text(p.title || p.kind));
    put('body', body);
    put('image_url', text(p.image_url || p.image));
    put('author', text(p.author || p.tel));
    put('status', text(p.status) || 'new');
    take(['store_id', 'store_name', 'name', 'title', 'kind', 'body', 'text',
          'image_url', 'image', 'author', 'tel', 'status', 'start', 'value', 'word']);

  } else if (type === 'vote') {
    /* {label, name, when} — mark 는 투표한 표시 */
    var mark = text(p.mark || p.label);
    put('store_id', text(p.store_id));
    put('store_name', text(p.store_name || p.name));
    put('mark', mark);
    put('voter_id', text(p.voter_id || p.uid));
    put('comment', text(p.comment || (p.label && p.label !== mark ? 'label: ' + text(p.label) : '')));
    take(['store_id', 'store_name', 'name', 'mark', 'label', 'voter_id', 'uid', 'comment']);

  } else if (type === 'survey') {
    /* {good:[], want:[], pass:'', passWant:[], wish:''} — 제출 1건 = 1줄 */
    var ans = p.answer;
    if (!ans) {
      ans = JSON.stringify({
        good: p.good || [], want: p.want || [], pass: p.pass || '', passWant: p.passWant || []
      });
    }
    put('question_id', text(p.question_id) || '온가게설문');
    put('answer', text(ans));
    put('respondent_id', text(p.respondent_id || p.uid));
    put('comment', text(p.comment || p.wish));
    take(['question_id', 'answer', 'good', 'want', 'pass', 'passWant', 'respondent_id', 'uid', 'comment', 'wish']);

  } else if (type === 'report') {
    /* {name, dong, address, phone, opened_at, cat, features:[], text, when} */
    var note = text(p.note);
    if (!note) {
      var rest = {};
      if (p.id) rest.local_id = p.id;          /* 브라우저가 붙인 임시 id */
      if (p.text) rest.text = p.text;
      if (p.opened_at) rest.opened_at = p.opened_at;
      if (p.cat) rest.cat = p.cat;
      if (p.features) rest.features = p.features;
      if (Object.keys(rest).length) note = JSON.stringify(rest);
    }
    put('store_name', text(p.store_name || p.name));
    put('dong', text(p.dong));
    put('address', text(p.address));
    put('phone', text(p.phone));
    put('hours', text(p.hours));
    put('reporter', text(p.reporter));
    put('note', note);
    put('status', text(p.status) || 'new');
    take(['store_name', 'name', 'dong', 'address', 'phone', 'hours', 'reporter',
          'note', 'status', 'text', 'opened_at', 'cat', 'features', 'id']);

  } else if (type === 'owner_pass') {
    /* {placeId, name, on:bool, benefit, updated} */
    var passOn = (p.on === true || p.on === 'true' || p.on === 1 || p.on === '1');
    put('store_id', text(p.store_id || p.placeId));
    put('store_name', text(p.store_name || p.name));
    put('user_id', text(p.user_id || p.uid));
    put('action', text(p.action) || (passOn ? 'pass_on' : 'pass_off'));
    put('placeId', text(p.placeId || p.store_id));
    put('nick', text(p.nick));
    put('memo', text(p.memo || p.benefit));
    put('note', text(p.note) || JSON.stringify({ on: passOn, benefit: text(p.benefit) }));
    take(['store_id', 'store_name', 'name', 'user_id', 'uid', 'action', 'placeId',
          'nick', 'memo', 'benefit', 'note', 'on', 'updated']);

  } else if (type === 'favorite') {
    /* {placeId, name, action:'add'|'remove', uid, when} */
    var act = String(p.action || 'add').toLowerCase();
    if (FAV_REMOVE.indexOf(act) >= 0) act = 'remove';
    else act = 'add';
    put('store_id', text(p.store_id || p.placeId));
    put('store_name', text(p.store_name || p.name));
    put('user_id', text(p.user_id || p.uid));
    put('action', act);
    put('placeId', text(p.placeId || p.store_id));
    put('nick', text(p.nick));
    put('memo', text(p.memo || p.note));
    take(['store_id', 'store_name', 'name', 'user_id', 'uid', 'action', 'placeId', 'nick', 'memo', 'note']);

  } else if (type === 'sign_request') {
    /* {name, tel, kinds:[], note, when} */
    put('store_name', text(p.store_name || p.name));
    put('owner_name', text(p.owner_name));
    put('phone', text(p.phone || p.tel));
    put('address', text(p.address));
    put('install_place', text(p.install_place || p.kinds));
    put('note', text(p.note));
    put('status', text(p.status) || 'new');
    take(['store_name', 'name', 'owner_name', 'phone', 'tel', 'address',
          'install_place', 'kinds', 'note', 'status']);
  }

  /* 매핑하지 못한 나머지 필드는 note / comment 열이 있으면 JSON 으로 보관한다. */
  var backupCol = headers.indexOf('note') >= 0 ? 'note'
                : (headers.indexOf('comment') >= 0 ? 'comment' : '');
  var leftover = {};
  Object.keys(p).forEach(function (k) {
    if (consumed[k]) return;
    var v = p[k];
    if (v === undefined || v === null || v === '') return;
    leftover[k] = v;
  });
  var dropped = Object.keys(leftover);
  if (backupCol && dropped.length) {
    var prev = values[backupCol];
    if (!prev) {
      values[backupCol] = JSON.stringify(leftover);
      dropped = [];
    } else {
      /* 이미 적힌 값이 JSON 객체면 합쳐서, 아니면 원문을 건드리지 않고 남긴다. */
      var merged = null;
      try {
        var parsed = JSON.parse(String(prev));
        if (parsed && typeof parsed === 'object' && !(parsed instanceof Array)) {
          dropped.forEach(function (k) { parsed[k] = leftover[k]; });
          merged = JSON.stringify(parsed);
        }
      } catch (mergeErr) { merged = null; }
      if (merged) { values[backupCol] = merged; dropped = []; }
    }
  }
  return { values: values, dropped: dropped };
}

/* ── 찜(favorite) 조회 — placeId 별 마지막 상태 ──────────────────────────── */
function favorites_(rows) {
  var latest = {};   /* placeId → { placeId, nick, memo, action, name, user_id, ts } */
  rows.forEach(function (r) {
    var pid = String(r.placeId || r.store_id || '');
    var act = String(r.action || '').toLowerCase();
    if (!pid) return;
    if (FAV_ACTIONS.indexOf(act) < 0 && FAV_REMOVE.indexOf(act) < 0) return; /* owner_pass 행 제외 */
    latest[pid] = {
      placeId: pid,
      nick: String(r.nick || r.user_id || ''),
      memo: String(r.memo || ''),
      action: act,
      name: String(r.store_name || ''),
      user_id: String(r.user_id || ''),
      ts: String(r.ts || '')
    };
  });
  return Object.keys(latest).map(function (k) { return latest[k]; });
}

/* ── 시트·헤더·읽기 도우미 ───────────────────────────────────────────────── */
function targetSheet_() {
  return SPREADSHEET_ID ? SpreadsheetApp.openById(SPREADSHEET_ID) : SpreadsheetApp.getActiveSpreadsheet();
}

function getSheet_(name) {
  var ss = targetSheet_();
  return ss.getSheetByName(name) || ss.insertSheet(name);
}

function ensureHeaders_(sheet, sheetName) {
  var want = HEADERS[sheetName] || [];
  var lastCol = Math.max(sheet.getLastColumn(), 1);
  var cur = sheet.getRange(1, 1, 1, lastCol).getValues()[0].map(function (v) { return String(v || '').trim(); });
  var filled = cur.filter(function (v) { return v !== ''; });
  if (!filled.length && want.length) {
    sheet.getRange(1, 1, 1, want.length).setValues([want]);
    return want.slice();
  }
  if (want.length && filled.length < want.length) {
    /* 헤더가 일부만 있으면 모자란 만큼 오른쪽에 채운다(기존 값은 건드리지 않는다). */
    sheet.getRange(1, 1, 1, want.length).setValues([want]);
    return want.slice();
  }
  return filled.length ? cur : want;
}

function readRows_(sheet, headers) {
  var lastRow = sheet.getLastRow();
  if (lastRow < 2) return [];
  var width = Math.max(sheet.getLastColumn(), headers.length, 1);
  var vals = sheet.getRange(2, 1, lastRow - 1, width).getValues();
  var out = [];
  vals.forEach(function (row) {
    var empty = row.every(function (c) { return c === '' || c === null; });
    if (empty) return;
    var o = {};
    headers.forEach(function (h, i) {
      if (!h) return;
      var v = row[i];
      o[h] = (v instanceof Date) ? Utilities.formatDate(v, 'Asia/Seoul', 'yyyy-MM-dd HH:mm') : v;
    });
    out.push(o);
  });
  return out;
}

function makeId_(type) {
  return type + '_' + Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyyMMdd') + '_' +
    Utilities.getUuid().replace(/-/g, '').slice(0, 8);
}

function nowText_() {
  return Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm');
}

function json_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
