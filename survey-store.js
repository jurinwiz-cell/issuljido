/* 온가게 이쓸지도 — 설문 3종 공통 저장 모듈 (survey.html · citizen-survey.html · org-survey.html)
 *
 * 하는 일
 *   설문을 마치면 응답을 구글시트 「있을지도_참여DB」 의 “시민설문” 탭에 한 줄로 보낸다.
 *   어느 설문인지는 question_id 로 구분한다.
 *     상점주설문(survey.html) · 시민설문(citizen-survey.html) · 기관설문(org-survey.html)
 *     (메인 지도 index.html 의 ‘온가게 의견’은 question_id 가 “온가게설문”이다.)
 *
 * 보내는 규격 — index.html 의 STORE 어댑터와 같다
 *   POST { type:'survey', payload:{ question_id, answer, respondent_id, comment }, ts:'YYYY-MM-DD HH:mm' }
 *   Content-Type: text/plain;charset=utf-8   ← Apps Script 의 CORS 사전요청(OPTIONS)을 피하는 규격
 *   payload 의 answer 는 “문항: 답” 여러 줄 글이라 시트 칸에서 그대로 읽힌다.
 *
 * 주소
 *   data/config.json 의 sheet_endpoint(Apps Script 웹앱) 를 읽는다.
 *   window.__ISSULJIDO_CONFIG__ 가 있으면 그 값을 먼저 쓴다(빌드본 index.html 과 같은 규격).
 *   주소가 없거나 파일을 읽지 못하면 이 브라우저(localStorage)에만 남기고 그렇게 알린다.
 *
 * 중복·실패
 *   · 같은 응답(내용 지문 동일)을 다시 보내면 시트에 또 쓰지 않고 ‘이미 저장됨’으로 알린다.
 *     내용을 고쳐 다시 완료하면 새 응답으로 저장된다.
 *   · 보내지 못하면 대기열에 넣어 두고, 다음에 설문을 열 때·[다시 저장]을 누를 때 다시 보낸다.
 */
window.ISS_SHEET = (function () {
  'use strict';

  var TYPE = 'survey';
  var QKEY = 'issuljido.sheet.queue.v1';   /* 아직 못 보낸 응답 */
  var SKEY = 'issuljido.sheet.sent.v1';    /* 이미 보낸 응답의 지문 */
  var RKEY = 'issuljido.sheet.rid.v1';     /* 이 브라우저의 응답자 id */
  var MAX_SENT = 30, MAX_QUEUE = 20, CFG_TIMEOUT = 4000;

  var cfg = { sheet_endpoint: '', api_base_url: '' };
  var state = { mode: 'local', state: 'idle', error: '', endpoint: '' };
  var cfgPromise = null;

  /* ---------- 작은 도우미 ---------- */
  function lsGet(k, dflt) {
    try {
      var raw = window.localStorage.getItem(k);
      return raw === null ? dflt : JSON.parse(raw);
    } catch (e) { return dflt; }
  }
  function lsSet(k, v) {
    try { window.localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function stamp() {
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) +
           ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
  }
  function endpoint() {
    if (cfg.sheet_endpoint) return cfg.sheet_endpoint;
    if (cfg.api_base_url) return cfg.api_base_url.replace(/\/+$/, '') + '/api/store';
    return '';
  }
  function applyConfig(c) {
    if (!c || typeof c !== 'object') return;
    if (c.sheet_endpoint) cfg.sheet_endpoint = String(c.sheet_endpoint);
    if (c.api_base_url) cfg.api_base_url = String(c.api_base_url);
    state.endpoint = endpoint();
    state.mode = state.endpoint ? 'sheet' : 'local';
  }

  /* ---------- 설정 읽기(한 번만) ---------- */
  function loadConfig() {
    if (cfgPromise) return cfgPromise;
    if (window.__ISSULJIDO_CONFIG__) applyConfig(window.__ISSULJIDO_CONFIG__);
    cfgPromise = new Promise(function (resolve) {
      if (state.endpoint || !window.fetch) { resolve(cfg); return; }
      var done = false;
      var finish = function () { if (!done) { done = true; resolve(cfg); } };
      var timer = setTimeout(finish, CFG_TIMEOUT);
      try {
        fetch('data/config.json', { method: 'GET', cache: 'no-store' })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (c) { applyConfig(c); })
          .catch(function () {})
          .then(function () { clearTimeout(timer); finish(); });
      } catch (e) { clearTimeout(timer); finish(); }
    });
    return cfgPromise;
  }

  /* ---------- 응답자 id (이 브라우저에서 같은 사람의 응답을 묶어 본다) ---------- */
  function respondentId() {
    var id = String(lsGet(RKEY, '') || '');
    if (!id) {
      id = 'r' + Math.random().toString(36).slice(2, 8) + Date.now().toString(36).slice(-3);
      lsSet(RKEY, id);
    }
    return id;
  }

  /* ---------- 대기열·보낸 기록 ---------- */
  function fingerprint(payload) {
    var keys = Object.keys(payload || {}).sort();
    try {
      return JSON.stringify(keys.map(function (k) { return [k, payload[k]]; }));
    } catch (e) { return 'x' + Math.random(); }
  }
  function sentList() { var v = lsGet(SKEY, []); return Array.isArray(v) ? v : []; }
  function markSent(fp) {
    var l = sentList().filter(function (x) { return x !== fp; });
    l.push(fp);
    lsSet(SKEY, l.slice(-MAX_SENT));
  }
  function queue() { var v = lsGet(QKEY, []); return Array.isArray(v) ? v : []; }
  function setQueue(v) { lsSet(QKEY, v.slice(-MAX_QUEUE)); }
  function dropQueued(fp) { setQueue(queue().filter(function (x) { return x.fp !== fp; })); }
  function enqueue(payload, fp) {
    if (queue().some(function (x) { return x.fp === fp; })) return;
    setQueue(queue().concat([{ fp: fp, type: TYPE, payload: payload, ts: stamp() }]));
  }

  /* ---------- 실제 전송 ---------- */
  function post(item) {
    if (!state.endpoint) return Promise.reject(new Error('저장 주소 없음'));
    return fetch(state.endpoint, {
      method: 'POST',
      mode: 'cors',
      cache: 'no-store',
      headers: { 'Content-Type': 'text/plain;charset=utf-8' },
      body: JSON.stringify({ type: item.type, payload: item.payload, ts: item.ts })
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.text().then(function (txt) {
        var d = null;
        try { d = txt ? JSON.parse(txt) : null; } catch (e) { d = null; }
        if (d && d.ok === false) throw new Error(String(d.error || '시트가 받지 않았어요'));
        return d || {};
      });
    });
  }

  /* ---------- 한 응답 보내기 ---------- */
  function submit(payload) {
    return loadConfig().then(function () {
      var fp = fingerprint(payload);
      if (!state.endpoint) {
        state.mode = 'local'; state.state = 'local'; state.error = '';
        return { ok: false, mode: 'local', pending: queue().length };
      }
      if (sentList().indexOf(fp) >= 0) {
        state.mode = 'sheet'; state.state = 'dup'; state.error = '';
        return { ok: true, mode: 'dup', pending: queue().length };
      }
      var item = { type: TYPE, payload: payload, ts: stamp() };
      state.state = 'sending'; state.error = '';
      return post(item).then(function () {
        markSent(fp);
        dropQueued(fp);
        state.mode = 'sheet'; state.state = 'ok';
        return { ok: true, mode: 'sheet', pending: queue().length };
      }).catch(function (e) {
        state.mode = 'sheet'; state.state = 'fail';
        state.error = String((e && e.message) || e);
        enqueue(payload, fp);
        return { ok: false, mode: 'fail', error: state.error, pending: queue().length };
      });
    });
  }

  /* ---------- 대기열 다시 보내기 ---------- */
  function flush() {
    return loadConfig().then(function () {
      if (!state.endpoint) {
        state.mode = 'local';
        return { ok: false, mode: 'local', pending: queue().length };
      }
      var list = queue();
      if (!list.length) {
        if (state.state !== 'ok' && state.state !== 'dup') state.state = 'idle';
        return { ok: true, mode: state.state === 'dup' ? 'dup' : 'sheet', pending: 0 };
      }
      var item = list[0];
      if (sentList().indexOf(item.fp) >= 0) {   /* 이미 보낸 것이 대기열에 남아 있으면 버린다 */
        dropQueued(item.fp);
        return flush();
      }
      state.state = 'sending';
      return post(item).then(function () {
        markSent(item.fp);
        dropQueued(item.fp);
        state.mode = 'sheet'; state.state = 'ok'; state.error = '';
        return flush();
      }).catch(function (e) {
        state.mode = 'sheet'; state.state = 'fail';
        state.error = String((e && e.message) || e);
        return { ok: false, mode: 'fail', error: state.error, pending: queue().length };
      });
    });
  }

  /* ---------- 화면에 보여 줄 말 ---------- */
  function text(res) {
    if (!res) return '저장 상태를 확인하지 못했어요. 아래 ‘응답 내용 복사’·‘JSON 저장’을 써 주세요.';
    if (res.mode === 'local') return '지금은 이 브라우저에만 남겨 두었어요. (구글시트 저장 주소가 설정되지 않았습니다)';
    if (res.mode === 'dup') return '이미 저장된 응답이에요. 내용을 고쳐 다시 완료하면 새 응답으로 저장됩니다.';
    if (res.mode === 'fail') return '자동 저장이 지금은 안 됩니다. 응답은 이 브라우저에 남아 있어요. 잠시 뒤 [다시 저장]을 눌러 주세요.';
    if (res.ok) return '구글시트에 자동 저장되었습니다.';
    return '저장하지 못했어요. [다시 저장]을 눌러 주세요.';
  }
  function cssClass(res) {
    if (!res) return 'fail';
    if (res.mode === 'fail') return 'fail';
    if (res.ok && res.mode === 'sheet') return 'ok';
    if (res.mode === 'dup' || res.mode === 'local') return 'dup';
    return 'fail';
  }

  return {
    submit: submit,
    flush: flush,
    loadConfig: loadConfig,
    respondentId: respondentId,
    text: text,
    cssClass: cssClass,
    status: function () {
      return { mode: state.mode, state: state.state, error: state.error,
               endpoint: state.endpoint, pending: queue().length, sent: sentList().length };
    }
  };
})();
