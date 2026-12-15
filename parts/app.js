(function () {
  'use strict';

  var D = window.__ISSULJIDO__ || { places: [], dongs: [], stats: {} };
  var PLACES = D.places || [];
  var DONGS = D.dongs || [];
  var META = D.meta || {};
  var OG = D.ongage || { places: [], groups: [], survey: {}, types: {}, marks: [], counts: {} };
  /* 광명사랑화폐 — 가맹점 목록은 data/gmoney.json 에서 레이어를 켤 때만 받아 온다. */
  var GMD = D.gmoneyMeta || {};
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ESC[c]; }); }
  function fmt(n) { return Number(n || 0).toLocaleString('ko-KR'); }
  function tokens(q) { return String(q || '').toLowerCase().split(/\s+/).filter(Boolean); }
  function hl(text, q) {
    var t = esc(text);
    var toks = tokens(q).map(function (x) { return esc(x).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); });
    if (!toks.length) return t;
    try { return t.replace(new RegExp('(' + toks.join('|') + ')', 'gi'), '<mark>$1</mark>'); }
    catch (e) { return t; }
  }

  /* ---------------------------------------------------------------- 설정·저장 어댑터
     · 모든 참여 기록은 먼저 이 브라우저(localStorage)에 저장한다.
     · data/config.json 의 sheet_endpoint(Apps Script 웹앱) 나 api_base_url(팀 서버)이
       채워지면 같은 payload 를 서버로도 POST 한다(값만 넣으면 전환).
       규격: POST {type:"news|vote|survey|report|owner_pass|sign_request", payload, ts}
       Content-Type: text/plain;charset=utf-8  — Apps Script 의 CORS 사전요청을 피하는 규격.
     · 서버가 없거나 실패하면 대기열(issuljido.queue.v1)에 모아 두고, 다음 저장이나
       새로 열 때 다시 보낸다. 화면은 언제나 로컬 기록으로 그리므로 오프라인에서도 동작한다. */
  var CFG = window.__ISSULJIDO_CONFIG__ || {};
  var STORE = (function () {
    var QKEY = 'issuljido.queue.v1';
    var S = { sheet: String(CFG.sheet_endpoint || ''), api: String(CFG.api_base_url || ''),
      status: 'local', error: '', busy: false, sent: 0 };

    function endpoint() {
      if (S.sheet) return S.sheet;
      if (S.api) return S.api.replace(/\/+$/, '') + '/api/store';
      return '';
    }
    function remote() { return !!endpoint(); }
    function q() { var v = lsGet(QKEY, []); return Array.isArray(v) ? v : []; }
    function setQv(v) { lsSet(QKEY, v.slice(-200)); paint(); }
    function label() {
      if (!remote()) return '이 브라우저';
      if (S.status === 'sheet') return '서버 저장됨';
      if (S.status === 'fail') return '서버 연결 대기';
      return '서버 저장 준비';
    }
    function paint() {
      var b = document.getElementById('syncBadge');
      if (!b) return;
      b.textContent = '저장: ' + label() + (remote() && q().length ? ' (' + q().length + '건 대기)' : '');
      b.classList.toggle('ok', remote() && S.status === 'sheet');
      b.classList.toggle('wait', remote() && S.status === 'fail');
      b.title = remote() ? endpoint() : 'data/config.json 의 sheet_endpoint(또는 api_base_url)를 채우면 서버로도 저장합니다.';
    }
    function flush() {
      if (!remote() || S.busy) { paint(); return Promise.resolve(false); }
      if (!window.fetch) { S.status = 'fail'; S.error = 'fetch 미지원'; paint(); return Promise.resolve(false); }
      var list = q();
      if (!list.length) { S.status = 'sheet'; paint(); return Promise.resolve(true); }
      var item = list[0];
      S.busy = true;
      var req;
      try {
        req = fetch(endpoint(), {
          method: 'POST', mode: 'cors', cache: 'no-store',
          headers: { 'Content-Type': 'text/plain;charset=utf-8' },
          /* 서버로는 규격 그대로 {type, payload, ts} 만 보낸다(대기열 id 는 로컬용). */
          body: JSON.stringify({ type: item.type, payload: item.payload, ts: item.ts })
        });
      } catch (e) {
        S.busy = false; S.status = 'fail'; S.error = String(e && e.message || e); paint();
        return Promise.resolve(false);
      }
      return req.then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        S.sent++;
        S.error = '';
        S.busy = false;
        setQv(q().filter(function (x) { return x.qid !== item.qid; }));
        S.status = 'sheet';
        paint();
        return flush();
      }).catch(function (e) {
        S.busy = false;
        S.status = 'fail';
        S.error = String((e && e.message) || e);
        paint();
        return false;
      });
    }
    function save(type, payload) {
      var item = { qid: 'q' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
        type: type, payload: payload, ts: nowText() };
      setQv(q().concat([item]));
      S.status = remote() ? 'sheet' : 'local';
      paint();
      if (!remote()) return Promise.resolve({ ok: false, mode: 'local', item: item });
      return flush().then(function () { return { ok: S.status === 'sheet', mode: S.status, item: item }; });
    }
    /* 읽기(GET) — 지금은 가게주인 마이페이지의 찜 기록(favorite)만 받아 온다. */
    function pull(type) {
      if (!remote() || !window.fetch) return Promise.resolve(null);
      var base = endpoint();
      var url = base + (base.indexOf('?') >= 0 ? '&' : '?') + 'type=' + encodeURIComponent(type);
      return fetch(url, { method: 'GET', mode: 'cors', cache: 'no-store' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (d) {
        var rows = Array.isArray(d) ? d : ((d && (d.rows || d.items)) || []);
        if (type === 'favorite' && Array.isArray(rows)) lsSet('issuljido.favsync.v1', rows);
        S.status = 'sheet'; paint();
        return rows;
      }).catch(function (e) {
        S.status = 'fail'; S.error = String((e && e.message) || e); paint();
        return null;
      });
    }
    return {
      save: save, flush: flush, pull: pull, endpoint: endpoint, remote: remote, paint: paint,
      pending: function () { return q().length; },
      last: function () { return q(); },
      setEndpoint: function (sheet, api) {
        S.sheet = String(sheet || '');
        if (api != null) S.api = String(api || '');
        S.status = remote() ? 'sheet' : 'local';
        paint();
        if (remote()) flush();
        return endpoint();
      },
      status: function () {
        return { mode: remote() ? 'remote' : 'local', endpoint: endpoint(), state: S.status,
          pending: q().length, sent: S.sent, error: S.error };
      },
      types: function () { return ['news', 'survey', 'report', 'owner_pass', 'sign_request', 'favorite']; }
    };
  })();
  function setSyncBadge() { try { STORE.paint(); } catch (e) {} }

  /* ---------------------------------------------------------------- 고객 로그인 · 고객정보 시트 동기화
     "시트연동방식으로 하고 추후에 db구축" — 로그인한 고객의 관심·찜·패스 기록을
     「있을지도_참여DB」의 고객정보 시트 한 줄(customer_id 기준 upsert)로 쌓는다.

     · 로그인 전에는 예전과 100% 같다 — localStorage 에만 저장하고 서버로 아무것도 보내지 않는다.
     · 로그인 직후: GET ?type=customer&customer_id=… 로 시트 기록을 받아 이 브라우저 기록과 병합하고,
       시트에 없던 고객이면 지금 기록을 그대로 올린다(첫 마이그레이션).
     · 고객이 무언가 바꾸면(관심 동네·분야·그룹, 칩 고정, 찜, 패스 체크, 최근 본 가게, 고객/사장님
       모드, 내 가게) 600ms 디바운스로 POST {type:'customer', payload, ts} 를 보낸다.
     · 시트 앱스크립트가 아직 customer 를 모르면("unknown type: customer") 화면은
       "브라우저에 저장됨 (시트 연동 준비 대기)" 로 알리고 멈추지 않는다. */
  var AUTHKEY = 'issuljido.auth.v1';
  var AUTH = (function () {
    var v = lsGet(AUTHKEY, null);
    if (!v || typeof v !== 'object' || !v.customer_id) return null;
    return {
      customer_id: String(v.customer_id), provider: String(v.provider || ''),
      name: String(v.name || ''), email: String(v.email || ''), since: String(v.since || '')
    };
  })();
  var CSYNC = { state: AUTH ? 'idle' : 'off', message: '', timer: null, busy: false, queued: false, sent: 0, last: '',
    ready: false, pendingTouch: false };

  function shortTime() {
    var d = new Date(), z = function (n) { return n < 10 ? '0' + n : '' + n; };
    return z(d.getHours()) + ':' + z(d.getMinutes());
  }
  function asList(v) {
    if (Array.isArray(v)) return v;
    if (typeof v === 'string' && v) { try { var p = JSON.parse(v); return Array.isArray(p) ? p : []; } catch (e) {} }
    return [];
  }
  function asMap(v) {
    if (v && typeof v === 'object' && !Array.isArray(v)) return v;
    if (typeof v === 'string' && v) {
      try { var p = JSON.parse(v); if (p && typeof p === 'object' && !Array.isArray(p)) return p; } catch (e) {}
    }
    return {};
  }
  function uniqList(a, b) {
    var out = [], seen = {};
    (a || []).concat(b || []).forEach(function (x) {
      var k = String(x);
      if (seen[k]) return;
      seen[k] = 1; out.push(x);
    });
    return out;
  }

  var CUSTOMER_SYNC = (function () {
    function endpoint() { return STORE.endpoint(); }

    /* 고객이 고르고 저장한 것 — 시트 고객정보 열 이름과 같게 맞춘다. */
    function payload() {
      return {
        customer_id: AUTH ? AUTH.customer_id : '',
        provider: AUTH ? AUTH.provider : '',
        name: AUTH ? AUTH.name : '',
        email: AUTH ? AUTH.email : '',
        dongs: (MY.dongs || []).slice(),
        cats: (MY.cats || []).slice(),
        groups: (MY.groups || []).slice(),
        pins: getPins(),
        favs: getFavs(),
        pass_used: getPassUse(),
        recent: getRecent(),
        mymode: MYMODE === 'owner' ? 'owner' : 'cust',
        owner_place: ownerSelId()
      };
    }

    function label() {
      if (!AUTH) return '로그인 전';   /* 이 브라우저에만 저장 */
      if (!endpoint()) return '시트 미연결(브라우저 저장)';
      if (CSYNC.state === 'syncing') return '동기화 중…';
      if (CSYNC.state === 'synced') return '구글시트 동기화됨' + (CSYNC.last ? ' ' + CSYNC.last : '');
      if (CSYNC.state === 'waiting') return '브라우저 저장됨 (시트 연동 준비 대기)';
      if (CSYNC.state === 'fail') return '브라우저 저장됨 · 시트 전송 실패';
      if (CSYNC.state === 'dirty') return '시트에 저장 중…';
      if (CSYNC.state === 'local') return '시트 미연결(브라우저 저장)';
      return '시트 동기화 준비';
    }

    function paint() {
      var on = !!AUTH;
      var out = document.getElementById('loginOut'), inn = document.getElementById('loginIn');
      if (out) out.hidden = on;
      if (inn) inn.hidden = !on;
      var badge = document.getElementById('authBadge');
      if (badge) {
        badge.textContent = on ? (AUTH.provider === 'kakao' ? '카카오' : (AUTH.provider === 'google' ? 'Google' : (AUTH.provider || '로그인'))) : 'Google';
        badge.classList.toggle('kakao', on && AUTH.provider === 'kakao');
        badge.classList.toggle('off', !on);
      }
      var nm = document.getElementById('authName');
      if (nm) nm.textContent = on ? (AUTH.name || '이름 없음') : '—';
      var em = document.getElementById('authEmail');
      if (em) em.textContent = on ? (AUTH.email || '') : '';
      var st = document.getElementById('custSync');
      if (st) {
        st.textContent = label();
        st.classList.toggle('ok', on && CSYNC.state === 'synced');
        st.classList.toggle('wait', on && (CSYNC.state === 'waiting' || CSYNC.state === 'fail' || CSYNC.state === 'dirty'));
      }
      var lab = document.getElementById('hdLoginLbl');
      if (lab) lab.textContent = on ? (AUTH.provider === 'kakao' ? '카카오' : 'Google') : '로그인';
      var hd = document.getElementById('hdLogin');
      if (hd) hd.setAttribute('aria-label', on ? '내 계정: ' + (AUTH.name || AUTH.customer_id) : '로그인(선택) — 기기 간 기록 이어보기');
      var eb = document.getElementById('loginEyebrow');
      if (eb) eb.textContent = on ? '🔐 계정에 연결됨 · 다른 기기에서도 이어집니다' : '🔐 로그인은 선택 — 기기 간 이어보기용';
      var sb = document.getElementById('loginSub');
      if (sb) sb.textContent = on
        ? '로그인 없이도 모든 참여와 기록이 가능합니다. 지금은 이 기기의 기록이 계정에 연결되어 「있을지도_참여DB」 고객정보 시트에 저장되고, 다른 기기에서 로그인하면 그대로 받아 옵니다.'
        : '로그인하지 않아도 설문·의견·이야기·찜이 그대로 저장됩니다. 로그인하면 다른 기기에서도 관심 동네·찜·단골 패스가 이어집니다.';
      var cn = document.getElementById('custSyncNote');
      if (cn) cn.textContent = CSYNC.message || '바뀔 때마다 자동으로 시트에 저장합니다. 다른 기기에서 로그인하면 이 기록을 그대로 받아 옵니다.';
    }

    /* 시트로 현재 상태 한 장을 보낸다(고객정보 한 줄 upsert). */
    function post() {
      if (!AUTH) return Promise.resolve(false);
      if (!endpoint() || !window.fetch) { CSYNC.state = 'local'; paint(); return Promise.resolve(false); }
      if (CSYNC.busy) { CSYNC.queued = true; return Promise.resolve(false); }
      CSYNC.busy = true;
      CSYNC.state = 'syncing'; CSYNC.message = ''; paint();
      var body = JSON.stringify({ type: 'customer', payload: payload(), ts: nowText() });
      var req;
      try {
        req = fetch(endpoint(), {
          method: 'POST', mode: 'cors', cache: 'no-store',
          headers: { 'Content-Type': 'text/plain;charset=utf-8' }, body: body
        });
      } catch (e) {
        CSYNC.busy = false; CSYNC.state = 'fail';
        CSYNC.message = '브라우저에 저장했고 시트로는 못 보냈습니다 (' + String((e && e.message) || e) + '). [지금 동기화]로 다시 시도하세요.';
        paint(); return Promise.resolve(false);
      }
      return req.then(function (r) {
        return r.text().then(function (t) { return { ok: r.ok, text: t }; });
      }).then(function (res) {
        var d = null;
        try { d = JSON.parse(res.text); } catch (e) { d = null; }
        CSYNC.busy = false;
        if (d && d.ok) {
          CSYNC.state = 'synced'; CSYNC.sent++; CSYNC.last = shortTime(); CSYNC.message = '';
        } else if (d && /unknown type/i.test(String(d.error || ''))) {
          CSYNC.state = 'waiting';
          CSYNC.message = '브라우저에 저장됨 (시트 연동 준비 대기) — 시트 앱스크립트에 customer 코드를 붙이고 새 버전으로 배포하면 자동으로 시트에 저장됩니다.';
        } else {
          CSYNC.state = 'fail';
          CSYNC.message = '브라우저에 저장했고 시트로는 못 보냈습니다' + (d && d.error ? ' (' + String(d.error) + ')' : '') + '. [지금 동기화]로 다시 시도하세요.';
        }
        paint();
        if (CSYNC.queued) { CSYNC.queued = false; setTimeout(post, 60); }
        return CSYNC.state === 'synced';
      }).catch(function (e) {
        CSYNC.busy = false; CSYNC.state = 'fail';
        CSYNC.message = '브라우저에 저장했고 시트로는 못 보냈습니다 (' + String((e && e.message) || e) + '). [지금 동기화]로 다시 시도하세요.';
        paint();
        return false;
      });
    }

    /* 시트에서 이 고객의 기록을 받아 브라우저 기록과 병합한다. */
    function merge(c) {
      MY.dongs = uniqList(asList(c.dongs), MY.dongs);
      MY.cats = uniqList(asList(c.cats), MY.cats);
      MY.groups = uniqList(asList(c.groups), MY.groups);
      lsSet(MYKEY, MY);

      /* 찜·패스는 '지운 것'이 되살아나면 안 되므로 시트에 기록이 있으면 시트가 이긴다. */
      var sheetFavs = asList(c.favs);
      if (sheetFavs.length) lsSet(FAVKEY, sheetFavs.filter(function (id) { return !!findPlace(id); }));

      var sp = asMap(c.pass_used);
      if (Object.keys(sp).length) lsSet(PSUKEY, sp);

      var pinsSheet = asMap(c.pins);
      var pinCat = asList(pinsSheet.cat), pinOg = asList(pinsSheet.og);
      if (pinCat.length || pinOg.length) setPins({ cat: pinCat, og: pinOg });

      var re = asList(c.recent);
      if (re.length) lsSet(RECKEY, re.filter(function (id) { return !!findPlace(id); }).slice(0, 12));

      if (c.mymode === 'owner' || c.mymode === 'cust') { MYMODE = c.mymode; lsSet(MYMODEKEY, MYMODE); }
      if (c.owner_place) lsSet(OWSELKEY, String(c.owner_place));
    }

    function applyLocal() {
      renderChips(); renderOgChips(); renderList();
      setMyMode(MYMODE); renderOwner(); renderMy(); renderMyIfOpen();
    }

    function pull() {
      if (!AUTH) return Promise.resolve(null);
      if (!endpoint() || !window.fetch) { CSYNC.state = 'local'; CSYNC.ready = true; paint(); return Promise.resolve(null); }
      var base = endpoint();
      var url = base + (base.indexOf('?') >= 0 ? '&' : '?') +
        'type=customer&customer_id=' + encodeURIComponent(AUTH.customer_id);
      CSYNC.state = 'syncing'; CSYNC.message = ''; paint();
      /* 시트 기록을 받기 전에는 아무것도 보내지 않는다 — 빈 기록으로 시트를 덮어쓰면 안 된다. */
      CSYNC.ready = false;
      return fetch(url, { method: 'GET', mode: 'cors', cache: 'no-store' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (d) {
        if (!d || d.ok === false) {
          var err = d && d.error ? String(d.error) : '';
          CSYNC.state = 'fail';
          CSYNC.message = /unknown type/i.test(err)
            ? '브라우저에 저장됨 (시트 연동 준비 대기) — 시트 앱스크립트에 customer 코드를 붙이고 새 버전으로 배포하면 자동으로 시트에 저장됩니다.'
            : '시트 기록을 못 받아 왔습니다' + (err ? ' (' + err + ')' : '') + '. 이 브라우저 기록으로 계속 씁니다.';
          paint();
          finishPull();
          return null;
        }
        var c = d.customer;
        if (c && c.customer_id) { merge(c); applyLocal(); }
        finishPull();
        /* 시트에 없던 고객이면 지금 브라우저 기록을 그대로 올린다(첫 마이그레이션). */
        return post();
      }).catch(function (e) {
        CSYNC.state = 'fail';
        CSYNC.message = '시트 기록을 못 받아 왔습니다 (' + String((e && e.message) || e) + '). 이 브라우저 기록으로 계속 씁니다.';
        paint();
        finishPull();
        return null;
      });
    }

    /* 받아오기가 끝나면 그때부터 바뀐 것을 보낼 수 있다(그 사이 바뀐 게 있으면 한 번 보낸다). */
    function finishPull() {
      CSYNC.ready = true;
      if (CSYNC.pendingTouch) { CSYNC.pendingTouch = false; touch(0); }
    }

    /* 고객이 무언가 바꿨다 — 600ms 모았다가 한 번만 보낸다. 로그인 전이면 아무 일도 없다. */
    function touch(ms) {
      if (!AUTH) return;
      if (!endpoint()) { CSYNC.state = 'local'; paint(); return; }
      /* 시트 기록을 아직 못 받았으면 미뤄 둔다(빈 기록으로 덮어쓰지 않는다). */
      if (!CSYNC.ready) { CSYNC.pendingTouch = true; return; }
      clearTimeout(CSYNC.timer);
      if (CSYNC.state !== 'syncing') { CSYNC.state = 'dirty'; paint(); }
      CSYNC.timer = setTimeout(function () { post(); }, ms == null ? 600 : ms);
    }

    return {
      payload: payload, post: post, pull: pull, touch: touch, paint: paint, label: label, merge: merge,
      state: function () {
        return { loggedIn: !!AUTH, state: CSYNC.state, label: label(), message: CSYNC.message,
          endpoint: endpoint(), sent: CSYNC.sent, last: CSYNC.last };
      }
    };
  })();

  /* 고객이 바꾼 것 — 저장 코드 곳곳에서 부른다(로그인 전에는 즉시 돌아온다). */
  function customerTouch(ms) { try { if (CUSTOMER_SYNC) CUSTOMER_SYNC.touch(ms); } catch (e) {} }
  function customerPaint() { try { if (CUSTOMER_SYNC) CUSTOMER_SYNC.paint(); } catch (e) {} }

  /* ---------------------------------------------------------------- 로그인 (구글 · 카카오)
     · 구글: Google Identity Services 로 ID 토큰을 받아 customer_id = "google:<sub>".
       google_client_id 가 비어 있으면 버튼은 '관리자 설정 후 이용' 안내만 띄운다.
     · 카카오: Kakao JS SDK(2.7.4) 로 로그인 → /v2/user/me 로 회원번호·닉네임·이메일.
       customer_id = "kakao:<회원번호>". 로그인 미활성화/도메인 미등록이면 이유를 알려 준다.
     · 리디렉션으로 돌아온 경우(#id_token=…)도 받아 준다(구글 OAuth 리디렉션 방식). */
  var LOGIN = (function () {
    var GID = String(CFG.google_client_id || '');
    var KKEY = String(CFG.kakao_js_key || '');
    var KREDIR = String(CFG.kakao_redirect_uri || '');
    var gisLoading = null, asked = false;

    function redirectUri() { return KREDIR || (window.location.origin + window.location.pathname); }
    function note(id, msg) {
      var el = document.getElementById(id);
      if (!el) return;
      el.hidden = !msg;
      el.textContent = msg || '';
    }
    function errText(e) {
      try { return String((e && (e.error_description || e.msg || e.message || e.error)) || e || '알 수 없음'); }
      catch (x) { return '알 수 없음'; }
    }

    function login(provider, profile) {
      var id = String((profile && profile.id) || '').trim();
      if (!id) { toast('로그인 정보를 받지 못했습니다. 다시 시도해 주세요.'); return Promise.resolve(false); }
      AUTH = {
        customer_id: provider + ':' + id, provider: provider,
        name: String((profile && profile.name) || ''), email: String((profile && profile.email) || ''),
        since: nowText()
      };
      lsSet(AUTHKEY, AUTH);
      CSYNC.state = 'syncing'; CSYNC.message = ''; CSYNC.ready = false;
      customerPaint(); renderMy();
      var who = AUTH.name ? AUTH.name + '님' : '고객님';
      toast(who + ', 로그인했습니다. 시트에 저장된 기록을 확인합니다.');
      return CUSTOMER_SYNC.pull();
    }

    function logout(silent) {
      AUTH = null;
      try { localStorage.removeItem(AUTHKEY); } catch (e) {}
      CSYNC.state = 'off'; CSYNC.message = ''; CSYNC.timer && clearTimeout(CSYNC.timer);
      customerPaint();
      if (!silent) toast('로그아웃했습니다. 이 브라우저 기록은 그대로 남아 있습니다.');
    }

    /* ---- 구글 ---- */
    function loadGis() {
      if (window.google && google.accounts && google.accounts.id) return Promise.resolve();
      if (gisLoading) return gisLoading;
      gisLoading = new Promise(function (res, rej) {
        var s = document.createElement('script');
        s.src = 'https://accounts.google.com/gsi/client';
        s.async = true; s.defer = true;
        s.onload = function () { res(); };
        s.onerror = function () { gisLoading = null; rej(new Error('GIS 로드 실패')); };
        document.head.appendChild(s);
      });
      return gisLoading;
    }
    function parseJwt(t) {
      try {
        var parts = String(t).split('.');
        if (parts.length < 2) return null;
        var b = parts[1].replace(/-/g, '+').replace(/_/g, '/');
        while (b.length % 4) b += '=';
        var bin = atob(b), bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        var txt = (window.TextDecoder) ? new TextDecoder('utf-8').decode(bytes) : decodeURIComponent(escape(bin));
        return JSON.parse(txt);
      } catch (e) { return null; }
    }
    function onGoogleCredential(resp) {
      var p = parseJwt((resp && resp.credential) || '');
      if (!p || !p.sub) { toast('구글 로그인 정보를 읽지 못했습니다. 다시 시도해 주세요.'); return; }
      login('google', { id: p.sub, name: p.name || '', email: p.email || '' });
    }
    function googleClick() {
      if (!GID) {
        note('loginGoogleNote', '구글 로그인은 관리자가 Google Client ID 를 등록(data/config.json 의 google_client_id)하면 바로 켜집니다. 지금은 이 브라우저에만 저장됩니다.');
        toast('관리자 설정(Google Client ID 등록) 후 바로 이용할 수 있습니다.');
        return;
      }
      note('loginGoogleNote', '');
      loadGis().then(function () {
        try {
          google.accounts.id.initialize({
            client_id: GID, callback: onGoogleCredential,
            ux_mode: 'popup', auto_select: false, cancel_on_tap_outside: true
          });
          var host = document.getElementById('gsiBtn');
          if (host) {
            /* 구글 공식 버튼을 그 자리에 그린다(사용자가 누르면 바로 계정 선택). */
            google.accounts.id.renderButton(host, {
              type: 'standard', theme: 'outline', size: 'large', text: 'signin_with',
              shape: 'pill', logo_alignment: 'left', locale: 'ko', width: 220
            });
            host.hidden = false;
            var mine = document.getElementById('btnGoogle');
            if (mine) mine.hidden = true;
          }
          google.accounts.id.prompt();
        } catch (e) {
          toast('구글 로그인을 시작하지 못했습니다: ' + errText(e));
        }
      }).catch(function () {
        toast('구글 로그인 도구를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.');
      });
    }

    /* ---- 카카오 ---- */
    function loadKakao() {
      if (window.Kakao && window.Kakao.Auth) return Promise.resolve();
      return new Promise(function (res, rej) {
        var s = document.createElement('script');
        s.src = 'https://t1.kakaocdn.net/kakao_js_sdk/2.7.4/kakao.min.js';
        s.async = true;
        s.onload = function () { res(); };
        s.onerror = function () { rej(new Error('Kakao SDK 로드 실패')); };
        document.head.appendChild(s);
      });
    }
    function kakaoFail(err) {
      var t = errText(err);
      var hint = '카카오 로그인을 시작하지 못했습니다. (' + t + ') 카카오 개발자 콘솔에서 ‘카카오 로그인’을 켜고 이 주소를 Redirect URI 에 등록해 주세요: ' + redirectUri();
      note('loginKakaoNote', hint);
      toast('카카오 로그인을 시작하지 못했습니다. (' + t + ')');
    }
    function kakaoProfile() {
      if (asked) return;
      asked = true;
      Kakao.API.request({
        url: '/v2/user/me',
        success: function (r) {
          asked = false;
          var acct = (r && r.kakao_account) || {};
          var prof = acct.profile || (r && r.properties) || {};
          login('kakao', {
            id: (r && (r.id || r.id_str)) || '',
            name: acct.name || prof.nickname || '',
            email: acct.email || ''
          });
        },
        fail: function (e) { asked = false; kakaoFail(e); }
      });
    }
    function kakaoClick() {
      if (!KKEY) { toast('관리자 설정(kakao_js_key) 후 이용할 수 있습니다.'); return; }
      note('loginKakaoNote', '');
      loadKakao().then(function () {
        try {
          if (!Kakao.isInitialized || !Kakao.isInitialized()) Kakao.init(KKEY);
        } catch (e) { /* 이미 초기화된 경우 */ }
        var p = null;
        try {
          p = Kakao.Auth.login({ throughTalk: false, success: kakaoProfile, fail: kakaoFail });
        } catch (e) { kakaoFail(e); return; }
        /* SDK 버전에 따라 콜백 대신 Promise 를 돌려준다 — 둘 다 받아 준다. */
        if (p && typeof p.then === 'function') {
          p.then(function () { kakaoProfile(); }).catch(kakaoFail);
        }
      }).catch(function () {
        toast('카카오 로그인 도구를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.');
      });
    }

    /* 리디렉션으로 돌아온 경우 — 구글 #id_token=… / 카카오 ?code=… */
    function handleReturn() {
      var hash = String(window.location.hash || '');
      var search = String(window.location.search || '');
      if (hash.indexOf('id_token=') >= 0) {
        var m = /(?:^#|&)id_token=([^&]+)/.exec(hash);
        var p = m ? parseJwt(decodeURIComponent(m[1])) : null;
        try { history.replaceState(null, '', window.location.pathname + search); } catch (e) {}
        if (p && p.sub) { login('google', { id: p.sub, name: p.name || '', email: p.email || '' }); return true; }
      }
      if (search.indexOf('code=') >= 0 && search.indexOf('id_token=') < 0) {
        note('loginKakaoNote', '카카오 로그인이 코드로 돌아왔습니다. 이 화면에서는 바로 확인할 수 없어 ‘카카오로 로그인’ 버튼을 한 번 더 눌러 주세요.');
      }
      return false;
    }

    function focusCard() {
      var el = document.getElementById('loginCard');
      if (!el) return;
      setTimeout(function () {
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 70;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
      }, 120);
    }

    function init() {
      var g = document.getElementById('btnGoogle');
      if (g) g.addEventListener('click', googleClick);
      var k = document.getElementById('btnKakao');
      if (k) k.addEventListener('click', kakaoClick);
      var sy = document.getElementById('btnSyncNow');
      if (sy) sy.addEventListener('click', function () {
        if (!AUTH) { toast('먼저 로그인해 주세요.'); return; }
        CUSTOMER_SYNC.post().then(function (ok) {
          toast(ok ? '시트에 저장했습니다.' : (CSYNC.message || '시트에 저장하지 못했습니다.'));
        });
      });
      var lo = document.getElementById('btnLogout');
      if (lo) lo.addEventListener('click', function () { logout(false); });
      var hd = document.getElementById('hdLogin');
      if (hd) hd.addEventListener('click', function () {
        switchTab('my');
        focusCard();
        if (AUTH) toast('로그인됨 — ' + (AUTH.name || AUTH.customer_id));
      });
      if (GID) {
        /* 이미 로그인한 사람에게는 공식 버튼을 미리 그려 둔다. */
        loadGis().then(function () {
          try { google.accounts.id.initialize({ client_id: GID, callback: onGoogleCredential, auto_select: false }); } catch (e) {}
        }).catch(function () {});
      }
      customerPaint();
      var redirected = handleReturn();
      if (AUTH) {
        if (!STORE.endpoint() || !window.fetch) CSYNC.ready = true;   /* 서버가 없으면 브라우저 저장만 */
        else if (!redirected) setTimeout(function () { CUSTOMER_SYNC.pull(); }, 700);
      } else {
        CSYNC.ready = true;
      }
    }

    return {
      init: init, login: login, logout: logout, pull: CUSTOMER_SYNC.pull, post: CUSTOMER_SYNC.post,
      paint: customerPaint, handleReturn: handleReturn, parseJwt: parseJwt,
      config: function () {
        return { google: !!GID, kakao: !!KKEY, redirect: redirectUri() };
      }
    };
  })();

  /* ---------------------------------------------------------------- 분야 */
  var CATS = [
    { key: 'health', label: '건강·의료', icon: '🏥', color: '#C0453A', short: '건강·의료' },
    { key: 'care', label: '돌봄', icon: '🫶', color: '#2F6DAE', short: '돌봄' },
    { key: 'repair', label: '집수리·청소', icon: '🔧', color: '#7B5BA8', short: '집수리·청소' },
    { key: 'shop', label: '동네가게', icon: '🏪', color: '#C2470F', short: '동네가게' },
    { key: 'se', label: '온가게(사경단체)', icon: '❤️', color: '#0F6B43', short: '온가게' }
  ];
  var CAT = {};
  CATS.forEach(function (c) { CAT[c.key] = c; });

  var GROUPS = OG.groups || ['먹거리', '돌봄·건강', '교육·문화', '환경·생활', '일·디지털', '그 밖에'];
  var GROUP_COLORS = {
    '먹거리': '#D9612B', '돌봄·건강': '#2F6DAE', '교육·문화': '#7B5BA8',
    '환경·생활': '#0F6B43', '일·디지털': '#0E7490', '그 밖에': '#7A6A5C'
  };
  var OG_BY_ID = {};
  (OG.places || []).forEach(function (o) { OG_BY_ID[o.id] = o; });

  /* ---------------------------------------------------------------- 상세 구분(마커 색) */
  var DETAIL_RULES = {
    health: [
      [/약국/, '약국', '#0E7490'],
      [/치과/, '치과', '#6A55A8'],
      [/한방|한의/, '한의원·한방', '#9A7B12'],
      [null, '의원·병원', '#C0453A']
    ],
    care: [
      [/지역아동센터|다함께돌봄|가족지원|아동/, '아동·가족 돌봄', '#C2470F'],
      [/장애인/, '장애인 지원', '#7B5BA8'],
      [/종합사회복지관/, '복지관', '#0F6B43'],
      [null, '어르신 돌봄·요양', '#2F6DAE']
    ],
    repair: [
      [/설비|누수|보일러|싱크대/, '설비·누수', '#0E7490'],
      [/도배|창호|샤시|방충망|장판/, '도배·창호', '#7B5BA8'],
      [/이사|청소|용달/, '이사·청소', '#C2470F'],
      [null, '집수리·열쇠', '#8A5124']
    ],
    shop: [
      [/카페|커피|디저트|베이커리|제과|아이스크림|빙수|떡|한과|마카롱|도넛|와플|케이크|공차|빽다방|스타벅스|투썸|파리바게뜨|샐렉토|폴바셋|컴포즈/, '카페·디저트', '#A8401B'],
      [/치킨|피자|버거|햄버거|패스트푸드|롯데리아|맥도날드|버거킹|도미노|BBQ|BHC|푸드코트/, '치킨·피자', '#C0453A'],
      [/갈비|삼겹살|곱창|막창|양꼬치|오리|육류|고기|족발|보쌈|술집|호프|주점|칵테일|포장마차|바베큐|찜닭/, '고기·술집', '#9A3412'],
      [/마트|슈퍼|편의점|생활|문구|꽃|반려|애견|고양이|PC|벌툰|보드카페/, '마트·생활', '#0E7490'],
      [null, '밥·국물', '#C2470F']
    ]
  };

  function detailOf(p) {
    if (p.category === 'se') {
      var g = pGroups(p)[0];
      return { key: g, label: g, color: groupColor(g) };
    }
    var rules = DETAIL_RULES[p.category];
    if (!rules) return { key: p.category, label: p.sub_category || p.category, color: (CAT[p.category] || {}).color || '#0F6B43' };
    var sub = p.sub_category || '';
    for (var i = 0; i < rules.length; i++) {
      if (!rules[i][0] || rules[i][0].test(sub)) return { key: rules[i][1], label: rules[i][1], color: rules[i][2] };
    }
    return { key: '기타', label: '기타', color: '#7A6A5C' };
  }

  function detailList(cat) {
    if (cat === 'se') return GROUPS.map(function (g) { return { key: g, label: g, color: groupColor(g) }; });
    return (DETAIL_RULES[cat] || []).map(function (r) { return { key: r[1], label: r[1], color: r[2] }; });
  }

  /* 대분류 = 아이콘 모양. 흰색 아이콘을 마커 원 안에 그린다.
     온가게(se)만 예외로 원 대신 하트를 쓰고, 하트 안쪽에 업종 기호를 넣는다. */
  var ICONS = {
    health: '<path d="M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z" fill="#fff"/>',
    /* 돌봄 = 손하트(🫶): 두 손이 아래에서 하트를 감싼 모양 */
    care: '<g fill="#fff"><path d="M12 15.4C12 15.4 5.4 11.2 5.4 6.8 5.4 4.4 7.3 2.5 9.5 2.5 10.8 2.5 11.7 3.4 12 4.4 12.3 3.4 13.2 2.5 14.5 2.5 16.7 2.5 18.6 4.4 18.6 6.8 18.6 11.2 12 15.4 12 15.4Z"/>' +
      '<path d="M3.3 10.9c-.3 2.9 1 5.6 3.4 7.2M20.7 10.9c.3 2.9-1 5.6-3.4 7.2" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>' +
      '<path d="M8.3 18.1 7.3 20.9M15.7 18.1 16.7 20.9" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/></g>',
    repair: '<path d="M12 3 2.8 11.2h2.6V21h5.2v-4.7h2.8V21h5.2v-9.8h2.6L12 3Z" fill="#fff"/>',
    shop: '<path d="M6.2 8.4h11.6a1 1 0 0 1 1 1l-.8 9.4a2 2 0 0 1-2 1.8H8a2 2 0 0 1-2-1.8L5.2 9.4a1 1 0 0 1 1-1Z" fill="#fff"/><path d="M9.2 8.4V6.6a2.8 2.8 0 0 1 5.6 0v1.8" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round"/>',
    se: '<path d="' + 'M15 27.4C15 27.4 2.4 18.9 2.4 11.1 2.4 6.4 5.9 3 9.6 3 12.1 3 14.3 4.5 15 6.4 15.7 4.5 17.9 3 20.4 3 24.1 3 27.6 6.4 27.6 11.1 27.6 18.9 15 27.4 15 27.4Z' + '" fill="#fff"/>'
  };

  /* 하트 마커(온가게) — 꽉 찬 하트 + 안쪽 업종 기호 */
  var HEART_PATH = 'M15 27.4C15 27.4 2.4 18.9 2.4 11.1 2.4 6.4 5.9 3 9.6 3 12.1 3 14.3 4.5 15 6.4 15.7 4.5 17.9 3 20.4 3 24.1 3 27.6 6.4 27.6 11.1 27.6 18.9 15 27.4 15 27.4Z';
  /* 온가게 생활 분야(업종) 6종 미니 기호 — 12×12 좌표계 */
  var OG_SYMBOLS = {
    '먹거리': '<path d="M1.2 5.5h9.6c0 3-2.15 5.4-4.8 5.4S1.2 8.5 1.2 5.5Z"/>' +
      '<path d="M2.8 5.1c0-1.9 1.4-3.4 3.2-3.4s3.2 1.5 3.2 3.4" fill="none" stroke-width="1.2" stroke-linecap="round"/>',
    '돌봄·건강': '<circle cx="6" cy="3.5" r="2"/>' +
      '<path d="M6 6.4c-2.1 0-3.8 1.7-3.8 3.8 0 .9.7 1.6 1.6 1.6h4.4c.9 0 1.6-.7 1.6-1.6 0-2.1-1.7-3.8-3.8-3.8Z"/>',
    '교육·문화': '<path d="M5.7 3.1C4.5 2.3 2.9 1.9 1.3 1.9v7.4c1.6 0 3.2.4 4.4 1.2V3.1Z"/>' +
      '<path d="M6.3 3.1c1.2-.8 2.8-1.2 4.4-1.2v7.4c-1.6 0-3.2.4-4.4 1.2V3.1Z"/>',
    '환경·생활': '<path d="M10.5 1.5C5.6 1.5 1.8 4.5 1.8 8.3c0 1.2.9 2.1 2.1 2.1 3.8 0 6.6-3.7 6.6-8.9Z"/>' +
      '<path d="M1.9 11.4c1.3-2.9 3.2-5.2 5.9-7" fill="none" stroke-width="1.2" stroke-linecap="round"/>',
    '일·디지털': '<rect x="2.2" y="2.4" width="7.6" height="5.6" rx="1.1"/>' +
      '<rect x=".9" y="9" width="10.2" height="1.7" rx=".85"/>',
    '그 밖에': '<circle cx="2.6" cy="6" r="1.15"/><circle cx="6" cy="6" r="1.15"/><circle cx="9.4" cy="6" r="1.15"/>'
  };

  function heartSVG(color, size, symbol, ring) {
    var s = size || 30;
    return '<svg xmlns="http://www.w3.org/2000/svg" width="' + s + '" height="' + s + '" viewBox="0 0 30 30" aria-hidden="true">' +
      '<path d="' + HEART_PATH + '" fill="' + color + '" stroke="#fff" stroke-width="' + (ring || 2.2) + '" stroke-linejoin="round"/>' +
      (symbol ? '<g transform="translate(10.4 7.9) scale(.78)" fill="#fff" stroke="#fff" stroke-width="0">' + symbol + '</g>' : '') +
      '</svg>';
  }

  function markerInline(p, size) {
    var s = size || 30;
    if (p.category === 'se') {
      var g = pGroups(p)[0];
      return heartSVG(groupColor(g), s, OG_SYMBOLS[g] || OG_SYMBOLS['그 밖에']);
    }
    var d = detailOf(p);
    return '<svg xmlns="http://www.w3.org/2000/svg" width="' + s + '" height="' + s + '" viewBox="0 0 30 30" aria-hidden="true">' +
      '<circle cx="15" cy="15" r="13" fill="' + d.color + '" stroke="#fff" stroke-width="2.6"/>' +
      '<g transform="translate(6.8 6.8) scale(.68)">' + (ICONS[p.category] || ICONS.shop) + '</g></svg>';
  }

  function markerDataURI(p, size) {
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markerInline(p, size));
  }

  /* ---------------------------------------------------------------- 반응량·고정·마이페이지 키 */
  var REACTKEY = 'issuljido.react.v1';
  var PINKEY = 'issuljido.pins.v1';
  var CHIPKEY = 'issuljido.chipsort.v1';
  var MYKEY = 'issuljido.my.v1';
  var FAVKEY = 'issuljido.favs.v1';
  var RECKEY = 'issuljido.recent.v1';
  var OPKEY = 'issuljido.ownerpass.v1';
  var PSUKEY = 'issuljido.passuse.v1';
  var SIGNKEY = 'issuljido.signs.v1';
  var OWSELKEY = 'issuljido.ownerplace.v1';
  var MYMODEKEY = 'issuljido.mymode.v1';
  var CAT_ORDER = ['se', 'health', 'care', 'repair', 'shop'];

  function normalizeMy(v) {
    v = v || {};
    return {
      dongs: Array.isArray(v.dongs) ? v.dongs : [],
      cats: Array.isArray(v.cats) ? v.cats : [],
      groups: Array.isArray(v.groups) ? v.groups : []
    };
  }
  var MY = normalizeMy(lsGet(MYKEY, {}));

  function getPins() {
    var p = lsGet(PINKEY, {});
    return { cat: Array.isArray(p.cat) ? p.cat : [], og: Array.isArray(p.og) ? p.og : [] };
  }
  function setPins(p) { lsSet(PINKEY, p); }
  function isPinned(kind, key) { return getPins()[kind].indexOf(key) >= 0; }
  function togglePin(kind, key) {
    var p = getPins();
    var i = p[kind].indexOf(key);
    if (i >= 0) p[kind].splice(i, 1); else p[kind].push(key);
    setPins(p);
    customerTouch();
    return i < 0;
  }

  function seedReaction(kind, key) {
    if (kind === 'cat') {
      var n = key === 'all' ? PLACES.length : catCount(key);
      var st = key === 'se' ? SE_PLACES.filter(function (p) { return p.og && p.og.story; }).length : 0;
      return Math.round(n * (key === 'se' ? 1.8 : 0.62) + st * 1.2);
    }
    var cnt = ogGroupCount(key);
    var story = SE_PLACES.filter(function (p) { return pGroups(p)[0] === key && p.og && p.og.story; }).length;
    return Math.round(cnt * 1.2 + story * 1.5);
  }
  function reaction(kind, key) {
    var live = lsGet(REACTKEY, {})[(kind === 'cat' ? 'c:' : 'g:') + key] || 0;
    return seedReaction(kind, key) + live;
  }
  function bump(kind, key, n) {
    if (!key) return;
    var all = lsGet(REACTKEY, {});
    var k = (kind === 'cat' ? 'c:' : 'g:') + key;
    all[k] = (all[k] || 0) + (n || 1);
    lsSet(REACTKEY, all);
  }

  function getFavs() { return lsGet(FAVKEY, []).filter(function (id) { return !!findPlace(id); }); }
  function isFav(id) { return getFavs().indexOf(id) >= 0; }
  /* 이 브라우저를 구분하는 익명 id — 시트에서 찜을 사람별로 세기 위해 쓴다(이름·연락처 아님). */
  function guestId() {
    var id = String(lsGet('issuljido.uid.v1', '') || '');
    if (!id) { id = 'g' + Math.random().toString(36).slice(2, 10); lsSet('issuljido.uid.v1', id); }
    return id;
  }
  /* 방문 기록 — 하루에 브라우저당 한 번만 참여DB 마크투표 탭에 mark='방문'으로 남긴다.
     이름·연락처·위치는 보내지 않고, 익명 id와 기기 구분·유입 도메인만 남긴다. */
  function logVisit() {
    try {
      var d = new Date();
      var z = function (n) { return n < 10 ? '0' + n : '' + n; };
      var today = d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate());
      if (lsGet('issuljido.visit.v1', '') === today) return;
      lsSet('issuljido.visit.v1', today);
      var ref = '직접';
      try { if (document.referrer) ref = new URL(document.referrer).hostname || '직접'; } catch (e) {}
      var device = (window.innerWidth <= 768 || /Mobi|Android|iPhone/i.test(navigator.userAgent || '')) ? '모바일' : '데스크톱';
      STORE.save('vote', { mark: '방문', voter_id: guestId(), comment: device + ' · ' + ref });
    } catch (e) {}
  }
  function syncFav(id, action) {
    var p = findPlace(id);
    STORE.save('favorite', { placeId: id, name: p ? p.name : '', action: action, uid: guestId(), when: nowText() });
  }
  function toggleFav(id) {
    var list = getFavs();
    var i = list.indexOf(id);
    if (i >= 0) list.splice(i, 1); else list.unshift(id);
    lsSet(FAVKEY, list);
    var p = findPlace(id);
    if (p) bump('cat', p.category, 3);
    syncFav(id, i < 0 ? 'add' : 'remove');
    customerTouch();
    return i < 0;
  }
  function getRecent() { return lsGet(RECKEY, []).filter(function (id) { return !!findPlace(id); }); }
  function setFavs(list) {
    var before = getFavs();
    var next = (list || []).filter(function (id) { return !!findPlace(id); });
    lsSet(FAVKEY, next);
    before.forEach(function (id) { if (next.indexOf(id) < 0) syncFav(id, 'remove'); });
    customerTouch();
  }
  /* 온가게 패스 — 가게주인 설정(OPKEY)과 고객 사용/방문 체크(PSUKEY)를 따로 둔다. */
  function getOwnerPass() {
    var v = lsGet(OPKEY, {});
    return (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
  }
  function passOf(id) {
    var r = getOwnerPass()[id];
    return (r && r.on) ? r : null;
  }
  function getPassUse() {
    var v = lsGet(PSUKEY, {});
    return (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
  }
  function passUsed(id) { return !!getPassUse()[id]; }
  function setPassUsed(id, on) {
    var all = getPassUse();
    if (on) all[id] = { id: id, when: nowText() }; else delete all[id];
    lsSet(PSUKEY, all);
    customerTouch();
    return on;
  }
  function pushRecent(id) {
    var list = getRecent().filter(function (x) { return x !== id; });
    list.unshift(id);
    lsSet(RECKEY, list.slice(0, 12));
    customerTouch();
  }

  var STATE = {
    mode: 'ongage', cat: 'all', dong: '', sub: '', sort: 'category', q: '', page: 1, sel: null,
    ogGroup: '', ogDong: '', ogQ: '', ogPage: 1, mine: false,
    openOnly: false, ogStory: false, ogVerified: false, gmoney: false, shops: false, duty: false,
    chipSort: lsGet(CHIPKEY, 'react')
  };
  var PAGE = 5;

  /* ---------------------------------------------------------------- 사전계산 */
  PLACES.forEach(function (p, i) {
    p.__i = i;
    p.__hay = [p.name, p.address, p.dong, p.sub_category, p.summary, (p.features || []).join(' ')]
      .join(' ').toLowerCase();
    var og = p.og || {};
    p.__ogHay = [p.name, p.address, p.dong, p.sub_category, og.type, (og.groups || []).join(' '),
      (og.works || []).join(' '), og.desc, og.story, og.legal_dong, og.area]
      .join(' ').toLowerCase();
    p.__yr = p.opened_at ? parseInt(String(p.opened_at).slice(0, 4), 10) : null;
  });
  var SE_PLACES = PLACES.filter(function (p) { return p.category === 'se'; });
  var DONG_NAMES = (function () {
    var s = {};
    PLACES.forEach(function (p) { if (p.dong) s[p.dong] = (s[p.dong] || 0) + 1; });
    return Object.keys(s).sort(function (a, b) {
      var order = DONGS.map(function (d) { return d.n; });
      var ia = order.indexOf(a), ib = order.indexOf(b);
      if (ia < 0) ia = 99; if (ib < 0) ib = 99;
      return ia - ib || a.localeCompare(b, 'ko');
    });
  })();

  /* 기본 지도 범위 — 온가게 + 건강·돌봄·집수리 같은 공익·필수 거점.
     일반 동네가게(shop)와 광명사랑화폐 가맹점(gmoney)은 옵션 칩을 켰을 때만 더한다. */
  function defaultScopeCount() {
    return PLACES.filter(function (p) { return p.category !== 'shop'; }).length;
  }
  function allScopeCount() { return STATE.shops ? PLACES.length : defaultScopeCount(); }
  function catCount(k) {
    if (k === 'all') return allScopeCount();
    return PLACES.filter(function (p) { return p.category === k; }).length;
  }
  function ogGroupCount(g) {
    return SE_PLACES.filter(function (p) {
      if (!g) return true;
      return ((p.og && p.og.groups) || []).indexOf(g) >= 0;
    }).length;
  }
  function pGroups(p) { return (p.og && p.og.groups && p.og.groups.length) ? p.og.groups : ['그 밖에']; }
  function groupColor(g) { return GROUP_COLORS[g] || '#7A6A5C'; }

  /* ---------------------------------------------------------------- 필터 */
  function interestMatch(p) {
    if (MY.dongs.length && MY.dongs.indexOf(p.dong) < 0) return false;
    if (!MY.cats.length && !MY.groups.length) return true;
    if (p.category === 'se') {
      if (MY.cats.indexOf('se') >= 0) return true;
      var gs = pGroups(p);
      for (var i = 0; i < gs.length; i++) { if (MY.groups.indexOf(gs[i]) >= 0) return true; }
      return false;
    }
    return MY.cats.indexOf(p.category) >= 0;
  }
  function mineConfigured() { return !!(MY.dongs.length || MY.cats.length || MY.groups.length); }
  function mineOk(p) { return !STATE.mine || !mineConfigured() || interestMatch(p); }


  /* 주말·야간 당번약국 — 공공데이터(국립중앙의료원 E-Gen 신고 시간, 2026-12-08 기준)에서
     평일 밤 10시 이후까지 열고 토요일 영업이 확인되는 광명 약국. 지도 데이터에 있는 11곳만 표시한다.
     공식 날짜별 당번 지정이 아니므로 방문 전 전화 확인 안내를 함께 보여 준다. */
  var DUTY_PHARM = {
    'k13554827': '공공심야약국 · 밤 10시~새벽 1시 · 토·일·공휴일 영업',
    'k1882830091': '밤 11시까지 · 토·일·공휴일 영업',
    'k8092003': '밤 11시까지 · 토·일·공휴일 영업',
    'k9540272': '밤 11시까지 · 토·일·공휴일 영업',
    'k9674862': '밤 10시까지 · 토·일·공휴일 영업',
    'k10197699': '밤 10시까지 · 토요일 영업',
    'k16450424': '밤 10시까지 · 토요일 영업',
    'k1795028185': '금요일 밤 10시까지 · 토·일·공휴일 영업',
    'k10560648': '밤 10시까지 · 토요일 영업',
    'k16540093': '밤 10시까지 · 토요일 영업',
    'k16798507': '밤 10시까지 · 토요일 영업'
  };
  function dutyInfo(p) { return DUTY_PHARM[p.id] || ''; }
  function dutyBadge(p) {
    var d = dutyInfo(p);
    return d ? '<span class="badge duty" title="주말·야간 영업 약국 (공공데이터 기준, 방문 전 전화 확인) · ' + esc(d) + '">🌙 주말·야간 당번약국</span>' : '';
  }

  function filtered() {
    if (STATE.mode === 'ongage') {
      var ot = tokens(STATE.ogQ);
      return SE_PLACES.filter(function (p) {
        if (STATE.gmoney && !p.gmoney) return false;
        if (STATE.ogGroup && pGroups(p).indexOf(STATE.ogGroup) < 0) return false;
        if (STATE.ogDong && p.dong !== STATE.ogDong) return false;
        if (STATE.ogStory && !(p.og && p.og.story)) return false;
        if (STATE.ogVerified && (p.og && p.og.approx)) return false;
        if (!mineOk(p)) return false;
        if (ot.length) {
          for (var i = 0; i < ot.length; i++) { if (p.__ogHay.indexOf(ot[i]) < 0) return false; }
        }
        return true;
      });
    }
    var toks = tokens(STATE.q);
    return PLACES.filter(function (p) {
      if (STATE.gmoney && !p.gmoney) return false;
      /* 가맹점만 보기(옵션)를 켰을 때는 가게 분류와 상관없이 가맹점을 모두 보여 준다. */
      if (STATE.cat === 'all' && !STATE.shops && !STATE.gmoney && p.category === 'shop') return false;
      if (STATE.cat !== 'all' && p.category !== STATE.cat) return false;
      if (STATE.dong && p.dong !== STATE.dong) return false;
      if (STATE.sub && p.sub_category !== STATE.sub) return false;
      if (STATE.openOnly && !p.opened_at) return false;
      if (STATE.duty && !dutyInfo(p)) return false;
      if (!mineOk(p)) return false;
      if (toks.length) {
        for (var i = 0; i < toks.length; i++) { if (p.__hay.indexOf(toks[i]) < 0) return false; }
      }
      return true;
    });
  }

  function favFirst(list) {
    var favs = getFavs(), a = [], b = [];
    list.forEach(function (p) { (favs.indexOf(p.id) >= 0 ? a : b).push(p); });
    return a.concat(b);
  }

  function sorted(list) {
    var out = list.slice();
    if (STATE.mode === 'ongage') {
      out.sort(function (a, b) {
        var ga = GROUPS.indexOf(pGroups(a)[0]), gb = GROUPS.indexOf(pGroups(b)[0]);
        if (ga < 0) ga = 99; if (gb < 0) gb = 99;
        return ga - gb || a.name.localeCompare(b.name, 'ko');
      });
    } else if (STATE.sort === 'old') {
      out.sort(function (a, b) { return (a.__yr || 9999) - (b.__yr || 9999); });
    } else if (STATE.sort === 'new') {
      out.sort(function (a, b) { return (b.__yr || 0) - (a.__yr || 0); });
    } else if (STATE.sort === 'name') {
      out.sort(function (a, b) { return a.name.localeCompare(b.name, 'ko'); });
    } else if (STATE.sort === 'dong') {
      var order = {};
      DONGS.forEach(function (d, i) { order[d.n] = i; });
      out.sort(function (a, b) {
        var ia = order[a.dong] == null ? 99 : order[a.dong];
        var ib = order[b.dong] == null ? 99 : order[b.dong];
        return ia - ib || a.name.localeCompare(b.name, 'ko');
      });
    } else {
      /* 온가게(가치소비) 콘텐츠를 먼저, 일반 동네가게·상점은 후순위로. */
      var corder = { se: 0, health: 1, care: 2, repair: 3, shop: 4 };
      out.sort(function (a, b) {
        var ia = corder[a.category] == null ? 9 : corder[a.category];
        var ib = corder[b.category] == null ? 9 : corder[b.category];
        return ia - ib || a.name.localeCompare(b.name, 'ko');
      });
    }
    if (STATE.mine) out = favFirst(out);
        out.sort(function (a, b) { return ((b.address && b.lat) ? 1 : 0) - ((a.address && a.lat) ? 1 : 0); });
    return out;
  }

  /* ---------------------------------------------------------------- 렌더: 칩·셀렉트 */
  function chipOrder(kind) {
    var keys = kind === 'cat' ? CAT_ORDER.slice() : GROUPS.slice();
    var pins = getPins()[kind].filter(function (k) { return keys.indexOf(k) >= 0; });
    var rest = keys.filter(function (k) { return pins.indexOf(k) < 0; });
    var base = function (k) { return keys.indexOf(k); };
    if (STATE.chipSort === 'react') {
      rest.sort(function (a, b) { return reaction(kind, b) - reaction(kind, a) || base(a) - base(b); });
    } else if (STATE.chipSort === 'count') {
      rest.sort(function (a, b) {
        var ca = kind === 'cat' ? catCount(a) : ogGroupCount(a);
        var cb = kind === 'cat' ? catCount(b) : ogGroupCount(b);
        return cb - ca || base(a) - base(b);
      });
    }
    return pins.concat(rest);
  }

  function pinBtn(kind, key, label) {
    return '<button class="chip-pin" type="button" data-pin-kind="' + kind + '" data-pin="' + esc(key) + '" ' +
      'aria-pressed="' + isPinned(kind, key) + '" title="' + esc(label) + ' 앞쪽에 고정" aria-label="' + esc(label) + ' 카테고리 고정">📌</button>';
  }

  function renderChips() {
    var el = $('#catChips');
    if (!el) return;
    var html = '<button class="chip" type="button" data-cat="all" aria-pressed="' + (STATE.cat === 'all') + '">' +
      '전체 <span class="n">' + fmt(catCount('all')) + '</span></button>';
    chipOrder('cat').forEach(function (k) {
      var c = CAT[k];
      if (!c) return;
      html += '<span class="chip-cell' + (isPinned('cat', k) ? ' is-pinned' : '') + '">' +
        '<button class="chip" type="button" data-cat="' + k + '" data-react="' + reaction('cat', k) + '" aria-pressed="' + (STATE.cat === k) + '">' +
        '<span class="d" style="background:' + c.color + '"></span>' + c.icon + ' ' + c.label +
        ' <span class="n">' + fmt(catCount(k)) + '</span></button>' + pinBtn('cat', k, c.label) + '</span>';
    });
    el.innerHTML = html;
  }

  function renderOgChips() {
    var el = $('#ogChips');
    if (!el) return;
    var html = '<button class="chip" type="button" data-og="all" aria-pressed="' + (!STATE.ogGroup) + '">' +
      '전체 <span class="n">' + fmt(SE_PLACES.length) + '</span></button>';
    chipOrder('og').forEach(function (g) {
      html += '<span class="chip-cell' + (isPinned('og', g) ? ' is-pinned' : '') + '">' +
        '<button class="chip" type="button" data-og="' + esc(g) + '" data-react="' + reaction('og', g) + '" aria-pressed="' + (STATE.ogGroup === g) + '">' +
        '<span class="d" style="background:' + groupColor(g) + '"></span>' + esc(g) +
        ' <span class="n">' + fmt(ogGroupCount(g)) + '</span></button>' + pinBtn('og', g, g) + '</span>';
    });
    el.innerHTML = html;
  }

  function renderDongSelect() {
    var sel = $('#dongSel');
    if (sel) {
      var html = '<option value="">전체 동네 (19)</option>';
      DONG_NAMES.filter(function (d) { return d !== '미분류'; }).forEach(function (d) {
        html += '<option value="' + esc(d) + '"' + (STATE.dong === d ? ' selected' : '') + '>' +
          esc(d) + ' (' + fmt(PLACES.filter(function (p) { return p.dong === d; }).length) + ')</option>';
      });
      sel.innerHTML = html;
    }
    var ogSel = $('#ogDongSel');
    if (ogSel) {
      var counts = {};
      SE_PLACES.forEach(function (p) { counts[p.dong] = (counts[p.dong] || 0) + 1; });
      var oh = '<option value="">전체 동네</option>';
      DONG_NAMES.forEach(function (d) {
        if (!counts[d]) return;
        oh += '<option value="' + esc(d) + '"' + (STATE.ogDong === d ? ' selected' : '') + '>' +
          esc(d) + ' (' + fmt(counts[d]) + ')</option>';
      });
      ogSel.innerHTML = oh;
    }
    var rs = $('#rDong');
    if (rs) {
      var rh = '<option value="">동을 골라 주세요</option>';
      DONG_NAMES.filter(function (d) { return d !== '미분류'; })
        .forEach(function (d) { rh += '<option value="' + esc(d) + '">' + esc(d) + '</option>'; });
      rs.innerHTML = rh;
      if ($('#rDong').value) { /* 유지 */ }
    }
  }

  function renderSubSelect() {
    var sel = $('#subSel');
    if (!sel) return;
    var counts = {};
    PLACES.forEach(function (p) {
      if (STATE.cat === 'all' && !STATE.shops && p.category === 'shop') return;
      if (STATE.cat !== 'all' && p.category !== STATE.cat) return;
      if (STATE.dong && p.dong !== STATE.dong) return;
      counts[p.sub_category] = (counts[p.sub_category] || 0) + 1;
    });
    var keys = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || a.localeCompare(b, 'ko'); });
    var html = '<option value="">세부 분류 전체</option>';
    keys.slice(0, 80).forEach(function (k) {
      html += '<option value="' + esc(k) + '"' + (STATE.sub === k ? ' selected' : '') + '>' +
        esc(k) + ' (' + fmt(counts[k]) + ')</option>';
    });
    sel.innerHTML = html;
    if (STATE.sub && !counts[STATE.sub]) { STATE.sub = ''; sel.value = ''; }
  }

  /* ---------------------------------------------------------------- 렌더: 카드 */
  function openAge(p) {
    if (!p.opened_at) return '';
    var y = String(p.opened_at);
    var yr = parseInt(y.slice(0, 4), 10);
    var age = 2026 - yr;
    var label = y.slice(0, 4) + '.' + y.slice(5, 7) + ' 개업';
    return '<span class="tag age" title="인허가일 기준">' + label + (age >= 2 ? ' · ' + age + '년' : '') + '</span>';
  }

  function footLabel(p, c) {
    if (p.og) return p.og.mark ? '온가게 · ' + (p.og.src === 'h' ? '해봄 공개자료' : (p.og.src === 'r' ? '협동조합 설립현황' : '있을지도')) : '사경단체';
    if (c.label === p.sub_category) {
      return (p.source || '').indexOf('haebom') === 0 ? '해봄 사경단체' : '카카오 로컬';
    }
    return c.label;
  }

  function favBtn(id, sm) {
    var on = isFav(id);
    return '<button class="fav-btn' + (on ? ' on' : '') + (sm ? ' sm' : '') + '" type="button" data-fav="' + esc(id) + '" ' +
      'aria-pressed="' + on + '" aria-label="' + (on ? '단골에서 빼기' : '단골로 담기') + '" title="' + (on ? '단골에서 빼기' : '단골 온가게로 담기') + '">' +
      '<svg viewBox="0 0 24 24" fill="' + (on ? 'currentColor' : 'none') + '" aria-hidden="true"><path d="M12 20.4 10.5 19C5.8 14.8 3 12.1 3 8.8 3 6 5.2 3.9 7.9 3.9c1.6 0 3 .7 4.1 2 1.1-1.3 2.5-2 4.1-2 2.7 0 4.9 2.1 4.9 4.9 0 3.3-2.8 6-7.5 10.2Z" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg></button>';
  }


  function miniMapHTML(p, detail) {
    if (!p.lat || !p.lng) return '';
    return '<div class="mini-map' + (detail ? ' mini-map--detail' : '') + '" data-mm-lat="' + p.lat + '" data-mm-lng="' + p.lng + '" aria-label="' + esc(p.name) + ' 위치 약도">' +
      '<span class="mm-pin">📍</span><span class="mm-label">' + esc(p.dong || '') + ' · ' + esc(p.name) + '</span></div>';
  }
  var mmObserver = null;
  function initMiniMaps(root) {
    var els = (root || document).querySelectorAll('.mini-map[data-mm-lat]:not([data-mm-done])');
    if (!els.length) return;
    function draw(el) {
      if (el.dataset.mmDone) return; el.dataset.mmDone = '1';
      var lat = parseFloat(el.dataset.mmLat), lng = parseFloat(el.dataset.mmLng);
      if (window.kakao && kakao.maps && kakao.maps.StaticMap) {
        try {
          new kakao.maps.StaticMap(el, { center: new kakao.maps.LatLng(lat, lng), level: 3,
            marker: { position: new kakao.maps.LatLng(lat, lng) } });
          return;
        } catch (e) {}
      }
      el.style.background = '#EFE6D8';
    }
    if ('IntersectionObserver' in window) {
      if (!mmObserver) mmObserver = new IntersectionObserver(function (es) {
        es.forEach(function (en) { if (en.isIntersecting) { draw(en.target); mmObserver.unobserve(en.target); } });
      }, { rootMargin: '200px' });
      els.forEach(function (el) { mmObserver.observe(el); });
    } else els.forEach(draw);
  }


  function miniMapHTML(p, detail) {
    if (!p.lat || !p.lng) return '';
    var z = 16, n = Math.pow(2, z);
    var tx = Math.floor((p.lng + 180) / 360 * n);
    var ty = Math.floor((1 - Math.log(Math.tan(p.lat * Math.PI / 180) + 1 / Math.cos(p.lat * Math.PI / 180)) / Math.PI) / 2 * n);
    var src = 'https://tile.openstreetmap.org/' + z + '/' + tx + '/' + ty + '.png';
    return '<div class="mini-map' + (detail ? ' mini-map--detail' : '') + '"><img loading="lazy" alt="' + esc(p.name) + ' 위치 약도" src="' + src + '"><span class="mm-label">' + esc(p.dong || '') + ' · ' + esc(p.name) + '</span></div>';
  }

  function cardHTML(p) {
    var c = CAT[p.category] || { label: p.category, color: '#666' };
    var tel = p.phone ? '<a href="tel:' + esc(p.phone.replace(/[^0-9+]/g, '')) + '">' + esc(p.phone) + '</a>' : '<span class="muted">전화 없음</span>';
    var tags = '';
    if (p.opened_at) tags += openAge(p);
    (p.features || []).filter(function (f) { return f !== '동 대표좌표'; }).slice(0, 4).forEach(function (f) { tags += '<span class="tag">' + esc(f) + '</span>'; });
    var top = '<span class="badge ' + p.category + '">' + esc(p.category === 'se' ? '온가게' : p.sub_category) + '</span>';
    if (p.category === 'se') top += '<span class="badge ogc">' + esc(p.sub_category) + '</span>';
    if (p.gmoney) top += '<span class="badge gmoney" title="광명사랑화폐 가맹점">💳 광명사랑화폐</span>';
    else if (p.gmoney_ambiguous) top += '<span class="badge gmoney-q" title="광명사랑화폐 가맹점으로 보이지만 확인이 필요합니다">💳 확인 필요</span>';
    if (passOf(p.id)) top += '<span class="badge pass" title="온가게 패스 혜택">🎟️ 온가게 패스</span>';
    top += dutyBadge(p);
    if (p.og && p.og.mark) {
      pGroups(p).slice(0, 2).forEach(function (g) {
        top += '<span class="og-grp"><i style="background:' + groupColor(g) + '"></i>' + esc(g) + '</span>';
      });
    }
    top += '<span class="dong-pill">' + esc(p.dong || '동 미확인') + '</span>' + favBtn(p.id);
    var works = (p.og && p.og.works && p.og.works.length) ? p.og.works[0] : '';
    var line = works
      ? '<div class="line"><span class="k">하는 일</span><span>' + hl(works, STATE.mode === 'ongage' ? STATE.ogQ : STATE.q) + '</span></div>'
      : '<div class="line"><span class="k">주소</span><span>' + hl(p.address || '주소 미확인', STATE.mode === 'ongage' ? STATE.ogQ : STATE.q) + '</span></div>';
    return '<article class="pcard" role="button" tabindex="0" data-id="' + esc(p.id) + '" aria-label="' + esc(p.name) + ' 상세 보기">' +
      '<div class="pcard-top">' + top + '</div>' +
      '<h3>' + hl(p.name, STATE.mode === 'ongage' ? STATE.ogQ : STATE.q) + '</h3>' + miniMapHTML(p, false) + miniMapHTML(p, false) +
      line +
      (works ? '<div class="line"><span class="k">주소</span><span>' + esc(p.address || '주소 미확인') + '</span></div>' : '') +
      '<div class="line"><span class="k">전화</span><span>' + tel + '</span></div>' +
      (tags ? '<div class="tags">' + tags + '</div>' : '') +
      '<div class="pcard-foot"><span class="muted">' + esc(footLabel(p, c)) + '</span>' +
      (p.kakao_url ? '<a class="kakao" href="' + esc(p.kakao_url) + '" target="_blank" rel="noopener" onclick="event.stopPropagation()">카카오맵 ↗</a>' : '') +
      '</div></article>';
  }

  var CURRENT = [];

  function syncListHeight() {
    var col = document.querySelector('.list-col');
    var mapCard = document.querySelector('.map-card');
    if (!col || !mapCard) return;
    if (window.innerWidth <= 768) { col.style.height = ''; return; }
    var h = mapCard.offsetHeight; if (h > 300) col.style.height = h + 'px';
  }
  window.addEventListener('resize', syncListHeight); window.addEventListener('load', function(){ setTimeout(syncListHeight,300); });

  function renderList() {
    var list = sorted(filtered());
    CURRENT = list;
    var pg = STATE.mode === 'ongage' ? 'ogPage' : 'page';
    if (STATE[pg] < 1) STATE[pg] = 1;
    var shown = list.slice(0, STATE[pg] * PAGE);
    var el = $('#cardList');
    if (!list.length) {
      el.innerHTML = '<div class="empty"><b>아직 이 테마의 가게가 없어요</b><p>아는 곳을 제안해 주세요. 제안이 모이면 검색박스 위 테마 버튼 자리에 나타납니다.</p><button class="btn btn-primary btn-sm" type="button" data-theme-suggest>테마·가게 제안하기</button></div>';
      $('#moreWrap').hidden = true;
    } else {
      el.innerHTML = shown.map(cardHTML).join(''); initMiniMaps(el); syncListHeight();
      $('#moreWrap').hidden = shown.length >= list.length;
    }
    $('#resCount').textContent = fmt(list.length) + '곳';
    var ph = list.filter(function (p) { return p.phone; }).length;
    if (STATE.mode === 'ongage') {
      var st = list.filter(function (p) { return p.og && p.og.story; }).length;
      $('#resSub').textContent = '이야기 ' + fmt(st) + ' · 연락처 ' + fmt(ph);
    } else {
      var op = list.filter(function (p) { return p.opened_at; }).length;
      $('#resSub').textContent = '전화 ' + fmt(ph) + ' · 개업일 ' + fmt(op);
    }
    $('#mapCount').textContent = fmt(list.length) + '곳';
    var ms = $('#mineSummary');
    if (ms) {
      if (STATE.mine && mineConfigured()) { ms.hidden = false; ms.textContent = '❤️ ' + mineSummaryText(); }
      else ms.hidden = true;
    }
    renderFilterTags();
    renderMyIfOpen();
    if (MAP.listTab === 'stories') renderStoryList();
    else { var sc = $('#listStoryCnt'); if (sc) { var sn = list.filter(function (p) { return storyText(p); }).length; sc.textContent = sn ? fmt(sn) : ''; } }
  }

  function mineSummaryText() {
    var parts = [];
    if (MY.dongs.length) parts.push(MY.dongs.slice(0, 2).join('·') + (MY.dongs.length > 2 ? ' 외' : ''));
    var labels = MY.groups.length ? MY.groups : MY.cats.map(function (k) { return CAT[k] ? CAT[k].label : k; });
    if (labels.length) parts.push(labels.slice(0, 2).join('·') + (labels.length > 2 ? ' 외' : ''));
    var se = SE_PLACES.filter(interestMatch).length;
    var all = PLACES.filter(interestMatch).length;
    return (parts.length ? parts.join(' · ') + ' 관심 기준 ' : '') + '추천 온가게 ' + fmt(se) + '곳' +
      (all !== se ? ' · 생활지도 ' + fmt(all) + '곳' : '');
  }

  function renderFilterTags() {
    var el = $('#filterTags');
    var out = [];
    if (STATE.mode === 'ongage') {
      if (STATE.gmoney) out.push(['gmoney', '💳 광명사랑화폐 가맹점']);
      if (STATE.ogGroup) out.push(['og', STATE.ogGroup]);
      if (STATE.ogDong) out.push(['ogdong', STATE.ogDong]);
      if (STATE.ogQ) out.push(['ogq', '"' + STATE.ogQ + '"']);
      if (STATE.ogStory) out.push(['ogstory', '이야기 있는 곳']);
      if (STATE.ogVerified) out.push(['ogverified', '위치 확인된 곳']);
    } else {
      if (STATE.gmoney) out.push(['gmoney', '💳 광명사랑화폐 가맹점']);
      if (STATE.cat !== 'all') out.push(['cat', CAT[STATE.cat].label]);
      if (STATE.dong) out.push(['dong', STATE.dong]);
      if (STATE.sub) out.push(['sub', STATE.sub]);
      if (STATE.openOnly) out.push(['open', '개업일 확인']);
      if (STATE.shops) out.push(['shops', '🏪 생활가게 함께']);
      if (STATE.q) out.push(['q', '"' + STATE.q + '"']);
    }
    el.innerHTML = out.map(function (o) {
      return '<span class="ftag">' + esc(o[1]) + '<button type="button" data-clear="' + o[0] + '" aria-label="필터 해제">✕</button></span>';
    }).join('');
    $('#resetBtn').classList.toggle('on', STATE.mode !== 'ongage' && out.length > 0);
    $('#ogResetBtn').classList.toggle('on', STATE.mode === 'ongage' && out.length > 0);
  }

  /* ---------------------------------------------------------------- 지도 */
  var MAP = { mode: null, map: null, clusterer: null, markers: [], leaf: null, layer: null, tileErr: 0, ready: false, failed: false, listTab: 'stories', pendingFit: false };

  function markColor(p) { return detailOf(p).color; }

  function initMap() {
    if (MAP.mode === 'kakao') return true;
    if (!(window.kakao && kakao.maps && window.__KAKAO_READY__)) return false;
    try {
      var c = META.center || { lat: 37.4483, lng: 126.8632 };
      if (!MAP.map) {
        MAP.map = new kakao.maps.Map($('#kakaoMap'), {
          center: new kakao.maps.LatLng(c.lat, c.lng), level: 6
        });
        MAP.map.addControl(new kakao.maps.ZoomControl(), kakao.maps.ControlPosition.RIGHT);
      }
      MAP.clusterer = new kakao.maps.MarkerClusterer({
        map: MAP.map, averageCenter: true, minLevel: 6, disableClickZoom: false, gridSize: 62,
        styles: [
          { width: '34px', height: '34px', background: 'rgba(15,107,67,.92)', color: '#fff', textAlign: 'center',
            lineHeight: '30px', fontSize: '11.5px', fontWeight: '800', borderRadius: '17px',
            border: '2.5px solid #fff', boxShadow: '0 2px 8px rgba(9,35,20,.3)' },
          { width: '42px', height: '42px', background: 'rgba(11,84,53,.94)', color: '#fff', textAlign: 'center',
            lineHeight: '38px', fontSize: '12.5px', fontWeight: '800', borderRadius: '21px',
            border: '2.5px solid #fff', boxShadow: '0 2px 8px rgba(9,35,20,.3)' },
          { width: '50px', height: '50px', background: 'rgba(9,63,40,.96)', color: '#fff', textAlign: 'center',
            lineHeight: '46px', fontSize: '13.5px', fontWeight: '800', borderRadius: '25px',
            border: '2.5px solid #fff', boxShadow: '0 2px 8px rgba(9,35,20,.3)' }
        ],
        calculator: [10, 100, 1000]
      });
      if (!MAP.__wired) {
        MAP.__wired = true;
        /* 지도가 멈출 때마다 뷰포트 기준으로 가맹점을 다시 묶는다(가맹점 레이어가 켜져 있을 때). */
        kakao.maps.event.addListener(MAP.map, 'idle', function () { gmKakaoIdle(); if (MAP.listTab === 'stories') renderStoryList(); });
        kakao.maps.event.addListener(MAP.map, 'click', gmBubbleClose);
        kakao.maps.event.addListener(MAP.map, 'dragstart', gmBubbleClose);
      }
      MAP.mode = 'kakao';
      MAP.ready = true;
      $('#mapStatusTxt').textContent = '카카오맵 연결됨';
      $('#mapStatus').classList.add('on');
      setTimeout(function () { $('#mapStatus').classList.remove('on'); }, 2600);
      $('#mapFallback').classList.remove('on');
      return true;
    } catch (e) {
      MAP.ready = false;
      return false;
    }
  }

  /* 카카오 SDK를 못 쓸 때(키 도메인 미등록·오프라인) 실제 도로 지도로 보여 주는 보조 지도. */
  function initLeaflet() {
    if (MAP.mode === 'leaf') return true;
    if (!window.L) return false;
    try {
      $('#kakaoMap').style.display = '';
      $('#mapFallback').classList.remove('on');
      if (!MAP.leaf) {
        MAP.leaf = L.map($('#kakaoMap'), {
          center: [META.center.lat, META.center.lng], zoom: 13, zoomControl: false,
          attributionControl: true, preferCanvas: true, zoomSnap: 0.25, zoomDelta: 0.5
        });
        L.control.zoom({ position: 'bottomright' }).addTo(MAP.leaf);
        var tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
          maxZoom: 19, subdomains: 'abc',
          attribution: '© OpenStreetMap contributors · 장소 © Kakao Local'
        });
        tiles.on('tileerror', function () {
          MAP.tileErr++;
          if (MAP.tileErr >= 4 && MAP.mode === 'leaf') svgFallback('동 지도로 표시 중 (지도 타일 연결 안 됨)');
        });
        tiles.addTo(MAP.leaf);
        // 동 경계(생활지도 맥락) — 클릭하면 그 동으로 필터.
        var dg = L.layerGroup().addTo(MAP.leaf);
        DONGS.forEach(function (d) {
          if (!d.rings) return;
          d.rings.forEach(function (ring) {
            var poly = L.polygon(ring, {
              color: '#B4794F', weight: 1.1, opacity: 0.45, fillColor: '#B4794F', fillOpacity: 0.035
            });
            poly.bindTooltip(d.n, { sticky: true, direction: 'center', opacity: 0.85 });
            poly.on('click', function () {
              if (STATE.mode === 'ongage') apply({ ogDong: STATE.ogDong === d.n ? '' : d.n });
              else apply({ dong: STATE.dong === d.n ? '' : d.n, sub: '' });
            });
            dg.addLayer(poly);
          });
        });
        MAP.layer = L.layerGroup().addTo(MAP.leaf);
        MAP.leaf.on('zoomend', function () { updateMarkers(); });
        /* 가맹점 말풍선이 열려 있을 때 자동 이동이 일어나도 팝업을 지우지 않는다. */
        MAP.leaf.on('popupopen', function () { GM.leafOpen = true; });
        MAP.leaf.on('popupclose', function () { GM.leafOpen = false; });
        MAP.leaf.on('moveend', function () { if (STATE.gmoney && !GM.leafOpen) paintGmoney(); if (MAP.listTab === 'stories') renderStoryList(); });
      }
      MAP.mode = 'leaf';
      MAP.failed = false;
      $('#mapStatusTxt').textContent = '기본 지도 표시 중 (카카오맵 키 도메인 미등록)';
      $('#mapStatus').classList.add('on');
      setTimeout(function () { $('#mapStatus').classList.remove('on'); }, 4000);
      setTimeout(function () {
        try { MAP.leaf.invalidateSize(); } catch (e) {}
        if (MAP.mode === 'leaf') fitAll();
      }, 260);
      if (!MAP.__resizeBound) {
        MAP.__resizeBound = true;
        var rt = null;
        window.addEventListener('resize', function () {
          clearTimeout(rt);
          rt = setTimeout(function () {
            if (MAP.mode === 'leaf' && MAP.leaf) { MAP.leaf.invalidateSize(); fitAll(); }
            else if (MAP.mode === 'kakao' && MAP.map) { try { MAP.map.relayout(); fitAll(); } catch (e) {} }
          }, 220);
        });
      }
      return true;
    } catch (e) { return false; }
  }

  function svgFallback(msg) {
    if (MAP.leaf) { try { MAP.leaf.remove(); } catch (e) {} MAP.leaf = null; }
    MAP.mode = 'svg';
    MAP.failed = true;
    MAP.ready = false;
    $('#mapFallback').classList.add('on');
    $('#mapStatusTxt').textContent = msg || '동 지도로 표시 중';
    $('#mapStatus').classList.add('on');
    $('#kakaoMap').style.display = 'none';
    renderDongMap();
  }

  function useFallback(msg) {
    if (initLeaflet()) return;
    svgFallback(msg);
  }

  function updateMarkers() {
    if (MAP.mode === 'kakao' && MAP.clusterer) {
      MAP.clusterer.clear();
      MAP.markers = [];
      /* 가맹점 레이어가 켜져 있으면 같은 자리에 두 겹으로 겹치지 않게 기존 장소 핀은 잠시 쉰다. */
      if (STATE.gmoney) { paintGmoney(); return; }
      var cache = {};
      CURRENT.forEach(function (p) {
        if (!p.lat || !p.lng) return;
        /* 아이콘 = 대분류, 배경색 = 상세구분 */
        var ck = p.category + '|' + detailOf(p).key;
        if (!cache[ck]) {
          cache[ck] = new kakao.maps.MarkerImage(markerDataURI(p, 30), new kakao.maps.Size(30, 30),
            { offset: new kakao.maps.Point(15, 15) });
        }
        var m = new kakao.maps.Marker({
          position: new kakao.maps.LatLng(p.lat, p.lng),
          image: cache[ck], title: p.name
        });
        kakao.maps.event.addListener(m, 'click', function () { openModal(p.id, true); });
        MAP.markers.push(m);
      });
      MAP.clusterer.addMarkers(MAP.markers);
      paintGmoney();
      return;
    }
    if (MAP.mode === 'leaf' && MAP.layer) {
      MAP.layer.clearLayers();
      if (STATE.gmoney) { paintGmoney(); return; }
      var grp = [];
      var addPin = function (p, size) {
        var ic = L.divIcon({
          className: 'mdiv',
          html: '<span class="mi">' + markerInline(p, size) + '</span>',
          iconSize: [size, size], iconAnchor: [size / 2, size / 2]
        });
        var cm = L.marker([p.lat, p.lng], { icon: ic, title: p.name, keyboard: false });
        cm.bindTooltip(p.name, { direction: 'top', offset: [0, -size / 2 - 2], opacity: 0.95 });
        cm.on('click', function () { openModal(p.id, false); });
        grp.push(cm);
      };
      /* 화면 픽셀 기준으로 가까운 핀을 묶어 비슷한 곳이 겹쳐 보이지 않게 한다. */
      var z = MAP.leaf.getZoom(), cell = 46, buckets = {};
      CURRENT.forEach(function (p) {
        if (!p.lat || !p.lng) return;
        var pt = MAP.leaf.project([p.lat, p.lng], z);
        var k = Math.floor(pt.x / cell) + ':' + Math.floor(pt.y / cell);
        (buckets[k] = buckets[k] || []).push(p);
      });
      Object.keys(buckets).forEach(function (k) {
        var g = buckets[k];
        if (g.length >= 4) {
          var cIc = L.divIcon({
            className: 'mdiv',
            html: '<span class="mcluster">' + g.length + '</span>',
            iconSize: [34, 34], iconAnchor: [17, 17]
          });
          var center = g.reduce(function (a, p) { return [a[0] + p.lat / g.length, a[1] + p.lng / g.length]; }, [0, 0]);
          var cm2 = L.marker(center, { icon: cIc, title: g.length + '곳이 모여 있습니다', keyboard: false });
          cm2.on('click', function () {
            MAP.leaf.setView(center, Math.min(17, MAP.leaf.getZoom() + 2));
          });
          grp.push(cm2);
        } else {
          g.forEach(function (p) { addPin(p, 26); });
        }
      });
      grp.forEach(function (m) { MAP.layer.addLayer(m); });
      paintGmoney();
      return;
    }
    renderDongMap();
  }

  /* ---------------------------------------------------------------- 광명사랑화폐 가맹점 레이어 */
  /* 6,653곳을 모두 마커로 만들면 무거우므로, 화면 픽셀 격자로 묶어
     줌아웃 = 숫자 배지, 줌인 = 개별 핀(누르면 상호·업종·주소 말풍선)으로 그린다. */
  var GM = { loaded: false, loading: false, err: null, data: null, leafLayer: null, objects: [],
             count: 0, clusters: 0, pins: 0, bubble: null, kpts: null, timer: null, ms: 0, leafOpen: false };

  function gmAvailable() { return !!(GMD && (GMD.total | 0) > 0); }

  function syncShopsBtns() {
    var b = $('#shopsBtn');
    if (b) b.setAttribute('aria-pressed', String(!!STATE.shops));
  }

  function toggleShops() {
    var next = !STATE.shops;
    var patch = { shops: next };
    if (STATE.cat === 'shop') patch.cat = 'all';
    apply(patch);
    toast(next
      ? '생활가게(일반 동네가게)까지 함께 봅니다. 다시 누르면 접습니다.'
      : '생활가게를 접었습니다. 온가게와 건강·돌봄·집수리 거점 위주로 봅니다.');
  }

  function syncGmoneyBtns() {
    ['#gmoneyBtn', '#gmoneyBtnOg'].forEach(function (s) {
      var b = $(s);
      if (!b) return;
      if (!gmAvailable()) { b.hidden = true; return; }
      b.hidden = false;
      b.setAttribute('aria-pressed', String(!!STATE.gmoney));
      var n = b.querySelector('.n');
      if (n) n.textContent = fmt(GMD.matched || 0);
    });
  }

  function gmFetch() {
    if (GM.loaded || GM.loading) return;
    if (!window.fetch) { GM.err = 'fetch 미지원'; return; }
    GM.loading = true;
    fetch('data/gmoney.json', { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (d) {
      GM.data = d;
      GM.kpts = null;
      GM.loaded = true;
      GM.loading = false;
      GM.err = null;
      paintGmoney();
      if (GM.wantedToast) {
        GM.wantedToast = false;
        toast('광명사랑화폐 가맹점 ' + fmt((d.places || []).length) + '곳을 지도에 표시합니다.');
      }
    }).catch(function (e) {
      GM.loading = false;
      GM.err = String((e && e.message) || e);
      toast('광명사랑화폐 가맹점 자료를 불러오지 못했습니다. 잠시 뒤 다시 켜 주세요.');
    });
  }

  /* 업종 표기 "(한식/한식)" → "한식" 처럼 괄호·중복을 풀어 읽기 쉽게. */
  function gmType(t) {
    var s = String(t || '').replace(/[()]/g, ' ').replace(/\s+/g, ' ').trim();
    if (!s) return '가맹점';
    var parts = s.split('/');
    if (parts.length === 2 && parts[0].trim() === parts[1].trim()) s = parts[0].trim();
    return s;
  }

  /* 겹쳐 보이는 배지·핀을 가까운 것끼리 합치되, 자리를 옮기지 않아
     합쳐진 묶음이 이웃을 연달아 삼키지 않게 한다(큰 묶음부터 자리를 잡는다). */
  function gmBadgeSize(n) { return n >= 100 ? 44 : n >= 20 ? 36 : n === 1 ? 16 : 30; }
  function gmMerge(list) {
    var cur = list.slice();
    for (var pass = 0; pass < 4; pass++) {
      var kept = [], merged = false;
      cur.sort(function (a, b) { return b.n - a.n; });
      cur.forEach(function (it) {
        for (var i = 0; i < kept.length; i++) {
          var k = kept[i], dx = k.x - it.x, dy = k.y - it.y;
          var need = (k.sz + it.sz) / 2;
          if (dx * dx + dy * dy < need * need) {
            k.n += it.n;
            k.pts = k.pts.concat(it.pts);
            k.sz = gmBadgeSize(k.n);
            merged = true;
            return;
          }
        }
        kept.push(it);
      });
      cur = kept;
      if (!merged) break;
    }
    return cur;
  }

  /* 화면 픽셀 격자로 가까운 가맹점을 묶는다. 줌아웃하면 칸이 커지고,
     묶음 수가 상한(cap)을 넘으면 칸을 키워 DOM 개수를 일정하게 유지한다. */
  function gmGroup(items, grid, cap) {
    var g = Math.max(8, grid), out = [];
    for (var round = 0; round < 5; round++) {
      var buckets = {}, keys = [];
      items.forEach(function (it) {
        var k = Math.floor(it.x / g) + ':' + Math.floor(it.y / g);
        var b = buckets[k];
        if (!b) { b = buckets[k] = { x: 0, y: 0, lat: 0, lng: 0, n: 0, pts: [] }; keys.push(k); }
        b.x += it.x; b.y += it.y; b.lat += it.lat; b.lng += it.lng; b.n++; b.pts.push(it.p);
      });
      out = keys.map(function (k) {
        var b = buckets[k];
        return { x: b.x / b.n, y: b.y / b.n, lat: b.lat / b.n, lng: b.lng / b.n, n: b.n,
          sz: gmBadgeSize(b.n), pts: b.pts };
      });
      /* 배지·핀끼리 겹치지 않게 가까운 묶음을 합친다. */
      out = gmMerge(out);
      if (out.length <= cap || g >= 260) break;
      g = Math.round(g * 1.5);
    }
    return out;
  }

  /* 카드 모양을 넣은 지역화폐 핀 — 기존 장소 핀(둥근 점)과 구분된다. */
  function gmPinSVG() {
    return '<svg width="26" height="32" viewBox="0 0 26 32" aria-hidden="true">' +
      '<path d="M13 1.1C6.5 1.1 1.2 6.2 1.2 12.5c0 8.1 11.8 18.3 11.8 18.3s11.8-10.2 11.8-18.3C24.8 6.2 19.5 1.1 13 1.1z" fill="#D97706" stroke="#fff" stroke-width="2"/>' +
      '<rect x="7.3" y="7.9" width="11.4" height="9" rx="1.9" fill="#fff"/>' +
      '<rect x="7.3" y="10" width="4.6" height="1.7" rx=".85" fill="#B45309" opacity=".6"/>' +
      '<rect x="7.3" y="13.4" width="11.4" height="1.9" fill="#B45309" opacity=".72"/></svg>';
  }
  function gmClusterClass(n) { return n >= 100 ? ' gmcl-3' : n >= 20 ? ' gmcl-2' : ''; }
  function gmClusterNum(n) { return n > 999 ? '999+' : String(n); }
  function gmPopupHTML(p) {
    return '<div class="gmbub"><b>' + esc(p.n) + '</b>' +
      '<span class="gmbub-t">💳 ' + esc(gmType(p.t)) + '</span>' +
      '<span class="gmbub-a">' + esc(p.a) + '</span></div>';
  }
  /* 가장 깊이 확대해도 더 나뉘지 않는 묶음(같은 건물·좌표)은 가게 이름을 보여 준다. */
  function gmClusterListHTML(g) {
    var rows = g.pts.slice(0, 8).map(function (p) {
      return '<li><span>' + esc(p.n) + '</span><span class="muted">' + esc(gmType(p.t)) + '</span></li>';
    }).join('');
    return '<div class="gmbub gmbub-list"><b>' + fmt(g.n) + '곳이 같은 자리에 있습니다</b>' +
      '<ul>' + rows + '</ul>' +
      (g.n > 8 ? '<span class="gmbub-a">외 ' + fmt(g.n - 8) + '곳</span>' : '') + '</div>';
  }

  /* ---- 카카오맵: 뷰포트 안의 가맹점만 격자로 묶어 CustomOverlay 로 그린다. ---- */
  function gmKakaoPoints() {
    if (GM.kpts) return GM.kpts;
    GM.kpts = ((GM.data && GM.data.places) || []).map(function (p) {
      var la = +p.y, ln = +p.x;
      return { p: p, lat: la, lng: ln, ll: new kakao.maps.LatLng(la, ln) };
    }).filter(function (q) { return q.lat && q.lng; });
    return GM.kpts;
  }
  function gmKakaoGrid(level) {
    return level >= 8 ? 108 : level >= 6 ? 88 : level >= 5 ? 78 : level >= 4 ? 68 : level >= 3 ? 60 : 52;
  }
  function gmBubbleClose() {
    if (GM.bubble) { try { GM.bubble.setMap(null); } catch (e) {} GM.bubble = null; }
  }
  function gmBubble(p, ll) {
    gmBubbleClose();
    var el = document.createElement('div');
    el.className = 'gm-pop';
    el.innerHTML = gmPopupHTML(p) + '<button class="gmbub-x" type="button" aria-label="닫기">✕</button>';
    el.addEventListener('click', function (ev) { ev.stopPropagation(); });
    var ov = new kakao.maps.CustomOverlay({
      position: ll, content: el, xAnchor: 0.5, yAnchor: 1.34, zIndex: 20, clickable: true
    });
    ov.setMap(MAP.map);
    GM.bubble = ov;
    var x = el.querySelector('.gmbub-x');
    if (x) x.addEventListener('click', function (ev) { ev.stopPropagation(); gmBubbleClose(); });
  }
  function gmClusterBubble(g, ll, yAnchor) {
    gmBubbleClose();
    var el = document.createElement('div');
    el.className = 'gm-pop';
    el.innerHTML = gmClusterListHTML(g) + '<button class="gmbub-x" type="button" aria-label="닫기">✕</button>';
    el.addEventListener('click', function (ev) { ev.stopPropagation(); });
    var ov = new kakao.maps.CustomOverlay({
      position: ll, content: el, xAnchor: 0.5, yAnchor: yAnchor || 1.2, zIndex: 20, clickable: true
    });
    ov.setMap(MAP.map);
    GM.bubble = ov;
    var x = el.querySelector('.gmbub-x');
    if (x) x.addEventListener('click', function (ev) { ev.stopPropagation(); gmBubbleClose(); });
  }
  function gmZoomTo(g) {
    if (!(MAP.mode === 'kakao' && MAP.map)) return;
    var map = MAP.map, lv = map.getLevel(), ll = new kakao.maps.LatLng(g.lat, g.lng);
    gmBubbleClose();
    if (lv <= 1) { gmClusterBubble(g, ll, 0.6); return; }
    var target = Math.max(1, lv - 2);
    try { map.setLevel(target, { anchor: ll, animate: true }); }
    catch (e) { map.setLevel(target); map.setCenter(ll); }
  }
  function gmKakaoClear() {
    gmBubbleClose();
    GM.objects.forEach(function (o) { try { o.setMap(null); } catch (e) {} });
    GM.objects = [];
  }
  function gmKakaoIdle() {
    if (!STATE.gmoney) return;
    clearTimeout(GM.timer);
    GM.timer = setTimeout(function () { if (MAP.mode === 'kakao') paintGmoney(); }, 80);
  }
  /* 카카오 지도 DOM 크기(버전에 따라 getSize 가 없어 컨테이너에서 읽는다). */
  function gmMapBox(map) {
    var el = null;
    try { el = map.getContainer ? map.getContainer() : (map.getNode ? map.getNode() : null); } catch (e) {}
    var w = el ? el.clientWidth : 0, h = el ? el.clientHeight : 0;
    if (!w || !h) { w = window.innerWidth; h = window.innerHeight; }
    return { w: w, h: h };
  }
  /* 지도 컨테이너 기준 픽셀 좌표. containerPointFromCoords 가 없으면 중심점 기준으로 환산한다. */
  function gmContainerPoint(map, proj, ll, W, H) {
    try {
      if (proj.containerPointFromCoords) {
        var cp = proj.containerPointFromCoords(ll);
        if (cp && isFinite(cp.x) && isFinite(cp.y)) return cp;
      }
    } catch (e) {}
    try {
      var c0 = proj.pointFromCoords(map.getCenter()), p1 = proj.pointFromCoords(ll);
      return { x: p1.x - c0.x + W / 2, y: p1.y - c0.y + H / 2 };
    } catch (e2) { return { x: 0, y: 0 }; }
  }

  function gmKakaoRender() {
    var t0 = (window.performance && performance.now) ? performance.now() : Date.now();
    gmKakaoClear();
    GM.count = 0; GM.clusters = 0; GM.pins = 0;
    if (!(MAP.mode === 'kakao' && MAP.map) || !GM.loaded) return;
    try {
    var map = MAP.map, proj = map.getProjection(), box = gmMapBox(map);
    var W = box.w, H = box.h, bounds = map.getBounds(), level = map.getLevel();
    var items = [];
    gmKakaoPoints().forEach(function (q) {
      if (!bounds.contain(q.ll)) return;
      var cp = gmContainerPoint(map, proj, q.ll, W, H);
      if (cp.x < -100 || cp.x > W + 100 || cp.y < -100 || cp.y > H + 100) return;
      items.push({ x: cp.x, y: cp.y, lat: q.lat, lng: q.lng, p: q.p });
    });
    var groups = gmGroup(items, gmKakaoGrid(level), 190);
    groups.forEach(function (g) {
      if (g.n === 1) {
        var p = g.pts[0], ll = new kakao.maps.LatLng(g.lat, g.lng);
        var el = document.createElement('button');
        el.type = 'button';
        el.className = 'gmpin';
        el.title = p.n + ' · ' + gmType(p.t);
        el.setAttribute('aria-label', p.n + ', ' + gmType(p.t) + ', ' + p.a);
        el.innerHTML = gmPinSVG();
        el.addEventListener('click', function (ev) { ev.stopPropagation(); gmBubble(p, ll); });
        var ov = new kakao.maps.CustomOverlay({
          position: ll, content: el, xAnchor: 0.5, yAnchor: 1, zIndex: 6, clickable: true
        });
        ov.setMap(MAP.map);
        GM.objects.push(ov);
        GM.pins++;
      } else {
        var ll2 = new kakao.maps.LatLng(g.lat, g.lng);
        var cb = document.createElement('button');
        cb.type = 'button';
        cb.className = 'gmcl' + gmClusterClass(g.n);
        cb.title = fmt(g.n) + '곳 모인 구역 — 눌러서 확대';
        cb.setAttribute('aria-label', fmt(g.n) + '곳 모인 구역, 눌러서 확대');
        cb.textContent = gmClusterNum(g.n);
        cb.addEventListener('click', function (ev) { ev.stopPropagation(); gmZoomTo(g); });
        var ov2 = new kakao.maps.CustomOverlay({
          position: ll2, content: cb, xAnchor: 0.5, yAnchor: 0.5, zIndex: 5, clickable: true
        });
        ov2.setMap(MAP.map);
        GM.objects.push(ov2);
        GM.clusters++;
      }
    });
    GM.count = groups.length;
    GM.err = null;
    } catch (e) {
      GM.err = String((e && e.message) || e);
    }
    GM.ms = Math.round(((window.performance && performance.now) ? performance.now() : Date.now()) - t0);
  }

  /* ---- Leaflet 폴백: 같은 격자 묶음 + 개별 핀 팝업(상호·업종·주소) ---- */
  function gmLeafGrid(z) {
    return z >= 17 ? 46 : z >= 16 ? 50 : z >= 15 ? 56 : z >= 14 ? 64 : z >= 13 ? 72 : z >= 12 ? 82 : 94;
  }
  function gmLeafRender() {
    var t0 = (window.performance && performance.now) ? performance.now() : Date.now();
    if (!GM.leafLayer) GM.leafLayer = L.layerGroup().addTo(MAP.leaf);
    GM.leafLayer.clearLayers();
    GM.count = 0; GM.clusters = 0; GM.pins = 0;
    if (!(MAP.mode === 'leaf' && MAP.leaf) || !GM.loaded) return;
    var map = MAP.leaf, z = map.getZoom(), bounds = map.getBounds().pad(0.18);
    var items = [];
    ((GM.data && GM.data.places) || []).forEach(function (p) {
      var la = +p.y, ln = +p.x;
      if (!la || !ln || !bounds.contains([la, ln])) return;
      var cp = map.latLngToContainerPoint([la, ln]);
      items.push({ x: cp.x, y: cp.y, lat: la, lng: ln, p: p });
    });
    var groups = gmGroup(items, gmLeafGrid(z), 190);
    groups.forEach(function (g) {
      var c = [g.lat, g.lng];
      if (g.n === 1) {
        var p = g.pts[0];
        var ic = L.divIcon({
          className: 'mdiv', html: '<span class="gmpin-leaf">' + gmPinSVG() + '</span>',
          iconSize: [26, 32], iconAnchor: [13, 32]
        });
        var cm = L.marker(c, { icon: ic, title: p.n + ' · ' + gmType(p.t), keyboard: false });
        cm.bindPopup(gmPopupHTML(p), {
          className: 'gmbub-pop', maxWidth: 260, closeButton: true, offset: [0, -30], autoPan: true
        });
        GM.leafLayer.addLayer(cm);
        GM.pins++;
      } else {
        var size = g.n >= 100 ? 44 : g.n >= 20 ? 36 : 30;
        var ci = L.divIcon({
          className: 'mdiv', html: '<span class="gmcl' + gmClusterClass(g.n) + '">' + gmClusterNum(g.n) + '</span>',
          iconSize: [size, size], iconAnchor: [size / 2, size / 2]
        });
        var c2 = L.marker(c, { icon: ci, title: fmt(g.n) + '곳 모인 구역 — 눌러서 확대', keyboard: false });
        c2.on('click', function () {
          if (map.getZoom() >= 19) {
            c2.bindPopup(gmClusterListHTML(g), { className: 'gmbub-pop', maxWidth: 280, closeButton: true, autoPan: true }).openPopup();
            return;
          }
          map.setView(c, Math.min(19, map.getZoom() + 2));
        });
        GM.leafLayer.addLayer(c2);
        GM.clusters++;
      }
    });
    GM.count = groups.length;
    GM.ms = Math.round(((window.performance && performance.now) ? performance.now() : Date.now()) - t0);
  }

  /* ---- 동 지도(SVG) 폴백: 같은 격자 묶음을 숫자 배지로 ---- */
  function gmSvgGroups() {
    var items = [];
    ((GM.data && GM.data.places) || []).forEach(function (p) {
      var la = +p.y, ln = +p.x;
      if (!la || !ln) return;
      var xy = svgProj(la, ln);
      if (!isFinite(xy[0]) || !isFinite(xy[1])) return;
      items.push({ x: xy[0], y: xy[1], lat: la, lng: ln, p: p });
    });
    return gmGroup(items, 22, 80);
  }

  function gmClear() {
    if (GM.leafLayer) { try { GM.leafLayer.clearLayers(); } catch (e) {} }
    gmKakaoClear();
    GM.count = 0; GM.clusters = 0; GM.pins = 0;
  }

  function paintGmoney() {
    if (!STATE.gmoney) {
      gmClear();
      if (MAP.mode === 'svg') renderDongMap();
      return;
    }
    if (!GM.loaded) { gmFetch(); return; }
    if (MAP.mode === 'kakao' && MAP.map) { gmKakaoRender(); return; }
    if (MAP.mode === 'leaf' && MAP.leaf) { gmLeafRender(); return; }
    renderDongMap();
  }

  function toggleGmoney() {
    if (!gmAvailable()) { toast('광명사랑화폐 가맹점 자료가 아직 없습니다.'); return; }
    STATE.gmoney = !STATE.gmoney;
    GM.wantedToast = STATE.gmoney && !GM.loaded;
    syncGmoneyBtns();
    if (STATE.gmoney) gmFetch();
    apply({});
    toast(STATE.gmoney ? '광명사랑화폐 가맹점만 골라 보고, 지도에 주황 핀·숫자로 묶어 표시합니다.' : '광명사랑화폐 가맹점 보기를 껐습니다. 온가게·건강·돌봄 위주로 돌아갑니다.');
  }

  /* 광명 범위 밖 좌표는 bounds 계산에서 제외해 지도가 과하게 축소되지 않게 한다. */
  function inGwangmyeong(p) { return p.lat > 37.35 && p.lat < 37.55 && p.lng > 126.75 && p.lng < 126.95; }
  function mapContainerVisible() {
    var el = $('#kakaoMap');
    if (!el || $('#panel-map').hidden) return false;
    var r = el.getBoundingClientRect();
    return r.width > 80 && r.height > 80;
  }
  /* 숨겨졌거나 크기가 0인 컨테이너에서 bounds를 맞추면 지도가 한반도 수준으로 축소된다.
     보일 때 relayout 후 다시 맞추도록 미뤄 둔다. */
  function fitAll() {
    var pts = CURRENT.filter(function (p) { return p.lat && p.lng && inGwangmyeong(p); });
    if (!mapContainerVisible()) { MAP.pendingFit = true; return; }
    MAP.pendingFit = false;
    if (MAP.mode === 'kakao') {
      if (!MAP.map) return;
      try { MAP.map.relayout(); } catch (e) {}
      var c = META.center || { lat: 37.4483, lng: 126.8632 };
      if (!pts.length) { MAP.map.setCenter(new kakao.maps.LatLng(c.lat, c.lng)); MAP.map.setLevel(7); return; }
      var b = new kakao.maps.LatLngBounds();
      pts.forEach(function (p) { b.extend(new kakao.maps.LatLng(p.lat, p.lng)); });
      MAP.map.setBounds(b, 40, 40, 40, 40);
      /* 그래도 과하게 축소됐으면 광명 중심으로 되돌린다. */
      setTimeout(function () {
        try {
          if (MAP.map.getLevel() > 9) { MAP.map.setCenter(new kakao.maps.LatLng(c.lat, c.lng)); MAP.map.setLevel(7); }
        } catch (e) {}
      }, 120);
      return;
    }
    if (MAP.mode === 'leaf' && MAP.leaf) {
      try { MAP.leaf.invalidateSize(); } catch (e) {}
      if (!pts.length) { MAP.leaf.setView([META.center.lat, META.center.lng], 13); return; }
      var lb = L.latLngBounds(pts.map(function (p) { return [p.lat, p.lng]; }));
      MAP.leaf.fitBounds(lb, { padding: [30, 30], maxZoom: 16 });
      if (MAP.leaf.getZoom() < 11) MAP.leaf.setView([META.center.lat, META.center.lng], 13);
    }
  }
  function ensureMapFit() {
    [60, 300].forEach(function (ms) {
      setTimeout(function () {
        if (!mapContainerVisible()) return;
        if (MAP.mode === 'kakao' && MAP.map) { try { MAP.map.relayout(); } catch (e) {} }
        if (MAP.mode === 'leaf' && MAP.leaf) { try { MAP.leaf.invalidateSize(); } catch (e) {} }
        fitAll();
      }, ms);
    });
  }

  /* 모바일 회전·주소창 높이 변화 등 크기 변경 시 지도 재맞춤 (카카오 모드 포함) */
  if (!MAP.__mobileResizeBound) {
    MAP.__mobileResizeBound = true;
    var mrt = null;
    var onResize = function () {
      clearTimeout(mrt);
      mrt = setTimeout(function () { if (mapContainerVisible()) ensureMapFit(); }, 250);
    };
    window.addEventListener('resize', onResize);
    window.addEventListener('orientationchange', onResize);
  }

  /* 지도 옆 목록: 가게 목록 / 이야기 탭 */
  function storyText(p) { return (p.og && (p.og.story || p.og.desc)) || ''; }
  function renderStoryList() {
    var el = $('#storyList');
    if (!el) return;
    var list = CURRENT.filter(function (p) { return storyText(p); });
    /* 현재 지도에 보이는 영역 안의 이야기 가게만 */
    try {
      if (MAP.mode === 'kakao' && MAP.map && mapContainerVisible()) {
        var bd = MAP.map.getBounds();
        var inView = list.filter(function (p) { return p.lat && bd.contain(new kakao.maps.LatLng(p.lat, p.lng)); });
        if (inView.length || MAP.map.getLevel() <= 9) list = inView;
      } else if (MAP.mode === 'leaf' && MAP.leaf && mapContainerVisible()) {
        var lb2 = MAP.leaf.getBounds();
        list = list.filter(function (p) { return p.lat && lb2.contains([p.lat, p.lng]); });
      }
    } catch (e) {}
    var cnt = $('#listStoryCnt');
    if (cnt) cnt.textContent = list.length ? fmt(list.length) : '';
    if (!list.length) {
      el.innerHTML = '<div class="empty"><b>아직 이 테마의 가게가 없어요</b><p>아는 곳을 제안해 주세요. 제안이 모이면 검색박스 위 테마 버튼 자리에 나타납니다.</p><button class="btn btn-primary btn-sm" type="button" data-theme-suggest>테마·가게 제안하기</button></div>';
      return;
    }
    el.innerHTML = list.slice(0, 5).map(function (p) {
      return '<article role="button" tabindex="0" class="story-card" data-story-id="' + esc(p.id) + '">' +
        '<span class="st-name">' + esc(p.name) + '</span>' +
        '<span class="st-meta">' + esc(p.dong || '') + (p.og && p.og.type ? ' · ' + esc(p.og.type) : '') + '</span>' +
        '<span class="st-quote">“' + esc(storyText(p)) + '”</span>' + miniMapHTML(p, false) + '</article>';
    }).join('');
    initMiniMaps(el); syncListHeight();
    $$('#storyList [data-story-id]').forEach(function (b) {
      b.addEventListener('click', function () { openModal(b.dataset.storyId, true); });
    });
  }
  function setListTab(name) {
    MAP.listTab = name;
    var shops = name !== 'stories';
    $('#listTabShops').classList.toggle('is-on', shops);
    $('#listTabShops').setAttribute('aria-selected', String(shops));
    $('#listTabStories').classList.toggle('is-on', !shops);
    $('#listTabStories').setAttribute('aria-selected', String(!shops));
    $('#cardList').hidden = !shops;
    $('#storyList').hidden = shops;
    if (shops) { var mw = $('#moreWrap'); if (mw) mw.hidden = CURRENT.length <= STATE[STATE.mode === 'ongage' ? 'ogPage' : 'page'] * PAGE; }
    else { $('#moreWrap').hidden = true; renderStoryList(); }
  }

  /* ---------------------------------------------------------------- SVG 동 지도 */
  function svgProj(lat, lng) {
    var b = META.bounds || {};
    if (!b.north || !b.east) return [NaN, NaN];
    var W = 660, PAD = 18;
    var cos = Math.cos(((b.north + b.south) / 2) * Math.PI / 180);
    var K = (W - 2 * PAD) / ((b.east - b.west) * cos);
    return [(lng - b.west) * cos * K + PAD, (b.north - lat) * K + PAD];
  }

  function renderDongMap() {
    var svg = $('#mapSvg');
    if (!svg || !DONGS.length) return;
    var counts = {};
    CURRENT.forEach(function (p) { counts[p.dong] = (counts[p.dong] || 0) + 1; });
    var max = 1;
    Object.keys(counts).forEach(function (k) { if (counts[k] > max) max = counts[k]; });
    var html = '';
    DONGS.forEach(function (d) {
      var c = counts[d.n] || 0;
      var t = max > 0 ? c / max : 0;
      var fill = c === 0 ? '#EADFCC' : 'rgba(194,71,15,' + (0.14 + 0.56 * Math.sqrt(t)).toFixed(2) + ')';
      var sel = (STATE.mode === 'ongage' ? STATE.ogDong : STATE.dong) === d.n ? ' is-sel' : '';
      html += '<path class="dong' + sel + '" data-dong="' + esc(d.n) + '" d="' + d.path + '" style="--f:' + fill + '">' +
        '<title>' + esc(d.n) + ' ' + fmt(c) + '곳</title></path>';
    });
    DONGS.forEach(function (d) {
      var c = counts[d.n] || 0;
      var r = c ? 6 + Math.sqrt(c) * 1.35 : 0;
      if (c) {
        html += '<circle class="bub" cx="' + d.cx + '" cy="' + d.cy + '" r="' + r.toFixed(1) + '"></circle>';
        html += '<text class="bub-t" x="' + d.cx + '" y="' + d.cy + '">' + (c > 999 ? '999+' : c) + '</text>';
        html += '<text class="dlab" x="' + d.cx + '" y="' + (d.cy + r + 13) + '" text-anchor="middle">' + esc(d.n) + '</text>';
      } else {
        html += '<text class="dlab" x="' + d.cx + '" y="' + d.cy + '" text-anchor="middle" opacity=".75">' + esc(d.n) + '</text>';
      }
    });
    if (STATE.gmoney && GM.loaded) {
      var gs = gmSvgGroups(), marks = [];
      gs.forEach(function (g) {
        var x = g.x.toFixed(1), y = g.y.toFixed(1);
        if (g.n === 1) {
          marks.push('<circle class="gm-pin" cx="' + x + '" cy="' + y + '" r="3.4"><title>' +
            esc(g.pts[0].n) + ' · ' + esc(gmType(g.pts[0].t)) + '</title></circle>');
        } else {
          var r = 7 + Math.min(9, Math.sqrt(g.n) * 1.1);
          marks.push('<g class="gm-badge"><circle cx="' + x + '" cy="' + y + '" r="' + r.toFixed(1) + '"/>' +
            '<text x="' + x + '" y="' + (g.y + 3.1).toFixed(1) + '">' + (g.n > 99 ? '99+' : g.n) + '</text>' +
            '<title>광명사랑화폐 가맹점 ' + fmt(g.n) + '곳 모인 구역</title></g>');
        }
      });
      if (marks.length) html += '<g class="gm-layer">' + marks.join('') + '</g>';
      GM.count = gs.length; GM.clusters = gs.filter(function (g) { return g.n > 1; }).length;
      GM.pins = gs.filter(function (g) { return g.n === 1; }).length;
    }
    svg.innerHTML = html;
  }

  /* ---------------------------------------------------------------- 모달 */
  function dirLinks(p) {
    var nm = encodeURIComponent(p.name);
    return '<div class="dir-links">' +
      (p.kakao_url ? '<a class="kakao" href="' + esc(p.kakao_url) + '" target="_blank" rel="noopener">카카오맵 상세 ↗</a>' : '') +
      '<a href="https://map.kakao.com/link/to/' + nm + ',' + p.lat + ',' + p.lng + '" target="_blank" rel="noopener">길찾기 ↗</a>' +
      (p.og && p.og.home ? '<a href="' + esc(p.og.home) + '" target="_blank" rel="noopener">누리집 ↗</a>' : '') +
      (p.haebom_url ? '<a href="' + esc(p.haebom_url) + '" target="_blank" rel="noopener">해봄 원문 ↗</a>' : '') +
      '</div>';
  }

  function findPlace(id) {
    for (var i = 0; i < PLACES.length; i++) if (PLACES[i].id === id) return PLACES[i];
    return null;
  }

  function openModal(id, fromMap) {
    var p = findPlace(id);
    if (!p) return;
    STATE.sel = id;
    var c = CAT[p.category] || { label: p.category };
    var og = p.og || null;
    $('#mMeta').innerHTML = '<span class="badge ' + p.category + '">' + esc(c.label) + '</span>' +
      '<span class="badge" style="background:#F5E9D9;color:#6B5547">' + esc(p.sub_category) + '</span>' +
      (og && og.mark ? '<span class="badge og">온가게</span>' : '') +
      (og && !og.mark ? '<span class="badge ogc">온가게 후보</span>' : '') +
      (p.gmoney ? '<span class="badge gmoney" title="광명사랑화폐 가맹점">💳 광명사랑화폐</span>' : '') +
      (!p.gmoney && p.gmoney_ambiguous ? '<span class="badge gmoney-q" title="광명사랑화폐 가맹점으로 보이지만 확인이 필요합니다">💳 확인 필요</span>' : '') +
      dutyBadge(p) + '';
    $('#mTitle').textContent = p.name;
    $('#mSub').innerHTML = '<span>' + esc(p.dong || '동 미확인') + '</span><span>' + esc(p.address || '주소 미확인') + '</span>';

    var kv = '<dl class="kv">' +
      '<dt>분야</dt><dd>' + esc(c.label) + ' · ' + esc(p.sub_category) + '</dd>' +
      '<dt>행정동</dt><dd>' + esc(p.dong || '미확인') + '</dd>' +
      '<dt>주소</dt><dd>' + esc(p.address || '미확인') + '</dd>' +
      '<dt>개업일</dt><dd>' + (p.opened_at ? esc(p.opened_at.replace(/-/g, '.').replace(/\.(\d{2})$/, function (m, x) { return ' ' + x; })) + ' <span class="muted">(인허가일)</span>' : '<span class="muted">미확인 — 제보로 채울 수 있어요</span>') + '</dd>' +
      '<dt>전화</dt><dd>' + (p.phone ? '<a class="tel-link" href="tel:' + esc(p.phone.replace(/[^0-9+]/g, '')) + '">📞 ' + esc(p.phone) + '</a>' : '<span class="muted">미확인</span>') + '</dd>' +
      (dutyInfo(p) ? '<dt>주말·야간 영업</dt><dd><b>주말·야간 당번약국</b> <span class="muted">· ' + esc(dutyInfo(p)) + ' (공공데이터 기준, 방문 전 전화로 확인해 주세요)</span></dd>' : '') +
      (p.gmoney ? '<dt>광명사랑화폐</dt><dd><b>가맹점</b>' + (p.gmoney_type ? ' <span class="muted">· ' + esc(p.gmoney_type) + '</span>' : '') + (GMD.stdDate ? ' <span class="muted">(' + esc(GMD.stdDate) + ' 기준)</span>' : (GMD.collected ? ' <span class="muted">(' + esc(GMD.collected) + ' 수집)</span>' : '')) + '</dd>' : '') +
      (!p.gmoney && p.gmoney_ambiguous ? '<dt>광명사랑화폐</dt><dd><b style="color:#8A6512">확인 필요</b>' + (p.gmoney_note ? ' <span class="muted">· ' + esc(p.gmoney_note) + '</span>' : '') + '</dd>' : '') +
      '</dl>';
    var html = '<div class="sec"><h3>위치 약도</h3>' + miniMapHTML(p, true) + '</div>' + '<div class="sec"><h3>기본 정보</h3>' + kv +
      (!p.gmoney && p.gmoney_ambiguous ? '<p class="mini-hint">광명사랑화폐 가맹점일 수 있지만 가게 이름·주소만으로는 확정할 수 없어 「확인 필요」로만 표시했습니다. 가게에 직접 확인해 주세요.</p>' : '') + '</div>';

    if (og) {
      var grpTags = pGroups(p).map(function (g) {
        return '<span class="og-grp"><i style="background:' + groupColor(g) + '"></i>' + esc(g) + '</span>';
      }).join(' ');
      html += '<div class="sec"><h3>어떤 온가게인가요</h3>' +
        (og.desc ? '<p style="font-size:13.5px;line-height:1.7;color:var(--ink-2)">' + esc(og.desc) + '</p>' : '') +
        '<div class="tags" style="margin-top:7px">' + grpTags + '</div>' +
        (og.works && og.works.length ? '<div style="margin-top:8px"><span class="k" style="font-size:11.5px;font-weight:800;color:var(--brand)">이런 일을 합니다</span><ul class="plain" style="margin:4px 0 0;padding-left:16px;font-size:13px;line-height:1.65;color:var(--ink-2)">' +
          og.works.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul></div>' : '') +
        '</div>';
      html += '<div class="sec og-story-block"><h3>온가게 이야기</h3>' +
        (og.story ? '<p class="k">' + (og.src === 'h' ? '해봄에 공개된 미션' : '이루고 싶은 가치') + '</p><p>' + esc(og.story) + '</p>'
          : '<p class="muted" style="font-size:13px;line-height:1.7">아직 이야기가 올라오지 않았습니다. 이 온가게가 왜 시작했고 무엇을 소중히 여기는지, 담당자가 직접 들려주는 자리입니다.</p>') +
        (og.addr ? '<p class="k" style="margin-top:8px">찾아가는 길</p><p style="font-size:13px;color:var(--ink-2)">' + esc(og.addr) + '</p>' : '') +
        (og.approx ? '<p class="mini-hint">주소가 확인되지 않아 동 대표 좌표로 표시했습니다.</p>' : '') +
        '<div style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap">' +
        '<button class="btn btn-ghost btn-sm" type="button" data-ognews="' + esc(p.name) + '">오늘 소식 남기기</button>' +
        '</div></div>';
      if (OG.types && OG.types[og.type]) {
        html += '<div class="sec"><h3>' + esc(og.type) + '란?</h3><p style="font-size:13px;line-height:1.7;color:var(--ink-2)">' + esc(OG.types[og.type]) + '</p></div>';
      }
      html += '<div class="sec"><h3>출처</h3><p class="mini-hint">' +
        (og.src === 'h' ? '소개와 하는 일은 해봄(haebom.it)에 공개된 내용을 가져왔습니다.' :
          og.src === 'r' ? '협동조합 설립 신고 자료에 있는 기본 정보입니다. 아직 담당자가 확인하지 않은 곳이라 지금은 운영하지 않을 수도 있습니다.' :
            '있을지도 생활지도에서 모은 정보입니다.') + '</p></div>';
    }

    var op = passOf(p.id);
    if (op) {
      var used = passUsed(p.id);
      html += '<div class="sec pass-block"><h3>온가게 패스 혜택</h3>' +
        '<p class="pass-pill">🎟️ ' + esc(op.benefit) + '</p>' +
        '<p class="mini-hint">가게주인이 마이페이지에서 설정한 혜택입니다. 방문했으면 마이페이지의 찜 목록에서 <b>패스</b>를 눌러 두세요.' +
        (used ? ' 지금 이 브라우저에서 <b>연결됨</b>으로 표시되어 있습니다.' : '') + '</p></div>';
    }

    var featShown = (p.features || []).filter(function (f) { return f !== '동 대표좌표'; });
    if (featShown.length) {
      html += '<div class="sec"><h3>특징</h3><div class="tags">' +
        featShown.map(function (f) { return '<span class="tag">' + esc(f) + '</span>'; }).join('') + '</div></div>';
    }
    if (p.summary) html += '<div class="sec"><h3>소개</h3><p style="font-size:13.5px;line-height:1.7;color:var(--ink-2)">' + esc(p.summary) + '</p></div>';
    html += '<div class="sec"><h3>길찾기·원문</h3>' + dirLinks(p) + '</div>';
    $('#mBody').innerHTML = html; initMiniMaps($('#mBody'));

    var m = $('#modal'); m.hidden = false;
    document.body.style.overflow = 'hidden';
    $('#mClose').focus();
    pushRecent(p.id);
    bump('cat', p.category, 1);
    if (p.category === 'se') bump('og', pGroups(p)[0], 2);
    syncFavBtn();
    renderMyIfOpen();
    if (fromMap && MAP.mode === 'kakao' && MAP.map && p.lat) {
      MAP.map.panTo(new kakao.maps.LatLng(p.lat, p.lng));
    }
    $$('.pcard').forEach(function (el) { el.classList.toggle('is-active', el.dataset.id === id); });
  }

  function closeModal() {
    $('#modal').hidden = true;
    document.body.style.overflow = '';
    $$('.pcard').forEach(function (el) { el.classList.remove('is-active'); });
  }

  function syncFavBtn() {
    var b = $('#mFav');
    if (!b) return;
    var on = STATE.sel ? isFav(STATE.sel) : false;
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', String(on));
    b.lastChild.nodeValue = on ? ' 단골에서 빼기' : ' 단골로 담기';
  }

  /* ---------------------------------------------------------------- 제보 */
  var RKEY = 'issuljido.reports.v2';
  function getReports() {
    try { return JSON.parse(localStorage.getItem(RKEY) || '[]'); } catch (e) { return []; }
  }
  function setReports(r) {
    try { localStorage.setItem(RKEY, JSON.stringify(r)); } catch (e) {}
    renderReports();
  }
  function renderReports() {
    var list = getReports();
    $('#repCount').textContent = list.length;
    $('#tabRepNum').textContent = list.length;
    $('#repSub').textContent = list.length ? '이 브라우저에만 저장되어 있습니다. JSON으로 내려받아 회의 자료로 쓸 수 있어요.' : '아직 남긴 제보가 없습니다.';
    var el = $('#repList');
    if (!list.length) {
      el.innerHTML = '<div class="rep-empty"><b>첫 제보를 기다리고 있어요</b><p>지도에 없는 단골 가게·단체를 알려 주세요.</p></div>';
      return;
    }
    el.innerHTML = list.slice().reverse().map(function (r) {
      var c = CAT[r.cat] || { label: r.cat || '기타' };
      return '<div class="rep" data-rid="' + esc(r.id) + '">' +
        '<div class="rep-top"><span class="rep-kind">' + esc(c.label) + '</span>' +
        '<span class="where">' + esc(r.dong || '') + '</span></div>' +
        '<h4>' + esc(r.name) + (r.opened_at ? ' <span class="tag age">' + esc(r.opened_at) + ' 개업</span>' : '') + '</h4>' +
        (r.address ? '<p class="muted" style="font-size:12.5px">' + esc(r.address) + '</p>' : '') +
        (r.phone ? '<p style="font-size:12.5px"><a href="tel:' + esc(r.phone.replace(/[^0-9+]/g, '')) + '">' + esc(r.phone) + '</a></p>' : '') +
        ((r.features || []).filter(function (f) { return f !== '동 대표좌표'; }).length ? '<div class="tags" style="margin-top:5px">' + r.features.filter(function (f) { return f !== '동 대표좌표'; }).map(function (f) { return '<span class="tag">' + esc(f) + '</span>'; }).join('') + '</div>' : '') +
        '<p>' + esc(r.text) + '</p>' +
        '<div class="rep-meta"><span>' + esc(r.when) + '</span><button class="rep-del" type="button" data-del="' + esc(r.id) + '">삭제</button></div>' +
        '</div>';
    }).join('');
  }

  /* ---------------------------------------------------------------- 온가게: 소식·투표·의견 */
  var NKEY = 'issuljido.ongage.news.v1';
  var SKEY = 'issuljido.ongage.survey.v1';
  var NEWS_KINDS = ['오늘 마감·품절', '휴무 안내', '새 상품·메뉴', '행사·모집'];

  function lsGet(k, dflt) {
    try { return JSON.parse(localStorage.getItem(k) || 'null') || dflt; } catch (e) { return dflt; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }
  function nowText() {
    var d = new Date();
    var z = function (n) { return n < 10 ? '0' + n : '' + n; };
    return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes());
  }

  /* 저장 결과를 한 줄로 — 시트로 갔는지, 이 브라우저에만 남았는지. */
  function savedNote(r) {
    if (r && r.mode === 'sheet' && r.ok) return ' 구글시트에도 저장했습니다.';
    if (r && r.mode === 'local') return ' 이 브라우저에만 저장했습니다.';
    return ' 이 브라우저에 저장했고 시트로는 아직 못 보냈습니다(연결되면 다시 보냅니다).';
  }

  function getNews() { return lsGet(NKEY, []); }
  function renderNews() {
    var el = $('#ogNews');
    if (!el) return;
    var items = getNews().filter(function (n) { return n.kind !== '가게 이야기'; }).slice().reverse();
    var ex =
      '<div class="ncard is-ex"><p class="nh"><span class="nk k0">오늘 마감·품절</span><span class="nd">예시</span></p>' +
      '<p class="nw">○○반찬 협동조합 <span class="ex-badge">예시</span></p><p>오늘 반찬은 모두 나갔습니다. 내일 오전 10시에 새 반찬으로 다시 만나요.</p></div>' +
      '<div class="ncard is-ex"><p class="nh"><span class="nk k1">휴무 안내</span><span class="nd">예시</span></p>' +
      '<p class="nw">□□베이커리 <span class="ex-badge">예시</span></p><p>이번 주 일요일은 가족과 함께 쉽니다. 월요일 아침 8시에 갓 구운 빵으로 뵙겠습니다.</p></div>' +
      '<div class="ncard is-ex"><p class="nh"><span class="nk k2">새 상품·메뉴</span><span class="nd">예시</span></p>' +
      '<p class="nw">△△공방 협동조합 <span class="ex-badge">예시</span></p><p>고친 의자를 새로 들였습니다. 토요일 수리 교실도 함께 열어요.</p></div>';
    if (!items.length) {
      el.innerHTML = ex + '<p class="mini-hint">아직 올라온 소식이 없습니다. 위 예시처럼 담당자·이웃이 남긴 소식이 여기에 최신순으로 보입니다.</p>';
      $('#ogNewsCnt').textContent = '0건';
      return;
    }
    el.innerHTML = items.map(function (n) {
      var ki = NEWS_KINDS.indexOf(n.kind);
      return '<div class="ncard"><p class="nh"><span class="nk k' + (ki < 0 ? 4 : ki) + '">' + esc(n.kind || '소식') + '</span>' +
        '<span class="nd">' + esc(n.when || '') + '</span></p>' +
        '<p class="nw">' + esc(n.name) + '</p><p>' + esc(n.text) + '</p>' +
        '<p class="mini-hint" style="margin-top:4px">이 브라우저에만 저장된 소식입니다. <button type="button" class="rep-del" data-ognews-del="' + esc(n.id) + '">삭제</button></p>' +
        '</div>';
    }).join('') + ex;
    $('#ogNewsCnt').textContent = items.length + '건';
    renderStoryCounts();
  }

  function renderAskStatus() {
    var sv = lsGet(SKEY, null);
    var sc = $('#askSurveyChip'), num = $('#tabAskNum');
    if (sc) { sc.textContent = sv ? '📝 의견 보냈음' : '📝 의견 전'; sc.classList.toggle('on', !!sv); }
    if (num) num.textContent = String(sv ? 1 : 0);
  }

  function renderSurvey() {
    var sv = OG.survey || {};
    var voted = lsGet(SKEY, null);
    $$('#ogSurvey .opts[data-m]').forEach(function (o) {
      var k = o.dataset.m;
      var opts = sv[k] || [];
      o.innerHTML = opts.map(function (t, i) {
        var id = 'og-' + k + '-' + i;
        return '<label class="opt" for="' + id + '"><input type="checkbox" name="' + k + '" value="' + esc(t) + '" id="' + id + '"' +
          (voted && voted[k] && voted[k].indexOf(t) >= 0 ? ' checked' : '') + '><span>' + esc(t) + '</span></label>';
      }).join('');
    });
    var seg = $('#ogSurvey .seg[data-q="pass"]');
    if (seg) {
      var opts2 = sv.pass || [];
      seg.innerHTML = opts2.map(function (t, i) {
        var id = 'og-pass-' + i;
        return '<label for="' + id + '"><input type="radio" name="pass" value="' + esc(t) + '" id="' + id + '"' +
          (voted && voted.pass === t ? ' checked' : '') + '><span>' + esc(t) + '</span></label>';
      }).join('');
    }
    if (voted) {
      $('#ogSurvey').hidden = true;
      var done = $('#ogDone');
      done.hidden = false;
      $('#ogDoneMsg').textContent = (function () {
        var st = STORE.status();
        if (st.mode !== 'remote') return '이 브라우저에 의견을 저장했습니다. 더 쓰기 좋게 고치는 데 쓰겠습니다.';
        if (st.state === 'fail' || st.pending) return '이 브라우저에 저장했고, 구글시트로는 아직 못 보냈습니다. 연결되면 자동으로 다시 보냅니다.';
        return '의견을 구글시트로 보냈습니다. 더 쓰기 좋게 고치는 데 쓰겠습니다.';
      })();
      $('#ogSum').textContent = [
        voted.good && voted.good.length ? '쓸모 있었던 것: ' + voted.good.join(', ') : '',
        voted.want && voted.want.length ? '더 있었으면 하는 것: ' + voted.want.join(', ') : '',
        voted.pass ? '온가게 패스: ' + voted.pass : '',
        voted.wish ? '고칠 점: ' + voted.wish : '',
        voted.drawTel ? '기프티콘 선착순 연락처: ' + voted.drawTel : ''
      ].filter(Boolean).join(' · ');
    }
    renderAskStatus();
  }

  /* 온가게 의견 → 시트 한 줄(payload) — 시트의 “시민설문” 탭에 들어간다.
     answer 를 “문항: 답” 글로 만들어 기프티콘 선착순 연락처까지 빠짐없이 남긴다.
     (시트 앱스스크립트의 survey 규격은 question_id·answer·respondent_id·comment 만 받는다.) */
  function surveySheetPayload(rec) {
    var lines = ['🌿 있을지도 · 온가게 의견', ''];  /* 시각은 시트 ts 열에 따로 남는다 */
    lines.push('· 1. 쓸모 있었던 것: ' + ((rec.good || []).join(', ') || '(미응답)'));
    lines.push('· 2. 더 있었으면 하는 것: ' + ((rec.want || []).join(', ') || '(미응답)'));
    lines.push('· 3. 온가게 패스 의향: ' + (rec.pass || '(미응답)'));
    if (rec.passWant && rec.passWant.length) lines.push('· 3-1. 끌리는 패스 혜택: ' + rec.passWant.join(', '));
    if (rec.wish) lines.push('· 4. 고쳤으면 하는 점: ' + rec.wish);
    if (rec.drawTel) lines.push('· 5. 기프티콘 선착순 연락처: ' + rec.drawTel);
    return {
      question_id: '온가게설문',
      respondent_id: guestId(),
      answer: lines.join('\n'),
      comment: rec.wish || ''
    };
  }

  function ogStats() {
    var el = $('#ogStats');
    if (!el) return;
    var withStory = SE_PLACES.filter(function (p) { return p.og && p.og.story; }).length;
    var verified = SE_PLACES.filter(function (p) { return !(p.og && p.og.approx); }).length;
    var onAll = STATE.mode === 'ongage' && !STATE.ogGroup && !STATE.ogDong && !STATE.ogQ && !STATE.ogStory && !STATE.ogVerified;
    el.innerHTML =
      '<button class="og-stat" type="button" data-kpi="og" aria-pressed="' + onAll + '" title="온가게 전체 보기"><b>' + fmt(SE_PLACES.length) + '</b><span>온가게</span></button>' +
      '<button class="og-stat" type="button" data-kpi="story" aria-pressed="' + (STATE.mode === 'ongage' && STATE.ogStory) + '" title="이야기가 올라온 온가게만 보기"><b>' + fmt(withStory) + '</b><span>올라온 이야기</span></button>' +
      '<button class="og-stat" type="button" data-kpi="verified" aria-pressed="' + (STATE.mode === 'ongage' && STATE.ogVerified) + '" title="위치가 확인된 온가게만 보기"><b>' + fmt(verified) + '</b><span>위치 확인</span></button>';
  }

  /* 온가게 생활 분야(업종)별 숫자 박스 — 누르면 바로 그 분야로 걸러 봅니다. */
  function ogFieldStats() {
    var el = $('#ogFieldStats');
    if (!el) return;
    el.innerHTML = GROUPS.map(function (g) {
      var on = STATE.mode === 'ongage' && STATE.ogGroup === g;
      return '<button class="og-field" type="button" data-kpi-group="' + esc(g) + '" aria-pressed="' + on + '" title="' + esc(g) + ' 온가게만 보기">' +
        '<span class="og-field-heart" aria-hidden="true">' + heartSVG(groupColor(g), 22, OG_SYMBOLS[g] || OG_SYMBOLS['그 밖에'], 2.6) + '</span>' +
        '<span class="og-field-t"><b>' + fmt(ogGroupCount(g)) + '</b><i>' + esc(g) + '</i></span></button>';
    }).join('');
  }

  function renderDash() { hero(); ogStats(); ogFieldStats(); }

  /* 이야기·소식 탭 배지 — 올라온 이야기 + 담당자가 남긴 소식 수 */
  function renderStoryCounts() {
    var el = $('#tabStoryNum');
    if (!el) return;
    var stories = SE_PLACES.filter(function (p) { return p.og && p.og.story; }).length;
    var own = getNews().filter(function (n) { return n.kind === '가게 이야기'; }).length;
    var news = getNews().filter(function (n) { return n.kind !== '가게 이야기'; }).length;
    el.textContent = String(stories + own + news);
  }

  function renderStories() {
    var el = $('#ogStories');
    if (!el) return;
    var story = SE_PLACES.filter(function (p) { return p.og && p.og.story; });
    var own = getNews().filter(function (n) { return n.kind === '가게 이야기'; });
    /* 예시 카드는 위 카드 슬라이더(#ogStoryGuide)가 맡는다 — 여기에는 실제로 올라온 이야기만. */
    var html = '';
    if (story.length || own.length) {
      html += '<p class="mini-hint" style="margin:0 0 7px">지도에 올라온 <b>실제 온가게 이야기</b>입니다. 가게를 누르면 자세히 볼 수 있어요.</p>';
    }
    html += story.slice(0, window.__ogStoryShown || 10).map(function (p) {
      return '<button type="button" class="qcard" data-id="' + esc(p.id) + '">' +
        '<span class="qt">“' + esc(p.og.story) + '”</span>' +
        '<span class="qn">' + esc(p.name) + ' · ' + esc(pGroups(p)[0]) + '</span></button>';
    }).join('');
    html += own.slice().reverse().map(function (n) {
      return '<div class="scard">' +
        '<p class="meta">' + esc(n.name) + '<span class="ex-badge" style="background:#E3F1EA;border-color:#C9E2D5;color:#0F6B43">내가 보냄</span></p>' +
        (n.start ? '<div class="qa" style="margin-top:5px"><p class="k">이 일을 시작한 계기</p><p>' + esc(n.start) + '</p>' +
          (n.value ? '<p class="k">이루고 싶은 가치</p><p>' + esc(n.value) + '</p>' : '') +
          (n.word ? '<p class="k">주민에게 전하는 한마디</p><p>' + esc(n.word) + '</p>' : '') + '</div>' : '<p>' + esc(n.text || '') + '</p>') +
        '<p class="mini-hint">확인하면 이 지도에 실립니다. 지금은 이 브라우저에만 저장되었습니다.</p></div>';
    }).join('');
    if (story.length > (window.__ogStoryShown || 10)) html += '<div style="text-align:center;margin-top:10px"><button class="btn btn-ghost btn-sm" type="button" id="ogStoryMore">10개 더 보기 (' + (window.__ogStoryShown || 10) + ' / ' + story.length + ')</button></div>';
    if (!story.length && !own.length) html += '<p class="mini-hint">아직 담당자가 올린 이야기가 없습니다. 첫 이야기의 주인공이 되어 주세요.</p>';
    el.innerHTML = html;
    var moreBtn = document.getElementById('ogStoryMore'); if (moreBtn) moreBtn.addEventListener('click', function () { window.__ogStoryShown = (window.__ogStoryShown || 10) + 10; renderStories(); });
    $('#ogStoryCnt').textContent = (story.length + own.length) + '건';
    renderStoryCounts();
  }

  /* ---------------------------------------------------------------- 마이페이지 */
  var ALLKEYS = {
    my: MYKEY, favs: FAVKEY, recent: RECKEY, pins: PINKEY, react: REACTKEY,
    reports: RKEY, news: NKEY, survey: SKEY,
    ownerpass: OPKEY, passuse: PSUKEY, signs: SIGNKEY, ownerplace: OWSELKEY, mymode: MYMODEKEY
  };
  var FAVSEL = {};
  var MYMODE = lsGet(MYMODEKEY, 'cust') === 'owner' ? 'owner' : 'cust';

  function favItem(p) {
    if (!p) return '';
    var used = passUsed(p.id);
    return '<div class="my-item' + (FAVSEL[p.id] ? ' sel' : '') + '">' +
      '<label class="pick-box"><input type="checkbox" data-sel-fav="' + esc(p.id) + '"' + (FAVSEL[p.id] ? ' checked' : '') +
      ' aria-label="' + esc(p.name) + ' 선택"></label>' +
      '<b>' + esc(p.name) + '</b><span class="w">' + esc(p.dong || '동 미확인') + '</span><span class="sp"></span>' +
      '<button type="button" class="pass-btn' + (used ? ' on' : '') + '" data-pass-toggle="' + esc(p.id) + '" aria-pressed="' + used + '" title="온가게 패스 연결(사용/방문 체크)">패스</button>' +
      '<button class="open" type="button" data-open="' + esc(p.id) + '">보기</button>' +
      '<button type="button" data-unfav="' + esc(p.id) + '" aria-label="찜 해제">✕</button></div>';
  }

  function myItem(p, recentMode) {
    if (!p) return '';
    if (!recentMode) return favItem(p);
    return '<div class="my-item"><b>' + esc(p.name) + '</b><span class="w">' + esc(p.dong || '동 미확인') + '</span>' +
      '<span class="sp"></span><button class="open" type="button" data-open="' + esc(p.id) + '">보기</button></div>';
  }

  /* ---------- 가게주인: 찜한 사람(서버 기록 또는 예시) · 온가게 패스 설정 ---------- */
  var OWNER_NICKS = ['하늘바람', '철산주민', '소하동이웃', '초록손', '단골아줌마', '퇴근길', '광명아이', '마을기획', '옆집사는형'];
  var OWNER_MEMOS = ['첫 방문 10% 할인 받았어요', '아이랑 같이 갔어요. 친절했어요.', '도시락이 정말 맛있습니다', '패스로 무료 체험했어요', '매주 금요일에 들러요', '반찬이 집밥 같아요', '수리 교실 신청했어요'];

  function demoFavs(pid) {
    var h = 2166136261;
    var s = String(pid || '');
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = (h * 16777619) >>> 0; }
    var n = 3 + (h % 6);
    var out = [];
    for (var k = 0; k < n; k++) {
      out.push({ nick: OWNER_NICKS[(h + k * 3) % OWNER_NICKS.length],
        memo: OWNER_MEMOS[(h + k * 5) % OWNER_MEMOS.length], demo: true,
        when: '2026-12-' + (1 + (h + k * 2) % 10) });
    }
    return out;
  }

  function ownerFavorites(pid) {
    var sync = lsGet('issuljido.favsync.v1', []);
    var rows = (Array.isArray(sync) ? sync : []).filter(function (r) { return r && r.placeId === pid && r.action !== 'remove'; });
    if (rows.length) return { source: 'sheet', rows: rows, total: rows.length };
    var mine = isFav(pid) ? [{ nick: '나(이 브라우저)', memo: '이 브라우저에서 찜했습니다', demo: false, when: '' }] : [];
    var demo = demoFavs(pid);
    return { source: 'demo', rows: mine.concat(demo), total: mine.length + demo.length };
  }

  function ownerSelId() { return String(lsGet(OWSELKEY, '') || ''); }

  function renderOwner() {
    var sel = $('#ownerPlace');
    if (!sel) return;
    var cur = ownerSelId();
    var curP = findPlace(cur);
    if (cur && (!curP || curP.category !== 'se')) { cur = ''; lsSet(OWSELKEY, ''); curP = null; }
    sel.innerHTML = '<option value="">가게를 골라 주세요</option>' +
      SE_PLACES.slice().sort(function (a, b) { return a.name.localeCompare(b.name, 'ko'); }).map(function (p) {
        return '<option value="' + esc(p.id) + '"' + (cur === p.id ? ' selected' : '') + '>' + esc(p.name) + ' · ' + esc(p.dong || '동 미확인') + '</option>';
      }).join('');

    var head = $('#ownerFavHead'), list = $('#ownerFavList'), src = $('#ownerFavSrc'), note = $('#ownerFavNote');
    if (!curP) {
      $('#ownerFavCnt').textContent = '0';
      head.textContent = '가게를 고르면 찜한 사람이 보입니다.';
      list.innerHTML = '';
      src.textContent = '';
      $('#ownerPassOn').checked = false;
      $('#ownerPassBenefit').value = '';
      $('#ownerPassTxt').textContent = '제공 안 함';
      var h0 = $('#ownerPickedHint');
      if (h0) h0.textContent = '가게를 고르면 이 브라우저에 기억합니다.';
      return;
    }
    var fav = ownerFavorites(curP.id);
    $('#ownerFavCnt').textContent = fav.total;
    head.innerHTML = '찜 <b>' + fmt(fav.total) + '</b>명' + (fav.source === 'demo' ? ' <span class="ex">예시</span>' : '');
    src.textContent = fav.source === 'sheet' ? '서버 기록' : '예시 데이터';
    list.innerHTML = fav.rows.length ? fav.rows.map(function (r) {
      return '<div class="owner-fav"><span class="nick">' + esc(r.nick || '이웃') + '</span>' +
        '<span class="memo">' + esc(r.memo || '찜했습니다') + '</span>' +
        (r.demo ? '<span class="ex">예시</span>' : '') + '</div>';
    }).join('') : '<div class="my-empty">아직 찜한 사람이 없습니다.</div>';
    if (note) note.innerHTML = '고객이 ♥를 누른 기록을 모아 보여 줍니다. ' +
      (fav.source === 'sheet' ? '지금은 <b>서버(시트)</b> 기록으로 보입니다.' : '시트(서버)를 연결하기 전에는 <b>예시</b>로 채워집니다.');

    var rec = getOwnerPass()[curP.id] || {};
    var hint = $('#ownerPickedHint');
    if (hint) hint.textContent = curP.name + ' · ' + (curP.address || curP.dong || '주소 미확인');
    $('#ownerPassOn').checked = !!rec.on;
    $('#ownerPassBenefit').value = rec.benefit || '';
    $('#ownerPassTxt').textContent = rec.on ? '제공 중' : '제공 안 함';
    var msg = $('#ownerPassMsg');
    if (msg && rec.on) { msg.hidden = false; msg.textContent = '지금 상세 카드에 “' + rec.benefit + '”이(가) 보입니다.'; }
    else if (msg) { msg.hidden = true; }
  }

  function setMyMode(m) {
    MYMODE = m === 'owner' ? 'owner' : 'cust';
    lsSet(MYMODEKEY, MYMODE);
    customerTouch();
    $$('#myModeSeg button').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.dataset.myMode === MYMODE));
    });
    var card = $('#ownerCard');
    if (card) card.hidden = MYMODE !== 'owner';
    if (MYMODE === 'owner') renderOwner();
  }

  function saveOwnerPass() {
    var p = findPlace(ownerSelId());
    if (!p) { toast('먼저 내 가게를 골라 주세요.'); try { $('#ownerPlace').focus(); } catch (e) {} return; }
    var on = $('#ownerPassOn').checked;
    var benefit = $('#ownerPassBenefit').value.trim().slice(0, 120);
    if (on && !benefit) { toast('패스 혜택 내용을 적어 주세요. 예: 첫 방문 10% 할인'); try { $('#ownerPassBenefit').focus(); } catch (e) {} return; }
    var all = getOwnerPass();
    var rec = { placeId: p.id, name: p.name, on: on, benefit: benefit, updated: nowText() };
    if (on) all[p.id] = rec; else delete all[p.id];
    lsSet(OPKEY, all);
    STORE.save('owner_pass', rec)
      .then(function (r) { toast((on ? '온가게 패스를 켰습니다. 가게 상세 카드에 혜택이 보입니다.' : '온가게 패스 제공을 껐습니다.') + savedNote(r)); });
    renderOwner();
    renderList();
  }

  /* ---------- 안내판·QR 신청 ---------- */
  function getSigns() { var v = lsGet(SIGNKEY, []); return Array.isArray(v) ? v : []; }
  function renderSignList() {
    var el = $('#signList');
    var n = getSigns().length;
    if ($('#signCnt')) $('#signCnt').textContent = String(n);
    if (!el) return;
    el.innerHTML = n ? getSigns().slice().reverse().map(function (s) {
      return '<div class="sign-item"><div><b>' + esc(s.name) + '</b> · ' + esc(s.tel) +
        '<div class="kinds">' + (s.kinds || []).map(function (k) { return '<span class="k">' + esc(k) + '</span>'; }).join('') + '</div>' +
        (s.note ? '<div class="muted" style="margin-top:2px">' + esc(s.note) + '</div>' : '') + '</div>' +
        '<span class="when">' + esc(s.when || '') + '</span></div>';
    }).join('') : '<p class="mini-hint">아직 신청 내역이 없습니다. 사장님이라면 위 버튼으로 신청해 주세요.</p>';
  }
  function openSign(name) {
    var el = $('#signModal');
    if (!el) return;
    if (name) $('#signName').value = name;
    $('#signMsg').hidden = true;
    el.hidden = false;
    document.body.style.overflow = 'hidden';
    setTimeout(function () { try { $('#signName').focus(); } catch (e) {} }, 80);
  }
  function openGift() {
    var el = $('#giftModal');
    if (!el) return;
    el.hidden = false;
    document.body.style.overflow = 'hidden';
    setTimeout(function () { try { $('#giftClose').focus(); } catch (e) {} }, 60);
  }
  function closeGift() {
    var el = $('#giftModal');
    if (!el) return;
    el.hidden = true;
    document.body.style.overflow = '';
  }

  function closeSign() {
    var el = $('#signModal');
    if (!el) return;
    el.hidden = true;
    document.body.style.overflow = '';
  }

  function myActs() {
    var a = [];
    getNews().forEach(function (n) {
      a.push(['📣', '<b>온가게 소식</b> · ' + esc(n.name) + ' — ' + esc(String(n.text || '').slice(0, 44)), n.when]);
    });
    getReports().forEach(function (r) {
      a.push(['✏️', '<b>정보 제보</b> · ' + esc(r.name) + ' (' + esc(r.dong || '동 미확인') + ')', r.when]);
    });
    getSigns().forEach(function (s) {
      a.push(['🏷️', '<b>안내판·QR 신청</b> · ' + esc(s.name) + ' (' + esc((s.kinds || []).join(', ')) + ')', s.when]);
    });
    var s = lsGet(SKEY, null);
    if (s) {
      var bits = [];
      if (s.good && s.good.length) bits.push('쓸모 ' + s.good.length + '개');
      if (s.pass) bits.push('패스 ' + s.pass);
      if (s.wish) bits.push('“' + String(s.wish).slice(0, 26) + '”');
      a.push(['📝', '<b>시민 의견</b>' + (bits.length ? ' · ' + esc(bits.join(' · ')) : ''), s.when]);
    }
    a.sort(function (x, y) { return String(y[2] || '').localeCompare(String(x[2] || '')); });
    return a;
  }

  function renderFavTools() {
    var favs = getFavs();
    var selN = favs.filter(function (id) { return !!FAVSEL[id]; }).length;
    var del = $('#favDelSel');
    if (del) { del.disabled = !selN; del.textContent = selN ? '선택 삭제 (' + selN + ')' : '선택 삭제'; }
    var allSel = $('#favSelAll');
    if (allSel) { allSel.checked = favs.length > 0 && selN === favs.length; allSel.disabled = !favs.length; }
    if ($('#myFavCnt')) $('#myFavCnt').textContent = favs.length;
  }

  function renderMy() {
    if (!$('#myBanner')) return;
    var ints = MY.dongs.length + MY.cats.length + MY.groups.length;
    $('#myIntCnt').textContent = ints;
    $('#myBanner').innerHTML = mineConfigured()
      ? '❤️ <b>' + esc(mineSummaryText()) + '</b> — 찜한 가게는 목록 맨 앞에 모아 드립니다.'
      : '관심 동네와 분야를 고르면 지도와 목록이 나에게 맞춰집니다.';

    $('#myDongs').innerHTML = DONG_NAMES.filter(function (d) { return d !== '미분류'; }).map(function (d) {
      var n = SE_PLACES.filter(function (p) { return p.dong === d; }).length;
      return '<button class="my-chip" type="button" data-mydong="' + esc(d) + '" aria-pressed="' + (MY.dongs.indexOf(d) >= 0) + '">' +
        esc(d) + ' <span class="n">' + n + '</span></button>';
    }).join('');
    $('#myCats').innerHTML = CATS.map(function (c) {
      return '<button class="my-chip" type="button" data-mycat="' + c.key + '" aria-pressed="' + (MY.cats.indexOf(c.key) >= 0) + '">' +
        c.icon + ' ' + c.label + ' <span class="n">' + fmt(catCount(c.key)) + '</span></button>';
    }).join('');
    $('#myGroups').innerHTML = GROUPS.map(function (g) {
      return '<button class="my-chip og" type="button" data-mygroup="' + esc(g) + '" aria-pressed="' + (MY.groups.indexOf(g) >= 0) + '">' +
        esc(g) + ' <span class="n">' + fmt(ogGroupCount(g)) + '</span></button>';
    }).join('');

    var favs = getFavs();
    var selN = favs.filter(function (id) { return !!FAVSEL[id]; }).length;
    $('#myFavCnt').textContent = favs.length;
    $('#myFavs').innerHTML = favs.length
      ? favs.map(function (id) { return favItem(findPlace(id)); }).join('')
      : '<div class="my-empty">아직 찜한 가게가 없습니다. 가게 카드·상세의 ♥를 눌러 보세요.</div>';
    var del = $('#favDelSel');
    if (del) { del.disabled = !selN; del.textContent = selN ? '선택 삭제 (' + selN + ')' : '선택 삭제'; }
    var allSel = $('#favSelAll');
    if (allSel) { allSel.checked = favs.length > 0 && selN === favs.length; allSel.disabled = !favs.length; }
    if ($('#myPassCnt')) $('#myPassCnt').textContent = '🎟️ 패스 ' + fmt(Object.keys(getPassUse()).length) + '곳';
    renderOwner();
    setSyncBadge();

    var rec = getRecent();
    $('#myRecentCnt').textContent = rec.length;
    $('#myRecents').innerHTML = rec.length
      ? rec.map(function (id) { return myItem(findPlace(id), true); }).join('')
      : '<div class="my-empty">최근에 본 가게가 없습니다.</div>';

    var pins = getPins(), pl = [];
    pins.cat.forEach(function (k) { if (CAT[k]) pl.push([k, CAT[k].label, 'cat']); });
    pins.og.forEach(function (g) { pl.push([g, g, 'og']); });
    $('#myPinCnt').textContent = pl.length;
    $('#myPins').innerHTML = pl.length ? pl.map(function (x) {
      return '<span class="my-pin">📌 ' + esc(x[1]) + '<button type="button" data-unpin-kind="' + x[2] + '" data-unpin="' + esc(x[0]) + '" aria-label="고정 해제">✕</button></span>';
    }).join('') : '<span class="my-empty" style="flex:1">고정한 카테고리가 없습니다. 칩 옆 📌를 눌러 보세요.</span>';

    var acts = myActs();
    $('#myActCnt').textContent = acts.length;
    $('#myActs').innerHTML = acts.length ? acts.map(function (x) {
      return '<div class="my-act"><span class="ic">' + x[0] + '</span><span>' + x[1] + '</span><span class="when">' + esc(x[2] || '') + '</span></div>';
    }).join('') : '<div class="my-empty">아직 남긴 기록이 없습니다. 온가게 소식·제보·투표·의견이 여기에 모입니다.</div>';
  }

  function renderMyIfOpen() {
    var el = $('#panel-my');
    if (el && !el.hidden) renderMy();
  }

  function syncMineBtns() {
    ['#mineBtn', '#mineBtnOg'].forEach(function (s) {
      var b = $(s);
      if (b) b.setAttribute('aria-pressed', String(STATE.mine));
    });
  }

  function toggleMine() {
    if (!STATE.mine && !mineConfigured()) {
      toast('마이페이지에서 관심 동네·분야를 먼저 골라 주세요.');
      switchTab('my');
      return;
    }
    STATE.mine = !STATE.mine;
    syncMineBtns();
    apply({});
    toast(STATE.mine ? '내 맞춤 추천을 켰습니다. 관심 조건에 맞는 곳만 보입니다.' : '내 맞춤 추천을 껐습니다.');
  }

  function syncDutyBtn() {
    var b = $('#dutyBtn');
    if (b) b.setAttribute('aria-pressed', String(STATE.duty));
  }
  function toggleDuty() {
    STATE.duty = !STATE.duty;
    if (STATE.duty) { STATE.cat = 'health'; STATE.sub = '약국'; }
    syncDutyBtn();
    apply({});
    toast(STATE.duty ? '주말·야간 당번약국 11곳만 보여 드립니다. 방문 전 전화로 확인해 주세요.' : '당번약국만 보기를 껐습니다.');
  }

  function myExportData() {
    var d = { app: 'issuljido', version: 2, exported: nowText() };
    Object.keys(ALLKEYS).forEach(function (k) {
      var v = null;
      try { v = localStorage.getItem(ALLKEYS[k]); } catch (e) {}
      if (v == null) return;
      try { d[k] = JSON.parse(v); } catch (e) { d[k] = v; }
    });
    return d;
  }

  /* ---------------------------------------------------------------- 탭·이벤트 */
  function switchTab(name) {
    if (name === 'ongage') STATE.mode = 'ongage';
    else if (name === 'map') STATE.mode = 'all';
    $$('.tab').forEach(function (t) {
      var on = t.dataset.tab === name;
      t.setAttribute('aria-selected', String(on));
      t.classList.toggle('is-on', on);
    });
    var sepBtn = $('#storySepBtn');
    if (sepBtn) { sepBtn.classList.toggle('is-on', name === 'stories'); sepBtn.setAttribute('aria-pressed', String(name === 'stories')); }
    var ogMode = STATE.mode === 'ongage';
    var inMap = name === 'ongage' || name === 'map';
    document.body.dataset.tab = name;
    $('#panel-map').hidden = !inMap;
    $('#panel-report').hidden = name !== 'report';
    $('#panel-my').hidden = name !== 'my';
    $('#panel-ask').hidden = name !== 'ask';
    $('#panel-stories').hidden = name !== 'stories';
    $('#tbAll').hidden = !inMap || ogMode;
    $('#tbOg').hidden = !inMap || !ogMode;
    $('#ogSections').hidden = !inMap || !ogMode;
    $('#panel-map').classList.toggle('is-og', ogMode);
    $('#mapTitle').textContent = ogMode ? '온가게 지도 · 광명' : '광명시 생활지도';
    $('#mapNote').innerHTML = ogMode
      ? '온가게(사경단체)를 <b>대분류 아이콘</b>과 <b>생활 분야 색</b>으로 표시합니다. <b>주소가 확인되지 않은 곳</b>은 동 대표 좌표로 표시되니, 방문 전에 전화로 확인해 주세요.'
      : '기본 지도는 <b>온가게(하트)</b>와 <b>건강·돌봄·집수리</b> 같은 공익·필수 거점을 함께 보여 줍니다. <b>🏪 생활가게</b>와 <b>💳 광명사랑화폐 가맹점</b>은 위의 옵션 칩을 켜면 더해집니다. 당번약국·응급실처럼 확인되는 대로 채울 거점은 자료가 들어오는 대로 싣습니다. 카카오맵 키에 이 도메인이 등록되지 않았거나 오프라인이면 <b>기본 도로 지도(OpenStreetMap)</b>, 그마저 안 되면 <b>동별 지도</b>로 자동 전환됩니다.';
    if (name === 'report') { try { $('#rName').focus(); } catch (e) {} }
    else if (name === 'my') {
      renderMy();
    }
    else if (name === 'ask') {
      renderSurvey(); renderSignList(); renderAskStatus();
    }
    else if (name === 'stories') {
      renderStories(); renderNews(); renderStoryCounts();
    }
    else if (name === 'ongage') {
      STATE.ogPage = 1;
      renderOgChips(); renderStories(); renderNews(); renderSurvey();
      legend();
      apply({});
    } else {
      legend();
      apply({});
      if (MAP.mode === 'leaf' && MAP.leaf) { try { MAP.leaf.invalidateSize(); } catch (e) {} }
    }
    if (inMap) ensureMapFit();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function prefillReport(p) {
    $('#rName').value = p.name || '';
    $('#rAddr').value = p.address || '';
    $('#rPhone').value = p.phone || '';
    $('#rOpened').value = p.opened_at || '';
    $('#rCat').value = p.category || 'shop';
    $('#rDong').value = p.dong || '';
    $('#rFeat').value = (p.features || []).join(', ');
    switchTab('report');
    setTimeout(function () { $('#rText').focus(); }, 260);
  }

  var toastTimer = null;
  function toast(msg) {
    $('#toastTxt').textContent = msg;
    $('#toast').classList.add('on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { $('#toast').classList.remove('on'); }, 3200);
  }

  /* 기프티콘 받으실 전화번호 — 비어 있으면 통과(기프티콘 미신청),
     적었으면 숫자 9~11자리(하이픈·공백·팔호 허용)만 통과시킨다. 저장 규격(drawTel/tel)은 그대로. */
  function telOk(v) {
    var s = String(v || '').trim();
    if (!s) return true;
    if (!/^[0-9()+\-\s]+$/.test(s)) return false;
    var d = s.replace(/[^0-9]/g, '');
    return d.length >= 9 && d.length <= 11;
  }
  function telFieldCheck(sel) {
    var el = $(sel);
    if (!el) return true;
    var ok = telOk(el.value);
    var f = el.closest ? el.closest('.field') : null;
    if (f) f.classList.toggle('invalid', !ok);
    return ok;
  }
  function telFieldClear(sel) {
    var el = $(sel);
    if (!el) return;
    var f = el.closest ? el.closest('.field') : null;
    if (f) f.classList.remove('invalid');
  }

  function apply(patch) {
    Object.keys(patch).forEach(function (k) { STATE[k] = patch[k]; });
    syncMineBtns();
    syncGmoneyBtns();
    syncShopsBtns();
    if (STATE.mode === 'ongage') {
      STATE.ogPage = 1;
      renderOgChips();
      renderDongSelect();
    } else {
      STATE.page = 1;
      renderChips(); renderSubSelect(); renderDongSelect();
    }
    renderDash();
    renderList();
    setListTab('stories');
    updateMarkers();
    if (MAP.mode === 'kakao' || MAP.mode === 'leaf') fitAll();
    else renderDongMap();
  }

  /* 대시보드 숫자 박스 → 바로 그 구분으로 걸러 보기 */
  function resetAllFilters() {
    ['#q', '#ogQ'].forEach(function (s) { var el = $(s); if (el) el.value = ''; });
    ['#qClear', '#ogQClear'].forEach(function (s) { var el = $(s); if (el) el.classList.remove('on'); });
    var ss = $('#sortSel'); if (ss) ss.value = 'category';
    STATE.q = ''; STATE.ogQ = ''; STATE.cat = 'all'; STATE.dong = ''; STATE.sub = '';
    STATE.ogGroup = ''; STATE.ogDong = ''; STATE.mine = false; STATE.sort = 'category';
    STATE.openOnly = false; STATE.ogStory = false; STATE.ogVerified = false;
    STATE.gmoney = false; STATE.shops = false;
  }

  function scrollToResults() {
    var el = $('#mapLayout');
    if (!el) return;
    setTimeout(function () {
      var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 58;
      window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
    }, 130);
  }

  function kpiClick(kind) {
    if (kind === 'all') {
      resetAllFilters();
      switchTab('map');
      apply({});
    } else if (kind === 'se' || kind === 'og') {
      resetAllFilters();
      switchTab('ongage');
      apply({});
    } else if (kind === 'opened') {
      var v = !STATE.openOnly;
      if (STATE.mode !== 'all') { resetAllFilters(); switchTab('map'); }
      STATE.openOnly = v;
      apply({});
    } else if (kind === 'story') {
      var v2 = !STATE.ogStory;
      if (STATE.mode !== 'ongage') { resetAllFilters(); switchTab('ongage'); }
      STATE.ogStory = v2;
      apply({});
    } else if (kind === 'verified') {
      var v3 = !STATE.ogVerified;
      if (STATE.mode !== 'ongage') { resetAllFilters(); switchTab('ongage'); }
      STATE.ogVerified = v3;
      apply({});
    }
    scrollToResults();
  }

  function kpiGroupClick(g) {
    var next = STATE.ogGroup === g ? '' : g;
    if (STATE.mode !== 'ongage') { resetAllFilters(); switchTab('ongage'); }
    apply({ ogGroup: next });
    scrollToResults();
  }

  function bind() {
    $('#q').addEventListener('input', function (e) {
      STATE.q = e.target.value.trim();
      $('#qClear').classList.toggle('on', !!STATE.q);
      STATE.page = 1;
      renderList(); updateMarkers();
    });
    $('#qClear').addEventListener('click', function () {
      $('#q').value = ''; STATE.q = ''; $('#qClear').classList.remove('on');
      STATE.page = 1; renderList(); updateMarkers(); $('#q').focus();
    });
    $('#ogQ').addEventListener('input', function (e) {
      STATE.ogQ = e.target.value.trim();
      $('#ogQClear').classList.toggle('on', !!STATE.ogQ);
      STATE.ogPage = 1;
      renderList(); updateMarkers();
    });
    $('#ogQClear').addEventListener('click', function () {
      $('#ogQ').value = ''; STATE.ogQ = ''; $('#ogQClear').classList.remove('on');
      STATE.ogPage = 1; renderList(); updateMarkers(); $('#ogQ').focus();
    });
    $('#catChips').addEventListener('click', function (e) {
      var pin = e.target.closest('[data-pin]');
      if (pin) {
        var on = togglePin('cat', pin.dataset.pin);
        renderChips(); renderMyIfOpen();
        toast(on ? '카테고리를 앞쪽에 고정했습니다. 📌' : '카테고리 고정을 풀었습니다.');
        return;
      }
      var b = e.target.closest('.chip'); if (!b) return;
      bump('cat', b.dataset.cat, 2);
      apply({ cat: b.dataset.cat, sub: '' });
    });
    $('#ogChips').addEventListener('click', function (e) {
      var pin = e.target.closest('[data-pin]');
      if (pin) {
        var on = togglePin('og', pin.dataset.pin);
        renderOgChips(); renderMyIfOpen();
        toast(on ? '생활 분야를 앞쪽에 고정했습니다. 📌' : '생활 분야 고정을 풀었습니다.');
        return;
      }
      var b = e.target.closest('.chip'); if (!b) return;
      bump('og', b.dataset.og === 'all' ? '' : b.dataset.og, 2);
      apply({ ogGroup: b.dataset.og === 'all' ? '' : b.dataset.og });
    });
    function setChipSort(v) {
      STATE.chipSort = v === 'count' || v === 'base' ? v : 'react';
      lsSet(CHIPKEY, STATE.chipSort);
      ['#catSortSel', '#ogCatSortSel'].forEach(function (s) { var x = $(s); if (x) x.value = STATE.chipSort; });
      renderChips(); renderOgChips();
    }
    var css = $('#catSortSel'); if (css) css.addEventListener('change', function (e) { setChipSort(e.target.value); });
    var ocss = $('#ogCatSortSel'); if (ocss) ocss.addEventListener('change', function (e) { setChipSort(e.target.value); });
    var mb = $('#mineBtn'); if (mb) mb.addEventListener('click', toggleMine);
    var db = $('#dutyBtn'); if (db) db.addEventListener('click', toggleDuty);
    $$('[data-theme-q]').forEach(function(b){b.addEventListener('click',function(){resetAllFilters();switchTab('map');var q=document.getElementById('q');if(q){q.value=b.dataset.themeQ;q.dispatchEvent(new Event('input',{bubbles:true}));}setTimeout(function(){var pm=document.getElementById('panel-map');if(pm)pm.scrollIntoView({behavior:'smooth',block:'start'});},80);});});
    document.addEventListener('click',function(e){if(e.target.closest('[data-theme-suggest]'))switchTab('report');});
    var hT=document.getElementById('heroToggleBtn'); if(hT)hT.addEventListener('click',function(){var b=document.getElementById('heroBody');var open=b.hidden;b.hidden=!open;hT.textContent=open?'지도 이용 안내 닫기':'지도 이용 안내 열기';hT.setAttribute('aria-expanded',String(open));});
    if(document.cookie.indexOf('issuljido_intro_closed=1')>=0){document.getElementById('introWrap').hidden=true;document.getElementById('introReopen').hidden=false;} var iClose=document.getElementById('introCloseBtn'); if(iClose)iClose.addEventListener('click',function(){document.getElementById('introWrap').hidden=true;document.getElementById('introReopen').hidden=false;document.cookie='issuljido_intro_closed=1; max-age=31536000; path=/; SameSite=Lax';}); var iRe=document.getElementById('introReopenBtn'); if(iRe)iRe.addEventListener('click',function(){document.getElementById('introWrap').hidden=false;document.getElementById('introReopen').hidden=true;document.cookie='issuljido_intro_closed=; max-age=0; path=/; SameSite=Lax';try{localStorage.removeItem('issuljido.unionHidden.v1');}catch(e){}});
    var uClose=document.getElementById('unionCloseBtn'); if(uClose) uClose.addEventListener('click',function(){['.union','.story-banner'].forEach(function(sel){var u=document.querySelector(sel); if(u)u.hidden=true;});});
    var ogClose=document.getElementById('ogCloseBtn'); if(ogClose) ogClose.addEventListener('click',function(){document.getElementById('ogSections').hidden=true;});
    $$('[data-duty-jump]').forEach(function (b) { b.addEventListener('click', function () { resetAllFilters(); switchTab('map'); if (!STATE.duty) toggleDuty(); setTimeout(function(){var pm=document.getElementById('panel-map');if(pm)pm.scrollIntoView({behavior:'smooth',block:'start'});},80); }); });
    var mbo = $('#mineBtnOg'); if (mbo) mbo.addEventListener('click', toggleMine);
    ['#gmoneyBtn', '#gmoneyBtnOg'].forEach(function (s) {
      var b = $(s);
      if (b) b.addEventListener('click', toggleGmoney);
    });
    var shopsBtn = $('#shopsBtn');
    if (shopsBtn) shopsBtn.addEventListener('click', toggleShops);
    var ogGoMap = $('#ogGoMap');
    if (ogGoMap) ogGoMap.addEventListener('click', function () {
      switchTab('map');
      apply({ shops: false });
      syncShopsBtns();
      toast('생활지도에서 온가게와 함께 건강·돌봄·집수리를 봅니다. 🏪 생활가게는 옵션 칩으로 켤 수 있어요.');
    });
    $('#dongSel').addEventListener('change', function (e) { apply({ dong: e.target.value, sub: '' }); });
    $('#ogDongSel').addEventListener('change', function (e) { apply({ ogDong: e.target.value }); });
    $('#subSel').addEventListener('change', function (e) { apply({ sub: e.target.value }); });
    $('#sortSel').addEventListener('change', function (e) { STATE.sort = e.target.value; STATE.page = 1; renderList(); });
    $('#resetBtn').addEventListener('click', function () {
      $('#q').value = ''; $('#qClear').classList.remove('on');
      apply({ cat: 'all', dong: '', sub: '', sort: 'category', q: '', openOnly: false, shops: false, duty: false }); syncDutyBtn();
      $('#sortSel').value = 'category';
    });
    $('#ogResetBtn').addEventListener('click', function () {
      $('#ogQ').value = ''; $('#ogQClear').classList.remove('on');
      apply({ ogGroup: '', ogDong: '', ogQ: '', ogStory: false, ogVerified: false });
    });
    ['#ogStats', '#ogFieldStats'].forEach(function (sel) {
      var el = $(sel);
      if (!el) return;
      el.addEventListener('click', function (e) {
        var b = e.target.closest('[data-kpi],[data-kpi-group]');
        if (!b) return;
        if (b.dataset.kpiGroup != null) kpiGroupClick(b.dataset.kpiGroup);
        else kpiClick(b.dataset.kpi);
      });
    });
    $('#filterTags').addEventListener('click', function (e) {
      var b = e.target.closest('[data-clear]'); if (!b) return;
      var k = b.dataset.clear;
      var patch = {};
      if (k === 'q') { $('#q').value = ''; $('#qClear').classList.remove('on'); }
      if (k === 'ogq') { $('#ogQ').value = ''; $('#ogQClear').classList.remove('on'); }
      if (k === 'cat') patch[k] = 'all';
      else if (k === 'og') patch.ogGroup = '';
      else if (k === 'ogdong') patch.ogDong = '';
      else if (k === 'ogq') patch.ogQ = '';
      else if (k === 'open') patch.openOnly = false;
      else if (k === 'ogstory') patch.ogStory = false;
      else if (k === 'ogverified') patch.ogVerified = false;
      else if (k === 'gmoney') patch.gmoney = false;
      else if (k === 'shops') patch.shops = false;
      else patch[k] = '';
      apply(patch);
    });

    $('#cardList').addEventListener('click', function (e) {
      var fb = e.target.closest('[data-fav]');
      if (fb) {
        e.preventDefault(); e.stopPropagation();
        var on = toggleFav(fb.dataset.fav);
        renderList(); renderMyIfOpen();
        toast(on ? '단골 온가게로 담았습니다. 마이페이지에서 모아 볼 수 있어요.' : '단골에서 뺐습니다.');
        return;
      }
      var a = e.target.closest('a'); if (a) return;
      var card = e.target.closest('.pcard'); if (!card) return;
      openModal(card.dataset.id, true);
    });
    $('#cardList').addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      var card = e.target.closest('.pcard'); if (!card) return;
      e.preventDefault(); openModal(card.dataset.id, true);
    });
    $('#moreBtn').addEventListener('click', function () {
      if (STATE.mode === 'ongage') STATE.ogPage++; else STATE.page++;
      renderList();
    });

    $('#mClose').addEventListener('click', closeModal);
    $('#mClose2').addEventListener('click', closeModal);
    $('#mbd').addEventListener('click', closeModal);
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (!$('#giftModal').hidden) { closeGift(); return; }
      if (!$('#signModal').hidden) { closeSign(); return; }
      if (!$('#modal').hidden) { closeModal(); return; }
      gmBubbleClose();
      if (MAP.mode === 'leaf' && MAP.leaf) { try { MAP.leaf.closePopup(); } catch (err) {} }
    });
    $('#mReport').addEventListener('click', function () {
      var p = findPlace(STATE.sel); if (!p) return;
      closeModal(); prefillReport(p);
    });
    $('#mFav').addEventListener('click', function () {
      if (!STATE.sel) return;
      var on = toggleFav(STATE.sel);
      syncFavBtn(); renderList(); renderMyIfOpen();
      toast(on ? '단골 온가게로 담았습니다.' : '단골에서 뺐습니다.');
    });
    $('#mBody').addEventListener('click', function (e) {
      var b = e.target.closest('[data-ognews]'); if (!b) return;
      var nm = b.dataset.ognews;
      closeModal();
      $('#ogNewsPlace').value = nm;
      $('#ogNewsFormWrap').open = true;
      if (STATE.mode !== 'ongage') switchTab('ongage');
      setTimeout(function () {
        $('#ogNewsFormWrap').scrollIntoView({ behavior: 'smooth', block: 'center' });
        $('#ogNewsText').focus();
      }, 260);
    });

    $$('.tab').forEach(function (t) { t.addEventListener('click', function () { switchTab(t.dataset.tab); if (t.dataset.tab === 'ongage' || t.dataset.tab === 'map') { var pm = document.getElementById('panel-map'); if (pm) pm.scrollIntoView({ behavior: 'smooth', block: 'start' }); } }); });
    var storySepBtn = $('#storySepBtn');
    if (storySepBtn) storySepBtn.addEventListener('click', function () { switchTab('stories'); });
    /* 온가게 소개 섹션 '더 이상 보이지 않음' */
    var unionSec = document.querySelector('.union'), unionHide = $('#unionHide');
    function unionHidden() { try { return localStorage.getItem('issuljido.unionHidden.v1') === '1'; } catch (e) { return false; } }
    if (unionSec && unionHidden()) unionSec.hidden = true;
    if (unionHide) unionHide.addEventListener('change', function () {
      if (!unionHide.checked) return;
      try { localStorage.setItem('issuljido.unionHidden.v1', '1'); } catch (e) {}
      if (unionSec) unionSec.hidden = true;
      toast('온가게 소개를 숨겼어요. 푸터의 온가게 소개 다시 보기로 되돌릴 수 있어요.');
    });
    var ftUnion = $('#ftUnion');
    if (ftUnion) ftUnion.addEventListener('click', function () {
      try { localStorage.removeItem('issuljido.unionHidden.v1'); } catch (e) {}
      if (unionHide) unionHide.checked = false;
      if (unionSec) { unionSec.hidden = false; unionSec.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
    });
    $('#hdReport').addEventListener('click', function () { switchTab('report'); window.scrollTo({ top: 0 }); });
    var hdMy = $('#hdMy');
    if (hdMy) hdMy.addEventListener('click', function () { switchTab('my'); window.scrollTo({ top: 0 }); });

    /* ---- 온가게 스토리 배너: 가게 이야기 보기 · 지도 탐색 · 안내판 신청 ---- */
    function jumpToStories() {
      switchTab('stories');
      setTimeout(function () {
        var el = $('#panel-stories');
        if (!el) return;
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 66;
        /* 목록이 길어 거리가 멀다 — 바로 이동해야 기다리지 않는다(html 의 smooth 무시). */
        var root = document.documentElement, prev = root.style.scrollBehavior;
        root.style.scrollBehavior = 'auto';
        window.scrollTo(0, Math.max(0, y));
        root.style.scrollBehavior = prev;
      }, 200);
    }
    function focusMap() {
      var ml = $('#mapLayout');
      if (!ml) return;
      ml.dataset.view = 'map';
      $$('#viewSeg button, #viewSegOg button').forEach(function (b) {
        b.setAttribute('aria-pressed', String(b.dataset.view === 'map'));
      });
      setTimeout(function () {
        var el = $('#mapLayout');
        if (!el) return;
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 58;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
        if (MAP.mode === 'leaf' && MAP.leaf) { try { MAP.leaf.invalidateSize(); fitAll(); } catch (e) {} }
        else if (MAP.mode === 'kakao' && MAP.map) { try { MAP.map.relayout(); fitAll(); } catch (e) {} }
      }, 240);
    }
    var sbStory = $('#sbStory');
    if (sbStory) sbStory.addEventListener('click', jumpToStories);
    var sbMap = $('#sbMap');
    if (sbMap) sbMap.addEventListener('click', function () { switchTab('map'); focusMap(); });
    var sbSign = $('#sbSign');
    if (sbSign) sbSign.addEventListener('click', function () { openSign(''); });
    function jumpToNews() {
      switchTab('stories');
      setTimeout(function () {
        var el = $('#ogNews');
        if (!el) return;
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 96;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
        try { $('#ogNewsFormWrap').open = true; } catch (e) {}
      }, 170);
    }
    $$('[data-jump-news]').forEach(function (b) { b.addEventListener('click', jumpToNews); });
    /* 온가게 반·안내판 버튼 */
    $$('[data-jump-story]').forEach(function (b) { b.addEventListener('click', jumpToStories); });
    $$('[data-sign-open]').forEach(function (b) {
      b.addEventListener('click', function () {
        var nm = '';
        if (!$('#modal').hidden && $('#mTitle')) nm = $('#mTitle').textContent;
        openSign(nm);
      });
    });

    /* ---- 마이페이지: 관심 설정·찜·기록 */
    var myPanel = $('#panel-my');
    if (myPanel) {
      myPanel.addEventListener('click', function (e) {
        var t = e.target.closest('[data-mydong],[data-mycat],[data-mygroup],[data-open],[data-unfav],[data-unpin],[data-pass-toggle]');
        if (!t) return;
        if (t.dataset.mydong != null) {
          var d = t.dataset.mydong, i = MY.dongs.indexOf(d);
          if (i >= 0) MY.dongs.splice(i, 1); else MY.dongs.push(d);
        } else if (t.dataset.mycat != null) {
          var c = t.dataset.mycat, j = MY.cats.indexOf(c);
          if (j >= 0) MY.cats.splice(j, 1); else MY.cats.push(c);
        } else if (t.dataset.mygroup != null) {
          var g = t.dataset.mygroup, k = MY.groups.indexOf(g);
          if (k >= 0) MY.groups.splice(k, 1); else MY.groups.push(g);
        } else if (t.dataset.unfav != null) {
          delete FAVSEL[t.dataset.unfav];
          toggleFav(t.dataset.unfav); renderList();
        } else if (t.dataset.passToggle != null) {
          var pid = t.dataset.passToggle;
          setPassUsed(pid, !passUsed(pid));
          renderMy(); renderList();
          toast(passUsed(pid) ? '온가게 패스 연결을 켰습니다. (사용·방문 체크)' : '패스 연결을 껐습니다.');
          return;
        } else if (t.dataset.unpin != null) {
          togglePin(t.dataset.unpinKind, t.dataset.unpin); renderChips(); renderOgChips();
        } else if (t.dataset.open != null) {
          openModal(t.dataset.open, false);
          return;
        }
        lsSet(MYKEY, MY);
        customerTouch();
        renderMy();
        if (STATE.mine) apply({});
      });

      /* 찜 목록 체크박스(여러 건 선택 삭제) */
      myPanel.addEventListener('change', function (e) {
        var cb = e.target.closest('[data-sel-fav]');
        if (cb) {
          FAVSEL[cb.dataset.selFav] = !!cb.checked;
          var row = cb.closest('.my-item');
          if (row) row.classList.toggle('sel', !!cb.checked);
          renderFavTools();
          return;
        }
        if (e.target.closest('#favSelAll')) {
          var on = !!e.target.checked;
          getFavs().forEach(function (id) { FAVSEL[id] = on; });
          renderMy();
        }
      });
      var fds = $('#favDelSel');
      if (fds) fds.addEventListener('click', function () {
        var ids = getFavs().filter(function (id) { return !!FAVSEL[id]; });
        if (!ids.length) { toast('지울 찜을 먼저 골라 주세요.'); return; }
        if (!confirm('선택한 ' + ids.length + '곳을 찜 목록에서 지울까요?')) return;
        setFavs(getFavs().filter(function (id) { return ids.indexOf(id) < 0; }));
        ids.forEach(function (id) { delete FAVSEL[id]; });
        renderMy(); renderList();
        toast(ids.length + '곳을 찜 목록에서 지웠습니다.');
      });

      /* 가게주인 모드 */
      var modeSeg = $('#myModeSeg');
      if (modeSeg) modeSeg.addEventListener('click', function (e) {
        var b = e.target.closest('[data-my-mode]');
        if (!b) return;
        setMyMode(b.dataset.myMode);
      });
      var opSel = $('#ownerPlace');
      if (opSel) opSel.addEventListener('change', function (e) {
        lsSet(OWSELKEY, e.target.value);
        customerTouch();
        renderOwner();
      });
      var passOn = $('#ownerPassOn');
      if (passOn) passOn.addEventListener('change', function () {
        $('#ownerPassTxt').textContent = passOn.checked ? '제공 중' : '제공 안 함';
      });
      var passSave = $('#ownerPassSave');
      if (passSave) passSave.addEventListener('click', saveOwnerPass);
      var passPrev = $('#ownerPassPreview');
      if (passPrev) passPrev.addEventListener('click', function () {
        var p = findPlace(ownerSelId());
        if (!p) { toast('먼저 내 가게를 골라 주세요.'); return; }
        if (!$('#ownerPassOn').checked) { toast('‘온가게 패스 제공’을 켜고 저장해 주세요.'); return; }
        saveOwnerPass();
        if (passOf(p.id)) openModal(p.id, false);
      });

      var applyBtn = $('#myApply');
      if (applyBtn) applyBtn.addEventListener('click', function () {
        if (!mineConfigured()) { toast('관심 동네나 분야를 하나 이상 골라 주세요.'); return; }
        /* 내 맞춤이 먼저다 — 앞서 고른 검색·분류·동네 조건은 비운다. */
        STATE.cat = 'all'; STATE.dong = ''; STATE.sub = ''; STATE.q = '';
        STATE.ogGroup = ''; STATE.ogDong = ''; STATE.ogQ = '';
        ['#q', '#ogQ'].forEach(function (s) { var el = $(s); if (el) el.value = ''; });
        ['#qClear', '#ogQClear'].forEach(function (s) { var el = $(s); if (el) el.classList.remove('on'); });
        var sortSel = $('#sortSel'); if (sortSel) sortSel.value = 'category';
        STATE.sort = 'category';
        STATE.mine = true;
        switchTab(MY.groups.length && !MY.cats.length ? 'ongage' : 'map');
        toast('내 맞춤 추천으로 지도를 열었습니다. ❤️');
      });
      var resetBtn = $('#myReset');
      if (resetBtn) resetBtn.addEventListener('click', function () {
        MY = { dongs: [], cats: [], groups: [] };
        lsSet(MYKEY, MY);
        STATE.mine = false;
        renderMy(); apply({});
        toast('관심 설정을 비웠습니다.');
      });
      var expBtn = $('#myExport');
      if (expBtn) expBtn.addEventListener('click', function () {
        var blob = new Blob([JSON.stringify(myExportData(), null, 2)], { type: 'application/json' });
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'issuljido-my-' + new Date().toISOString().slice(0, 10) + '.json';
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
        toast('내 기록을 JSON으로 백업했습니다.');
      });
      var imp = $('#myImportFile');
      if (imp) imp.addEventListener('change', function (e) {
        var f = e.target.files && e.target.files[0];
        if (!f) return;
        var rd = new FileReader();
        rd.onload = function () {
          try {
            var d = JSON.parse(String(rd.result || '{}'));
            var n = 0;
            Object.keys(ALLKEYS).forEach(function (k) {
              if (d[k] === undefined) return;
              if (d[k] === null) { localStorage.removeItem(ALLKEYS[k]); n++; return; }
              localStorage.setItem(ALLKEYS[k], JSON.stringify(d[k])); n++;
            });
            if (!n) throw new Error('empty');
            MY = normalizeMy(lsGet(MYKEY, {}));
            MYMODE = lsGet(MYMODEKEY, 'cust') === 'owner' ? 'owner' : 'cust';
            STATE.chipSort = lsGet(CHIPKEY, STATE.chipSort);
            renderChips(); renderOgChips(); renderList(); renderReports(); renderNews(); renderSurvey();
            renderSignList(); setMyMode(MYMODE); renderMy(); setSyncBadge();
            toast('내 기록 ' + n + '개 항목을 복원했습니다.');
            customerTouch();
          } catch (err) {
            toast('JSON 파일을 읽지 못했습니다. 이 지도에서 내려받은 백업 파일인지 확인해 주세요.');
          }
          e.target.value = '';
        };
        rd.readAsText(f);
      });
      var clr = $('#myClear');
      if (clr) clr.addEventListener('click', function () {
        if (!confirm('이 브라우저에 저장된 내 기록(관심 설정·찜·최근 본 가게·고정·소식·제보·투표·의견)을 모두 지울까요?')) return;
        Object.keys(ALLKEYS).forEach(function (k) { try { localStorage.removeItem(ALLKEYS[k]); } catch (e) {} });
        MY = { dongs: [], cats: [], groups: [] };
        STATE.mine = false;
        FAVSEL = {};
        MYMODE = 'cust';
        renderChips(); renderList(); renderReports(); renderNews(); renderSurvey();
        renderSignList(); setMyMode('cust'); renderMy(); setSyncBadge();
        toast('내 기록을 모두 지웠습니다.');
      });
    }

    $$('#viewSeg button, #viewSegOg button').forEach(function (b) {
      b.addEventListener('click', function () {
        var seg = b.closest('.seg');
        $$('button', seg).forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        $('#mapLayout').dataset.view = b.dataset.view;
        if (b.dataset.view === 'map') {
          setTimeout(function () {
            if (MAP.mode === 'leaf' && MAP.leaf) MAP.leaf.invalidateSize();
            if (MAP.mode !== 'svg') fitAll();
          }, 80);
        }
      });
    });

    $('#mapSvg').addEventListener('click', function (e) {
      var p = e.target.closest('.dong'); if (!p) return;
      if (STATE.mode === 'ongage') apply({ ogDong: p.dataset.dong === STATE.ogDong ? '' : p.dataset.dong });
      else apply({ dong: p.dataset.dong === STATE.dong ? '' : p.dataset.dong, sub: '' });
    });
    setListTab('stories');
    $('#listTabShops').addEventListener('click', function () { setListTab('shops'); });
    $('#listTabStories').addEventListener('click', function () { setListTab('stories'); });
    $('#fitBtn').addEventListener('click', function () {
      if (MAP.mode === 'svg') renderDongMap(); else fitAll();
    });

    /* ---- 온가게: 이야기 카드 → 상세 */
    $('#ogStories').addEventListener('click', function (e) {
      var b = e.target.closest('.qcard'); if (!b) return;
      openModal(b.dataset.id, false);
    });

    /* ---- 온가게: 소식 */
    $('#ogNewsForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var name = $('#ogNewsPlace').value.trim();
      var text = $('#ogNewsText').value.trim();
      var okText = text.length >= 5;
      $('#fOgNewsText').classList.toggle('invalid', !okText);
      $('#ogNewsAgreeWrap').classList.toggle('invalid', !$('#ogNewsAgree').checked);
      if (!name) { toast('온가게 이름을 적어 주세요.'); $('#ogNewsPlace').focus(); return; }
      if (!okText) { toast('소식 내용을 다섯 글자 이상 적어 주세요.'); return; }
      if (!$('#ogNewsAgree').checked) { toast('저장 동의에 체크해 주세요.'); return; }
      var list = getNews();
      list.push({ id: 'n' + Date.now().toString(36), name: name, kind: $('#ogNewsKind').value,
        text: text, tel: $('#ogNewsTel').value.trim(), when: nowText() });
      lsSet(NKEY, list);
      STORE.save('news', { name: name, kind: $('#ogNewsKind').value, text: text, tel: $('#ogNewsTel').value.trim(), when: nowText() })
        .then(function (r) { toast('소식을 남겼습니다.' + savedNote(r)); });
      this.reset();
      $('#fOgNewsText').classList.remove('invalid');
      $('#ogNewsAgreeWrap').classList.remove('invalid');
      renderNews();
    });
    $('#ogNews').addEventListener('click', function (e) {
      var b = e.target.closest('[data-ognews-del]'); if (!b) return;
      lsSet(NKEY, getNews().filter(function (n) { return n.id !== b.dataset.ognewsDel; }));
      renderNews();
    });

    /* ---- 온가게: 가게 이야기(사장님 3문항) */
    var storyForm = $('#ogStoryForm');
    if (storyForm) storyForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var name = $('#ogStoryPlace').value.trim();
      var start = $('#ogStoryStart').value.trim();
      var value = $('#ogStoryValue').value.trim();
      var word = $('#ogStoryWord').value.trim();
      var tel = $('#ogStoryTel').value.trim();
      var ok = start.length >= 5;
      $('#fOgStoryStart').classList.toggle('invalid', !ok);
      $('#ogStoryAgreeWrap').classList.toggle('invalid', !$('#ogStoryAgree').checked);
      if (!name) { toast('가게 이름을 적어 주세요.'); try { $('#ogStoryPlace').focus(); } catch (e2) {} return; }
      if (!ok) { toast('이 일을 시작한 계기를 다섯 글자 이상 적어 주세요.'); return; }
      if (!telFieldCheck('#ogStoryTel')) { toast('전화번호를 다시 확인해 주세요. (예: 010-0000-0000)'); try { $('#ogStoryTel').focus(); } catch (e3) {} return; }
      if (!$('#ogStoryAgree').checked) { toast('이야기를 싣는 데 동의해 주세요.'); return; }
      var when = nowText();
      var rec = { id: 't' + Date.now().toString(36), name: name, kind: '가게 이야기',
        start: start, value: value, word: word, tel: tel, text: start, when: when };
      lsSet(NKEY, getNews().concat([rec]));
      STORE.save('news', { name: name, kind: '가게 이야기', start: start, value: value, word: word, tel: tel, when: when })
        .then(function (r) { toast('가게 이야기를 보냈습니다. 확인하면 이 지도에 실립니다.' + savedNote(r)); });
      storyForm.reset();
      $('#fOgStoryStart').classList.remove('invalid');
      $('#ogStoryAgreeWrap').classList.remove('invalid');
      telFieldClear('#ogStoryTel');
      renderStories(); renderNews(); renderMyIfOpen();
    });

    /* ---- 의견·설문: 가게 이야기 보내기(안내판 카드 자리) */
    var askStoryForm = $('#askStoryForm');
    if (askStoryForm) askStoryForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var name = $('#askStoryPlace').value.trim();
      var start = $('#askStoryStart').value.trim();
      var value = $('#askStoryValue').value.trim();
      var word = $('#askStoryWord').value.trim();
      var tel = $('#askStoryTel').value.trim();
      var ok = start.length >= 5;
      $('#fAskStoryStart').classList.toggle('invalid', !ok);
      $('#askStoryAgreeWrap').classList.toggle('invalid', !$('#askStoryAgree').checked);
      if (!name) { toast('가게 이름을 적어 주세요.'); try { $('#askStoryPlace').focus(); } catch (e2) {} return; }
      if (!ok) { toast('이 일을 시작한 계기를 다섯 글자 이상 적어 주세요.'); return; }
      if (!telFieldCheck('#askStoryTel')) { toast('전화번호를 다시 확인해 주세요. (예: 010-0000-0000)'); try { $('#askStoryTel').focus(); } catch (e3) {} return; }
      if (!$('#askStoryAgree').checked) { toast('이야기를 싣는 데 동의해 주세요.'); return; }
      var when = nowText();
      var rec = { id: 't' + Date.now().toString(36), name: name, kind: '가게 이야기',
        start: start, value: value, word: word, tel: tel, text: start, when: when };
      lsSet(NKEY, getNews().concat([rec]));
      STORE.save('news', { name: name, kind: '가게 이야기', start: start, value: value, word: word, tel: tel, when: when })
        .then(function (r) { toast('가게 이야기를 보냈습니다. 확인하면 이 지도에 실립니다.' + savedNote(r)); });
      askStoryForm.reset();
      $('#fAskStoryStart').classList.remove('invalid');
      $('#askStoryAgreeWrap').classList.remove('invalid');
      telFieldClear('#askStoryTel');
      renderStories(); renderNews(); renderMyIfOpen();
    });

    /* ---- 설문안내(기프티콘) */
    var hdGift = $('#hdGift');
    if (hdGift) hdGift.addEventListener('click', function () {
      switchTab('ask');
      setTimeout(function () {
        var el = $('#panel-ask') || $('#ogDrawNote');
        if (!el) return;
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 80;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
      }, 60);
    });
    ['#giftClose', '#giftClose2', '#giftBd'].forEach(function (sel) {
      var b = $(sel);
      if (b) b.addEventListener('click', closeGift);
    });
    var giftAsk = $('#giftGoAsk');
    if (giftAsk) giftAsk.addEventListener('click', function () {
      closeGift();
      switchTab('ask');
      setTimeout(function () {
        var el = $('#ogDrawNote');
        if (!el) return;
        var y = el.getBoundingClientRect().top + (window.pageYOffset || 0) - 80;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
      }, 220);
    });
    var giftStory = $('#giftGoStory');
    if (giftStory) giftStory.addEventListener('click', function () { closeGift(); jumpToStories(); });

    /* ---- 안내판·QR 신청 */
    var sClose = $('#signClose'); if (sClose) sClose.addEventListener('click', closeSign);
    var sClose2 = $('#signClose2'); if (sClose2) sClose2.addEventListener('click', closeSign);
    var sBd = $('#signBd'); if (sBd) sBd.addEventListener('click', closeSign);
    var mSign = $('#mSign');
    if (mSign) mSign.addEventListener('click', function () {
      var p = findPlace(STATE.sel);
      closeModal();
      openSign(p ? p.name : '');
    });
    var signForm = $('#signForm');
    if (signForm) signForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var name = $('#signName').value.trim();
      var tel = $('#signTel').value.trim();
      var kinds = $$('#signForm input[name=signKind]:checked').map(function (x) { return x.value; });
      var note = $('#signNote').value.trim();
      var okTel = /^[0-9()+\-\s]{7,24}$/.test(tel);
      $('#fSignName').classList.toggle('invalid', !name);
      $('#fSignTel').classList.toggle('invalid', !okTel);
      $('#fSignKinds').classList.toggle('invalid', !kinds.length);
      $('#signAgreeWrap').classList.toggle('invalid', !$('#signAgree').checked);
      if (!name) { toast('가게 이름을 적어 주세요.'); try { $('#signName').focus(); } catch (e2) {} return; }
      if (!okTel) { toast('연락처를 다시 확인해 주세요.'); try { $('#signTel').focus(); } catch (e2) {} return; }
      if (!kinds.length) { toast('희망 형태를 하나 이상 골라 주세요.'); return; }
      if (!$('#signAgree').checked) { toast('신청 동의에 체크해 주세요.'); return; }
      var when = nowText();
      var rec = { id: 's' + Date.now().toString(36), name: name, tel: tel, kinds: kinds, note: note, when: when };
      lsSet(SIGNKEY, getSigns().concat([rec]));
      STORE.save('sign_request', { name: name, tel: tel, kinds: kinds, note: note, when: when })
        .then(function (r) { toast('안내판·QR 신청을 저장했습니다.' + savedNote(r)); });
      signForm.reset();
      ['#fSignName', '#fSignTel', '#fSignKinds', '#signAgreeWrap'].forEach(function (s) {
        var x = $(s); if (x) x.classList.remove('invalid');
      });
      renderSignList();
      var msg = $('#signMsg');
      if (msg) { msg.hidden = false; msg.textContent = '신청을 받았습니다. ' + kinds.join(' · ') + ' — 담당자가 확인한 뒤 연락드립니다.'; }
      toast('안내판·QR 신청을 저장했습니다.');
    });

    /* ---- 온가게: 시민 의견 */
    var surveyEl = $('#ogSurvey');
    function limit2(k) {
      var on = $$('#ogSurvey input[name=' + k + ']:checked').length >= 2;
      $$('#ogSurvey input[name=' + k + ']').forEach(function (x) { if (!x.checked) x.disabled = on; });
    }
    surveyEl.addEventListener('change', function (e) {
      var n = e.target.name;
      if (n === 'good' || n === 'want' || n === 'passWant') limit2(n);
      if (n === 'want') {
        var etc = $$('#ogSurvey input[name=want]').filter(function (i) { return i.value.indexOf('기타') === 0; })[0];
        var box = $('#ogWantEtc');
        if (etc) {
          box.hidden = !etc.checked;
          if (etc.checked && e.target === etc) box.focus();
        }
      }
      if (n === 'pass') {
        $('#ogPassMore').hidden = !$$('#ogSurvey input[name=pass]:checked').length;
      }
    });
    surveyEl.addEventListener('submit', function (e) {
      e.preventDefault();
      var good = $$('#ogSurvey input[name=good]:checked').map(function (x) { return x.value; });
      var want = $$('#ogSurvey input[name=want]:checked').map(function (x) { return x.value; });
      var pass = ($$('#ogSurvey input[name=pass]:checked')[0] || {}).value || '';
      var passWant = $$('#ogSurvey input[name=passWant]:checked').map(function (x) { return x.value; });
      var err = $('#ogErr');
      if (!good.length) { err.textContent = '1번 문항에서 쓸모 있었던 것을 하나 이상 골라 주세요.'; err.hidden = false; err.classList.add('on'); return; }
      if (!pass) { err.textContent = '3번 문항에서 온가게 패스에 대한 생각을 골라 주세요.'; err.hidden = false; err.classList.add('on'); return; }
      if (!telFieldCheck('#ogDrawTel')) { toast('전화번호를 다시 확인해 주세요. (예: 010-0000-0000)'); try { $('#ogDrawTel').focus(); } catch (e4) {} return; }
      err.hidden = true; err.classList.remove('on');
      var drawTelEl = $('#ogDrawTel');
      var rec = { good: good, want: want, pass: pass, passWant: passWant,
        wish: $('#ogWish').value.trim(), drawTel: drawTelEl ? drawTelEl.value.trim() : '', when: nowText() };
      lsSet(SKEY, rec);
      STORE.save('survey', surveySheetPayload(rec))
        .then(function (r) {
          toast('의견을 남겼습니다. 고맙습니다!' + savedNote(r));
          renderSurvey();   /* 완료 안내문도 실제 저장 결과로 다시 씀(보내기 전 낙관 표시 방지) */
        });
      renderSurvey();
    });
    $('#ogAgainBtn').addEventListener('click', function () {
      lsSet(SKEY, null);
      try { localStorage.removeItem(SKEY); } catch (e) {}
      var dt = $('#ogDrawTel'); if (dt) dt.value = '';
      telFieldClear('#ogDrawTel');
      $('#ogDone').hidden = true;
      $('#ogSurvey').hidden = false;
      renderSurvey();
    });
    $('#ogExportBtn').addEventListener('click', function () {
      var data = { news: getNews(), survey: lsGet(SKEY, null), exported: nowText() };
      var blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'ongage-opinions-' + new Date().toISOString().slice(0, 10) + '.json';
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
      toast('의견·소식을 JSON으로 내려받았습니다.');
    });

    /* ---- 제보 폼 */
    $('#rText').addEventListener('input', function (e) {
      $('#rTextCnt').textContent = e.target.value.length + '/160';
    });

    $('#reportForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var name = $('#rName').value.trim();
      var dong = $('#rDong').value;
      var text = $('#rText').value.trim();
      var phone = $('#rPhone').value.trim();
      var opened = $('#rOpened').value.trim();
      var bad = false;
      $('#fName').classList.toggle('invalid', !name); if (!name) bad = true;
      $('#fDong').classList.toggle('invalid', !dong); if (!dong) bad = true;
      $('#fText').classList.toggle('invalid', text.length < 5); if (text.length < 5) bad = true;
      var okPhone = !phone || /^[0-9()+\-\s]{7,20}$/.test(phone);
      $('#fPhone').classList.toggle('invalid', !okPhone); if (!okPhone) bad = true;
      var okOpen = !opened || /^\d{4}-\d{2}(-\d{2})?$/.test(opened);
      $('#fOpened').classList.toggle('invalid', !okOpen); if (!okOpen) bad = true;
      $('#agreeWrap').classList.toggle('invalid', !$('#rAgree').checked);
      if (!okPhone || !okOpen) { toast('전화번호·개업일 형식을 확인해 주세요.'); return; }
      if (bad) { toast('필수 항목을 확인해 주세요.'); return; }
      if (!$('#rAgree').checked) { toast('저장 동의에 체크해 주세요.'); return; }

      var list = getReports();
      list.push({
        id: 'r' + Date.now().toString(36),
        name: name, dong: dong, address: $('#rAddr').value.trim(), phone: phone,
        opened_at: opened, cat: $('#rCat').value,
        features: $('#rFeat').value.split(',').map(function (s) { return s.trim(); }).filter(Boolean),
        text: text,
        when: nowText()
      });
      setReports(list);
      STORE.save('report', list[list.length - 1])
        .then(function (r) { toast('제보를 저장했습니다. 고맙습니다!' + savedNote(r)); });
      this.reset();
      $('#rTextCnt').textContent = '0/160';
      $('#agreeWrap').classList.remove('invalid');
    });

    $('#exportBtn').addEventListener('click', function () {
      var list = getReports();
      if (!list.length) { toast('내보낼 제보가 없습니다.'); return; }
      var blob = new Blob([JSON.stringify(list, null, 2)], { type: 'application/json' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'issuljido-reports-' + new Date().toISOString().slice(0, 10) + '.json';
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
      toast('제보 JSON을 내려받았습니다.');
    });
    $('#clearBtn').addEventListener('click', function () {
      if (!getReports().length) { toast('지울 제보가 없습니다.'); return; }
      if (confirm('이 브라우저에 저장된 제보를 모두 지울까요?')) setReports([]);
    });
    $('#repList').addEventListener('click', function (e) {
      var b = e.target.closest('[data-del]'); if (!b) return;
      setReports(getReports().filter(function (r) { return r.id !== b.dataset.del; }));
    });
    var ft = $('#ftReset');
    if (ft) ft.addEventListener('click', function () {
      if (confirm('저장된 제보를 모두 지울까요?')) setReports([]);
    });
  }

  /* ---------------------------------------------------------------- 시작 */
  function hero() {
    $('#tabMapNum').textContent = fmt(allScopeCount());
    $('#tabOgNum').textContent = fmt(SE_PLACES.length);
    $('#ftCount').textContent = fmt(PLACES.length);
    $('#ftOg').textContent = fmt(SE_PLACES.length);
    $('#ftOpen').textContent = fmt(META.openedCount || 0);
    var hd=$('#heroDate'); if(hd) hd.textContent = META.collected || '';
  }

  function iconMini(cat) {
    var c = CAT[cat] || { color: '#0F6B43' };
    if (cat === 'se') {
      return '<span class="lg-ico" data-cat="se" aria-hidden="true">' + heartSVG(c.color, 17, null, 2.6) + '</span>';
    }
    return '<span class="lg-ico" data-cat="' + cat + '" aria-hidden="true">' +
      '<svg width="17" height="17" viewBox="0 0 30 30"><circle cx="15" cy="15" r="14" fill="' + c.color + '" stroke="#fff" stroke-width="2"/>' +
      '<g transform="translate(6.8 6.8) scale(.68)">' + (ICONS[cat] || ICONS.shop) + '</g></svg></span>';
  }

  function legend() {
    var el = $('#mapLegend');
    if (!el) return;
    var rows = CATS.map(function (c) {
      var details = detailList(c.key).map(function (d) {
        if (c.key === 'se') {
          return '<span class="lg-detail lg-detail--heart" title="' + esc(d.label) + '">' +
            '<span class="lg-heart">' + heartSVG(d.color, 14, OG_SYMBOLS[d.key] || OG_SYMBOLS['그 밖에'], 2.6) + '</span>' +
            esc(d.label) + '</span>';
        }
        return '<span class="lg-detail"><i style="background:' + d.color + '"></i>' + esc(d.label) + '</span>';
      }).join('');
      return '<div class="lg-row"><span class="lg-cat">' + iconMini(c.key) + esc(c.label) + '</span>' + details + '</div>';
    }).join('');
    var icons = CATS.map(function (c) { return iconMini(c.key); }).join('');
    el.innerHTML = '<details class="disc disc--guide legend-disc" id="legendDisc" data-kind="guide">' +
      '<summary><span class="dk">📋 이용·제보 안내</span><span class="dt">지도 범례</span>' + icons + '<span class="chev" aria-hidden="true">▾</span></summary>' +
      '<div class="disc-body"><p class="legend-note" style="margin-bottom:7px"><b>아이콘 모양 = 대분류</b>, <b>원의 색 = 상세구분</b>입니다. 색을 펼쳐 보세요.</p>' +
      '<p class="legend-note legend-note--heart" style="margin:-2px 0 7px"><b>온가게(하트) · 안쪽 기호 = 업종</b> — 하트 안의 작은 기호가 생활 분야(먹거리·돌봄·건강·교육·문화·환경·생활·일·디지털·그 밖에)를 나타냅니다. 돌봄은 <b>손하트(🫶)</b> 모양입니다.</p>' + rows +
      '<p class="legend-note" style="margin-top:6px">핀을 누르면 상세, 여럿이 모이면 숫자로 묶입니다.</p>' +
      '<p class="legend-note" style="margin-top:6px"><b>기본 지도 범위</b> — 온가게(하트)와 건강·돌봄·집수리 같은 공익·필수 거점을 먼저 보여 줍니다. <b>🏪 생활가게</b>는 「생활가게 함께 보기」, <b>💳 광명사랑화폐 가맹점</b>은 「광명사랑화폐 가맹점」 옵션 칩을 켜면 더해집니다.</p>' +
      (gmAvailable() ? '<p class="legend-note" style="margin-top:6px"><b>💳 광명사랑화폐 가맹점</b> — 필터를 켜면 가맹점을 <b>주황 핀</b>으로 보여 줍니다. 여럿이 모인 곳은 <b>숫자 배지</b>로 묶이고, 숫자를 누르면 그 구역으로 확대됩니다. 핀을 누르면 상호·업종·주소가 뜹니다.</p>' : '') +
      '</div></details>';
  }

  function initExCards() {
    var cards = $$('[data-ex-card]'); if (!cards.length) return;
    var cur = 0;
    function show(i) {
      cur = (i + cards.length) % cards.length;
      cards.forEach(function (c, j) { c.hidden = j !== cur; });
      $$('[data-ex-dot]').forEach(function (d, j) { d.classList.toggle('is-on', j === cur); });
      var cnt = $('#exCount'); if (cnt) cnt.textContent = (cur + 1) + ' / ' + cards.length;
    }
    var prev = $('#exPrev'), next = $('#exNext');
    if (prev) prev.addEventListener('click', function () { show(cur - 1); });
    if (next) next.addEventListener('click', function () { show(cur + 1); });
    $$('[data-ex-dot]').forEach(function (d) { d.addEventListener('click', function () { show(+d.dataset.exDot); }); });
    var tabCards = $('#exTabCards'), tabForm = $('#exTabForm'), guide = $('#ogStoryGuide'), form = $('#ogStoryFormWrap');
    function setTab(formOn) {
      if (guide) guide.hidden = formOn;
      if (form) { form.hidden = !formOn; if (formOn) form.open = true; }
      if (tabCards) { tabCards.classList.toggle('is-on', !formOn); tabCards.setAttribute('aria-selected', String(!formOn)); }
      if (tabForm) { tabForm.classList.toggle('is-on', formOn); tabForm.setAttribute('aria-selected', String(formOn)); }
    }
    if (tabCards) tabCards.addEventListener('click', function () { setTab(false); });
    if (tabForm) tabForm.addEventListener('click', function () { setTab(true); });
    setTab(false); show(0);
  }

  function boot() {
    if (STATE.chipSort !== 'react' && STATE.chipSort !== 'count' && STATE.chipSort !== 'base') STATE.chipSort = 'react';
    ['#catSortSel', '#ogCatSortSel'].forEach(function (s) { var x = $(s); if (x) x.value = STATE.chipSort; });
    hero(); legend(); renderChips(); renderOgChips(); renderDongSelect(); renderSubSelect(); renderList(); renderReports();
    syncGmoneyBtns();
    renderStories(); renderNews(); renderSurvey(); renderDash();
    syncShopsBtns();
    renderSignList(); renderAskStatus(); setMyMode(MYMODE); setSyncBadge();
    LOGIN.init();
    var dl = $('#ogPlaceList');
    if (dl) dl.innerHTML = SE_PLACES.map(function (p) { return '<option value="' + esc(p.name) + '"></option>'; }).join('');
    bind(); initExCards();
    /* 온가게 콘텐츠를 먼저 보여 주는 첫 화면 */
    switchTab('stories');
    syncMineBtns();
    /* 서버(시트·팀 서버) 주소가 설정되어 있으면 대기열부터 다시 보낸다. */
    logVisit();
    setTimeout(function () { STORE.flush(); }, 400);
    setTimeout(function () {
      STORE.pull('favorite').then(function (rows) {
        if (rows && rows.length) { renderOwner(); }
      });
    }, 600);
    var tries = 0;
    (function wait() {
      tries++;
      if (initMap()) {
        updateMarkers(); fitAll();
        return;
      }
      if (tries >= 12) {
        if (initLeaflet()) { updateMarkers(); fitAll(); }
        else svgFallback('동 지도로 표시 중 (지도 연결 안 됨)');
        return;
      }
      setTimeout(wait, 250);
    })();
  }

  window.__ISSULJIDO_APP__ = {
    state: STATE, filtered: filtered, openModal: openModal,
    tab: switchTab,
    mapReady: function () { return MAP.mode === 'kakao'; }, mapMode: function () { return MAP.mode; },
    fallback: function () { return MAP.mode === 'svg'; },
    markerCount: function () { return MAP.markers.length; },
    ogCount: function () { return SE_PLACES.length; },
    gmoney: function () {
      return { available: gmAvailable(), on: !!STATE.gmoney, total: (GMD.total | 0),
        matched: (GMD.matched | 0), ambiguous: (GMD.ambiguous | 0),
        loaded: GM.loaded, dots: GM.count, clusters: GM.clusters, pins: GM.pins,
        bubble: !!GM.bubble, ms: GM.ms || 0, err: GM.err };
    },
    mapView: function () {
      if (MAP.mode === 'kakao' && MAP.map) {
        var c = MAP.map.getCenter();
        return { mode: 'kakao', level: MAP.map.getLevel(), z: 20 - MAP.map.getLevel(), lat: c.getLat(), lng: c.getLng() };
      }
      if (MAP.mode === 'leaf' && MAP.leaf) {
        var lc = MAP.leaf.getCenter();
        return { mode: 'leaf', zoom: MAP.leaf.getZoom(), z: MAP.leaf.getZoom(), lat: lc.lat, lng: lc.lng };
      }
      return { mode: MAP.mode };
    },
    toggleGmoney: toggleGmoney,
    toggleShops: toggleShops,
    scope: function () { return { shops: !!STATE.shops, count: allScopeCount(), base: defaultScopeCount() }; },
    ogGroup: function (g) { apply({ ogGroup: g }); },
    ogGroups: function () { return GROUPS; },
    /* 아래는 화면에서 확인하기 어려운 구조를 시험·문서에서 읽기 위한 창구 */
    detail: function (id) { var p = findPlace(id); return p ? detailOf(p) : null; },
    markerSVG: function (id) { var p = findPlace(id); return p ? markerDataURI(p, 30) : ''; },
    inlineOf: function (id, size) { var p = findPlace(id); return p ? markerInline(p, size || 30) : ''; },
    sampleDetail: function (cat, sub) {
      var p = PLACES.filter(function (x) { return x.category === cat && (!sub || x.sub_category === sub); })[0];
      return p ? { id: p.id, name: p.name, detail: detailOf(p), inline: markerInline(p, 30) } : null;
    },
    iconOf: function (cat) { return ICONS[cat] || ''; },
    catOrder: function () { return CAT_ORDER.slice(); },
    reactionOf: reaction,
    chipOrder: chipOrder,
    pins: getPins,
    my: function () { return MY; },
    favs: getFavs, recent: getRecent,
    mineSummary: mineSummaryText,
    discKinds: function () { return $$('.disc').map(function (d) { return d.dataset.kind || (d.className.indexOf('disc--info') >= 0 ? 'info' : d.className.indexOf('disc--guide') >= 0 ? 'guide' : d.className.indexOf('disc--notice') >= 0 ? 'notice' : ''); }); },
    /* 저장 어댑터(시트·팀 서버 전환) — 시험·문서가 상태를 읽고 시험용 주소를 넣는다. */
    store: {
      status: function () { return STORE.status(); },
      pending: function () { return STORE.pending(); },
      setEndpoint: function (url, api) { return STORE.setEndpoint(url, api); },
      flush: function () { return STORE.flush(); },
      pull: function (type) { return STORE.pull(type); },
      save: function (type, payload) { return STORE.save(type, payload); },
      types: function () { return STORE.types(); }
    },
    /* 로그인 · 고객정보 시트 동기화 — 화면·시험이 읽고 쓰는 창구 */
    auth: {
      get: function () {
        return AUTH ? { customer_id: AUTH.customer_id, provider: AUTH.provider, name: AUTH.name, email: AUTH.email } : null;
      },
      login: function (provider, profile) { return LOGIN.login(provider, profile); },
      logout: function () { LOGIN.logout(true); },
      state: function () { return CUSTOMER_SYNC.state(); },
      payload: function () { return CUSTOMER_SYNC.payload(); },
      post: function () { return CUSTOMER_SYNC.post(); },
      pull: function () { return CUSTOMER_SYNC.pull(); },
      touch: function (ms) { return CUSTOMER_SYNC.touch(ms); },
      config: function () { return LOGIN.config(); },
      parseJwt: function (t) { return LOGIN.parseJwt(t); }
    },
    /* 온가게 패스 · 안내판 신청 */
    pass: function (id) { return passOf(id); },
    passUsed: function (id) { return passUsed(id); },
    setPassUsed: function (id, on) { var v = setPassUsed(id, on); renderMyIfOpen(); renderList(); return v; },
    setOwnerPass: function (id, on, benefit) {
      var p = findPlace(id); if (!p) return false;
      var all = getOwnerPass();
      if (on) all[id] = { placeId: id, name: p.name, on: true, benefit: benefit || '', updated: nowText() };
      else delete all[id];
      lsSet(OPKEY, all); renderOwner(); renderList();
      return true;
    },
    signs: function () { return getSigns(); },
    openSign: openSign,
    owner: function () { return { mode: MYMODE, place: ownerSelId(), favorites: findPlace(ownerSelId()) ? ownerFavorites(ownerSelId()) : null }; },
    tabs: function () { return $$('.tab').map(function (t) { return t.dataset.tab; }); },
    myMode: function (m) { setMyMode(m); },
    syncBadge: function () { var b = $('#syncBadge'); return b ? b.textContent : ''; }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
