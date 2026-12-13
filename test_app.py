"""있을지도 생활지도(index.html) Playwright 전수 테스트.

실행
    LD_LIBRARY_PATH=/workspace/.browser-libs python3 test_app.py                # 로컬 서버
    BASE=https://jurinwiz-cell.github.io/issuljido/ python3 test_app.py --live  # 배포본

검증 범위
  ① 구조·브랜딩(해봄 요소 제거, 있을지도 통일) ② 분야/동네/세부/검색/정렬 필터
  ③ 지도 3단계(카카오 → 기본 도로지도 Leaflet → 동 SVG) ④ 카드·상세 모달·전화/카카오 링크
  ⑤ 정보 보완·제보 폼(모달 프리필, 저장, JSON 내보내기) ⑥ 모바일 레이아웃 ⑦ 콘솔 오류

저장 엔드포인트는 mock_store() 로 가로챈다 — data/config.json 의 시트 웹앱이 살아 있어도
테스트가 실제 참여DB에 행을 쓰지 않는다. 실제 /exec 응답(ping·news·vote·favorite 등)은
    curl -sSL "<sheet_endpoint>?type=ping"
처럼 따로 확인한다.
"""
import asyncio
import functools
import json
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.async_api import async_playwright

OUT = os.environ.get("ISS_APP_DIR", "/workspace/issuljido")
# 스크린샷은 저장소 밖에 둘 수 있게 따로 받는다(저장소 폴더를 더럽히지 않도록).
SHOT = os.environ.get("ISS_SHOT_DIR", OUT)
LIVE = "--live" in sys.argv
BASE = os.environ.get("BASE", "https://jurinwiz-cell.github.io/issuljido/" if LIVE else "http://127.0.0.1:8814/")
URL = BASE.rstrip("/") + "/index.html"
PASS, FAIL = 0, []


def serve():
    h = functools.partial(SimpleHTTPRequestHandler, directory=OUT)
    s = ThreadingHTTPServer(("127.0.0.1", 8814), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()


def ok(name, cond, extra=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS " + name + (("  [" + str(extra) + "]") if extra != "" else ""))
    else:
        FAIL.append(name)
        print("FAIL " + name + (("  [" + str(extra) + "]") if extra != "" else ""))
    return cond


def n(v):
    return int(str(v).replace(",", "").replace("곳", "").strip() or 0)


def gz(view):
    """확대 정도 — 카카오 level 과 Leaflet zoom 을 같은 방향(클수록 확대)으로."""
    return view.get("z") or 0


async def click_map_el(pg, sel, right_pad=340):
    """지도 위 배지·핀을 화면 안쪽에서 눌러 준다(스크롤·겹침 때문에 일반 click 이 막힐 때)."""
    return await pg.evaluate("""(a) => {
      const els = [...document.querySelectorAll(a.sel)];
      for (const el of els) {
        const b = el.getBoundingClientRect();
        if (b.top > 145 && b.bottom < innerHeight - 100 && b.left > 145 && b.right < innerWidth - a.pad) {
          (el.closest('.leaflet-marker-icon') || el).click();
          return { n: els.length, box: [Math.round(b.left), Math.round(b.top)] };
        }
      }
      return { n: els.length, clicked: false };
    }""", {"sel": sel, "pad": right_pad})


async def wait_map(pg, ms=12000):
    await pg.wait_for_function(
        "window.__ISSULJIDO_APP__ && ['kakao','leaf','svg'].includes(window.__ISSULJIDO_APP__.mapMode())",
        timeout=ms)
    await pg.wait_for_timeout(900)


async def mock_store(ctx):
    """저장 엔드포인트(구글 시트 웹앱)를 가로채 실제 참여DB에 쓰지 않게 한다.

    data/config.json 에 sheet_endpoint 가 들어간 뒤로는 화면 조작만으로도 실제 시트에
    행이 쌓인다. 테스트는 언제나 빈 응답을 돌려주는 가짜 서버로 검증하고, 실제 응답
    확인은 curl 로 따로 한다(test_app.py 문서 참고).
    """
    async def handler(route):
        if route.request.method == "POST":
            body = '{"ok":true,"dropped":[]}'
        else:
            body = '{"ok":true,"items":[]}'
        await route.fulfill(status=200, body=body,
                            headers={"Access-Control-Allow-Origin": "*",
                                     "Content-Type": "application/json"})

    await ctx.route("https://script.google.com/**", handler)


async def reset(pg):
    await pg.evaluate("""(() => {
      const A = window.__ISSULJIDO_APP__; if (!A) return;
      Object.assign(A.state, {mine: false, cat: 'all', dong: '', sub: '', q: '', ogGroup: '', ogDong: '', ogQ: '', openOnly: false, ogStory: false, ogVerified: false, shops: false, gmoney: false});
      ['q', 'ogQ'].forEach(id => { const el = document.getElementById(id); if (el) el.value = ''; });
      ['qClear', 'ogQClear'].forEach(id => { const el = document.getElementById(id); if (el) el.classList.remove('on'); });
      A.tab(A.state.mode === 'ongage' ? 'ongage' : 'map');
    })()""")
    await pg.wait_for_timeout(300)


async def run_desktop(b):
    ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2,
                              locale="ko-KR", accept_downloads=True)
    await mock_store(ctx)
    pg = await ctx.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    await pg.goto(URL, wait_until="load")
    await wait_map(pg)

    mode = await pg.evaluate("window.__ISSULJIDO_APP__.mapMode()")
    ok("지도 엔진 결정(kakao/leaf/svg)", mode in ("kakao", "leaf", "svg"), mode)

    # ---------- 3-a) 첫 화면 = 온가게 콘텐츠 우선 ----------
    ok("탭 순서: 온가게가 첫 탭", await pg.locator(".tab").first.get_attribute("id") == "tab-ongage")
    ok("기본 진입 = 온가게 탭", await pg.locator("#tab-ongage").get_attribute("aria-selected") == "true")
    ok("기본 진입 온가게 툴바", await pg.locator("#tbOg").is_visible())
    ok("첫 화면: 설문·마크는 별도 탭(접힘)", await pg.locator("#panel-ask").is_hidden() and await pg.locator("#ogSurvey").is_hidden())
    ok("기본 진입 온가게 전용 섹션", await pg.locator("#ogSections").is_visible())
    login_res = n(await pg.locator("#resCount").inner_text())
    ok("기본 진입 목록 209곳", login_res == 209, login_res)
    ok("기본 진입 생활지도 툴바 숨김", not await pg.locator("#tbAll").is_visible())
    await pg.click("#tab-map")
    await pg.wait_for_timeout(750)

    # ---------- 구조·브랜딩 ----------
    body = await pg.locator("body").inner_text()
    ok("타이틀 '온가게 이쓸지도'", "온가게 이쓸지도" in await pg.title())
    ok("부제 = 생활지도", "생활지도" in body)
    ok("해봄 스냅샷 배지 제거", "해봄 스냅샷" not in body)
    ok("실시간 확인 버튼 제거", await pg.locator("#liveBtn").count() == 0)
    ok("시민 문제 탭 제거", "시민 문제" not in body)
    ok("푸터 출처 표기", "카카오맵 로컬" in body and "이웃 제보" in body)
    ok("전체 장소 1,421", "1,421" in body, body[:80].replace("\n", " "))

    # ---------- 1) 설명·안내 펴고접기 + 버튼 성격 3종 ----------
    disc_count = await pg.locator("details.disc").count()
    ok("설명 펴고접기 8개 이상", disc_count >= 8, disc_count)
    for kind, label in (("info", "가치·소개"), ("guide", "이용·제보 안내"), ("notice", "시험운영·데이터 참고")):
        cnt = await pg.locator('details.disc[data-kind="%s"]' % kind).count()
        ok("설명 성격 '%s' 2개 이상" % label, cnt >= 2, cnt)
        first_txt = await pg.locator('details.disc[data-kind="%s"]' % kind).first.inner_text()
        ok("성격 라벨 '%s'" % label, label in first_txt, first_txt[:40])
    ok("설명은 기본 접힘", await pg.locator("details.disc[open]").count() == 0)
    ok("설명 버튼 범례 3종", await pg.locator("#discLegend .is-static").count() == 3)
    ds = await pg.evaluate("""(() => {
      const g = s => { const el = document.querySelector(s); if (!el) return null;
        const cs = getComputedStyle(el); return {r: cs.borderRadius, st: cs.borderStyle, bg: cs.backgroundColor}; };
      return {info: g('#ogLeadDisc > summary'), guide: g('#ogSurveyDisc > summary'), notice: g('#mapNoteDisc > summary')};
    })()""")
    ok("가치·소개 = 둥근 알약형", ds["info"] is not None and float(ds["info"]["r"].replace("px", "")) >= 50, ds["info"])
    ok("이용 안내 = 각진 점선형", ds["guide"] is not None and ds["guide"]["st"] == "dashed" and float(ds["guide"]["r"].replace("px", "")) < 20, ds["guide"])
    ok("시험운영 = 주황 배지형", ds["notice"] is not None and ds["info"] is not None
       and ds["notice"]["bg"] not in ("rgba(0, 0, 0, 0)", "transparent")
       and ds["notice"]["r"] != ds["info"]["r"], ds["notice"])
    await pg.locator("#mapNoteDisc summary").click()
    await pg.wait_for_timeout(250)
    ok("지도 안내 펼침", "공익·필수 거점" in await pg.locator("#mapNoteDisc").inner_text()
       and "광명사랑화폐 가맹점" in await pg.locator("#mapNoteDisc").inner_text())
    await pg.locator("#mapNoteDisc summary").click()
    await pg.wait_for_timeout(200)

    # ---------- 필터 칩 ----------
    chips = await pg.locator("#catChips .chip").count()
    ok("분야 칩 6개(전체 포함)", chips == 6, chips)
    labels = await pg.locator("#catChips .chip").all_inner_texts()
    for need in ("전체", "건강·의료", "돌봄", "집수리·청소", "동네가게", "사경단체"):
        ok("칩 '" + need + "'", any(need in x for x in labels))

    ok("동 선택 20개(전체+19동)", await pg.locator("#dongSel option").count() == 20,
       await pg.locator("#dongSel option").count())
    ok("세부 분류 옵션 존재", await pg.locator("#subSel option").count() > 10)

    total = n(await pg.locator("#resCount").inner_text())
    ok("결과 수 1,013 (기본 범위)", total == 1013, total)
    ok("카드 렌더(1페이지)", await pg.locator(".pcard").count() == 40)
    # 2026-12-14부터 지도 옆 목록은 ‘이야기’ 탭이 기본이라, 가게 목록 검사 전에 목록 탭을 연다.
    if await pg.locator("#listTabShops").count():
        await pg.click("#listTabShops")
        await pg.wait_for_timeout(300)
    ok("더 보기 버튼", await pg.locator("#moreBtn").is_visible())

    # ---------- 지도 ----------
    if mode == "kakao":
        ok("카카오맵 컨테이너", await pg.locator("#kakaoMap div").count() > 0)
        mk = await pg.evaluate("window.__ISSULJIDO_APP__.markerCount()")
        ok("카카오 마커 생성", mk > 1000, mk)
    elif mode == "leaf":
        ok("기본 도로지도 타일", await pg.locator("#kakaoMap .leaflet-tile").count() > 0,
           await pg.locator("#kakaoMap .leaflet-tile").count())
        ok("OSM 저작자 표기", "OpenStreetMap" in await pg.locator("#kakaoMap .leaflet-control-attribution").inner_text())
        ok("기본 지도 캔버스 마커", await pg.locator("#kakaoMap canvas").count() > 0)
    else:
        ok("동 지도 폴백 표시", await pg.locator("#mapFallback.on").count() == 1)
        ok("동 지도 19개", await pg.locator("#mapSvg .dong").count() == 19)
    ok("지도 범례 5분야", await pg.locator("#mapLegend span").count() >= 5)

    # ---------- 2) 지도 마커: 아이콘(대분류) + 색(상세구분) ----------
    ok("범례: 대분류 아이콘 5종", await pg.locator("#mapLegend .lg-ico").count() >= 5,
       await pg.locator("#mapLegend .lg-ico").count())
    ok("범례: 상세 색상 15종 이상", await pg.locator("#mapLegend .lg-detail").count() >= 15,
       await pg.locator("#mapLegend .lg-detail").count())
    ok("범례는 펴고접기", await pg.locator("#legendDisc").count() == 1 and not await pg.locator("#legendDisc").get_attribute("open"))
    await pg.locator("#legendDisc summary").click()
    await pg.wait_for_timeout(300)
    ok("범례 상세 펼침(5분야 행)", await pg.locator("#legendDisc .lg-row").count() == 5)
    await pg.locator("#legendDisc summary").click()
    await pg.wait_for_timeout(200)
    ph = await pg.evaluate("window.__ISSULJIDO_APP__.sampleDetail('health','약국')")
    ph2 = await pg.evaluate("window.__ISSULJIDO_APP__.sampleDetail('health','치과')")
    ok("약국/치과 상세색 구분", ph["detail"]["color"] != ph2["detail"]["color"], (ph["detail"], ph2["detail"]))
    ok("건강 마커 = 십자 아이콘", "M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z" in ph["inline"])
    icons = {}
    for cat in ("health", "care", "repair", "shop", "se"):
        icons[cat] = await pg.evaluate("window.__ISSULJIDO_APP__.iconOf('%s')" % cat)
    ok("5개 대분류 아이콘 모두 다름", len(set(icons.values())) == 5)
    if mode == "leaf":
        dom = await pg.locator("#kakaoMap .mdiv svg").count()
        ok("Leaflet 마커 아이콘 표시", dom > 0, dom)
        fills = await pg.evaluate("""(() => {
          const s = new Set();
          document.querySelectorAll('#kakaoMap .mdiv circle').forEach(c => s.add(c.getAttribute('fill')));
          return [...s];
        })()""")
        ok("Leaflet 마커 상세색 6종 이상(기본 범위)", len(fills) >= 6, len(fills))
    elif mode == "kakao":
        imgs = await pg.locator("#kakaoMap img").count()
        ok("카카오 마커·묶음 이미지 생성", imgs > 5, imgs)
        srcs = await pg.evaluate("[...new Set([...document.querySelectorAll('#kakaoMap img')].map(i=>i.src))].length")
        ok("카카오 마커 아이콘·색 조합", srcs >= 8, srcs)

    # ---------- 2-b) 온가게 하트 마커 + 하트 안 업종 기호 / 돌봄 손하트 ----------
    heart = await pg.evaluate("""(() => {
      const A = window.__ISSULJIDO_APP__, D = window.__ISSULJIDO__;
      const se = D.places.filter(p => p.category === 'se');
      const out = {};
      A.ogGroups().forEach(g => {
        const p = se.find(x => ((x.og && x.og.groups) || []).length && x.og.groups[0] === g);
        out[g] = p ? A.inlineOf(p.id, 30) : '';
      });
      out.__care = A.inlineOf((D.places.find(p => p.category === 'care') || {}).id, 30);
      return out;
    })()""")
    ok("온가게 6개 분야 모두 하트 마커", all("M15 27.4C15 27.4" in (heart.get(g) or "") for g in ("먹거리", "돌봄·건강", "교육·문화", "환경·생활", "일·디지털", "그 밖에")),
       [g for g in heart if g != "__care" and "M15 27.4C15 27.4" not in (heart.get(g) or "")])
    sig = {"먹거리": "M1.2 5.5h9.6", "돌봄·건강": 'cy="3.5"', "교육·문화": "M5.7 3.1",
           "환경·생활": "M10.5 1.5", "일·디지털": 'x="2.2" y="2.4"', "그 밖에": 'cx="2.6" cy="6"'}
    for g, s in sig.items():
        ok("하트 안 업종 기호: " + g, s in (heart.get(g) or ""), (heart.get(g) or "")[-160:])
    ok("업종별 하트 마커 6종 모두 다름", len({heart.get(g) for g in sig}) == 6)
    ok("돌봄 마커 = 원 + 손하트", "M3.3 10.9" in (heart.get("__care") or "") and "M15 27.4C15 27.4" not in (heart.get("__care") or ""))
    icons2 = await pg.evaluate("({care: window.__ISSULJIDO_APP__.iconOf('care'), se: window.__ISSULJIDO_APP__.iconOf('se')})")
    ok("돌봄 아이콘 ≠ 온가게 하트", icons2["care"] != icons2["se"] and "M15 27.4" in icons2["se"])
    ok("분야 이모지: 온가게 ❤️ · 돌봄 🫶",
       await pg.evaluate("window.__ISSULJIDO_APP__.catOrder() && document.querySelector('#catChips [data-cat=\"se\"]').textContent.indexOf('❤️') >= 0 && document.querySelector('#catChips [data-cat=\"care\"]').textContent.indexOf('🫶') >= 0"))
    await pg.locator("#legendDisc summary").click()
    await pg.wait_for_timeout(300)
    ok("범례: 온가게 업종 하트 6개", await pg.locator("#mapLegend .lg-detail--heart").count() == 6,
       await pg.locator("#mapLegend .lg-detail--heart").count())
    ltxt = await pg.locator("#legendDisc").inner_text()
    ok("범례 안내: 하트 안쪽 기호 = 업종", "안쪽 기호 = 업종" in ltxt and "손하트" in ltxt)
    await pg.locator("#legendDisc summary").click()
    await pg.wait_for_timeout(200)
    await pg.screenshot(path=f"{SHOT}/shot-desktop-heart-markers.png")

    # ---------- 2-c) 대시보드 숫자 박스 → 바로 필터 ----------
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(700)
    ok("상단 KPI 숫자 박스 3개(버튼)", await pg.locator("#ogStats button.og-stat").count() == 3)
    ok("온가게 분야별 숫자 박스 6개", await pg.locator("#ogFieldStats .og-field").count() == 6,
       await pg.locator("#ogFieldStats .og-field").count())
    await pg.click('#ogStats [data-kpi="story"]')
    await pg.wait_for_timeout(1200)
    ok("KPI '올라온 이야기' → 온가게 탭", await pg.locator("#tab-ongage").get_attribute("aria-selected") == "true")
    ok("KPI '올라온 이야기' → 11곳", n(await pg.locator("#resCount").inner_text()) == 11, await pg.locator("#resCount").inner_text())
    ok("KPI '올라온 이야기' 필터 태그", "이야기 있는 곳" in await pg.locator("#filterTags").inner_text())
    ok("KPI 활성 표시", await pg.locator('#ogStats [data-kpi="story"]').get_attribute("aria-pressed") == "true")
    ok("클릭 뒤 지도·목록이 화면에", await pg.evaluate("(() => { const r = document.querySelector('#mapLayout').getBoundingClientRect(); return r.top < window.innerHeight && r.bottom > 40; })()"))
    await pg.click('#ogStats [data-kpi="story"]')
    await pg.wait_for_timeout(1000)
    ok("같은 박스 다시 → 온가게 209", n(await pg.locator("#resCount").inner_text()) == 209,
       await pg.locator("#resCount").inner_text())
    await pg.click('#ogStats [data-kpi="verified"]')
    await pg.wait_for_timeout(1100)
    ok("KPI '위치 확인' → 137곳", n(await pg.locator("#resCount").inner_text()) == 137,
       await pg.locator("#resCount").inner_text())
    await pg.click('#ogStats [data-kpi="verified"]')
    await pg.wait_for_timeout(900)
    ok("KPI '위치 확인' 다시 → 209곳", n(await pg.locator("#resCount").inner_text()) == 209,
       await pg.locator("#resCount").inner_text())
    await pg.click('#ogFieldStats [data-kpi-group="교육·문화"]')
    await pg.wait_for_timeout(1000)
    ok("분야 숫자 박스 → 그 분야만", await pg.evaluate("window.__ISSULJIDO_APP__.state.ogGroup") == "교육·문화"
       and 0 < n(await pg.locator("#resCount").inner_text()) < 209)
    ok("분야 박스 활성 표시", await pg.get_attribute('#ogFieldStats [data-kpi-group="교육·문화"]', "aria-pressed") == "true")
    ok("분야 필터 태그", "교육·문화" in await pg.locator("#filterTags").inner_text())
    await pg.screenshot(path=f"{SHOT}/shot-desktop-field-kpi.png")
    await pg.click('#ogFieldStats [data-kpi-group="교육·문화"]')
    await pg.wait_for_timeout(900)
    ok("분야 박스 다시 → 209곳", n(await pg.locator("#resCount").inner_text()) == 209,
       await pg.locator("#resCount").inner_text())
    await pg.click('#ogStats [data-kpi="og"]')
    await pg.wait_for_timeout(1100)
    ok("KPI '온가게' → 온가게 209", await pg.locator("#tab-ongage").get_attribute("aria-selected") == "true"
       and n(await pg.locator("#resCount").inner_text()) == 209)
    await pg.click("#tab-map")
    await pg.wait_for_timeout(700)

    # ---------- 2-d) 광명사랑화폐 가맹점 연결 ----------
    st = await pg.evaluate("window.__ISSULJIDO_APP__.gmoney()")
    ok("광명사랑화폐 자료 있음", bool(st["available"]) and st["total"] > 6000, st)
    ok("광명사랑화폐 확실 매칭 500곳 이상", st["matched"] > 500, st["matched"])
    ok("광명사랑화폐 확인 필요 표시 있음", st["ambiguous"] > 0, st["ambiguous"])
    ok("광명사랑화폐 필터 칩 보임", await pg.locator("#gmoneyBtn").is_visible())
    await pg.click("#gmoneyBtn")
    await pg.wait_for_timeout(1600)
    gm = await pg.evaluate("window.__ISSULJIDO_APP__.gmoney()")
    ok("광명사랑화폐 필터 켜짐", gm["on"])
    ok("광명사랑화폐 필터 결과 = 확실 매칭", n(await pg.locator("#resCount").inner_text()) == st["matched"],
       await pg.locator("#resCount").inner_text())
    ok("광명사랑화폐 가맹점 배지", await pg.locator(".pcard .badge.gmoney").count() > 0)
    ok("광명사랑화폐 지도 레이어 점", gm["loaded"] and gm["dots"] > 0, gm["dots"])

    # ---------- 2-e) 가맹점 지도 = 핀·숫자 클러스터 ----------
    await pg.evaluate("document.querySelector('.kakao-wrap').scrollIntoView({block:'center'})")
    await pg.wait_for_timeout(450)
    ok("가맹점 숫자 클러스터 배지", await pg.locator("#kakaoMap .gmcl").count() > 0,
       await pg.locator("#kakaoMap .gmcl").count())
    ok("가맹점 레이어는 화면에 보이는 만큼만(400 미만)", 0 < gm["dots"] < 400, gm["dots"])
    ok("가맹점 레이어 다시 그리기 250ms 이내", 0 <= gm["ms"] < 250, gm["ms"])
    ok("가맹점 레이어를 켜면 기존 장소 핀은 쉼", await pg.evaluate("window.__ISSULJIDO_APP__.markerCount()") == 0,
       await pg.evaluate("window.__ISSULJIDO_APP__.markerCount()"))
    v0 = await pg.evaluate("window.__ISSULJIDO_APP__.mapView()")
    clk = await click_map_el(pg, "#kakaoMap .gmcl")
    await pg.wait_for_timeout(1500)
    v1 = await pg.evaluate("window.__ISSULJIDO_APP__.mapView()")
    ok("클러스터 배지를 누르면 확대", gz(v1) > gz(v0), (gz(v0), gz(v1), clk))
    for _ in range(3):
        if await pg.locator("#kakaoMap .gmpin, #kakaoMap .gmpin-leaf").count() > 0:
            break
        await click_map_el(pg, "#kakaoMap .gmcl")
        await pg.wait_for_timeout(1400)
    ok("확대하면 개별 가맹점 핀", await pg.locator("#kakaoMap .gmpin, #kakaoMap .gmpin-leaf").count() > 0,
       await pg.locator("#kakaoMap .gmpin, #kakaoMap .gmpin-leaf").count())
    hit = await click_map_el(pg, "#kakaoMap .gmpin, #kakaoMap .gmpin-leaf")
    await pg.wait_for_timeout(800)
    bub = pg.locator("#kakaoMap .gmbub")
    ok("가맹점 핀을 누르면 말풍선", bool(hit.get("clicked", hit.get("n"))) and await bub.count() > 0, hit)
    btxt = (await bub.first.inner_text()) if await bub.count() else ""
    ok("말풍선에 상호·업종·주소", "💳" in btxt and "경기 광명시" in btxt, btxt[:70])
    ok("확대해도 가맹점 레이어는 400 미만", (await pg.evaluate("window.__ISSULJIDO_APP__.gmoney()"))["dots"] < 400,
       (await pg.evaluate("window.__ISSULJIDO_APP__.gmoney()"))["dots"])
    await pg.keyboard.press("Escape")
    await pg.wait_for_timeout(350)
    await pg.click("#gmoneyBtn")
    await pg.wait_for_timeout(900)
    ok("광명사랑화폐 필터 꺼짐", not (await pg.evaluate("window.__ISSULJIDO_APP__.gmoney()"))["on"])
    # 확인 필요(애매) 표시 — 합치지 않고 표시만 한다.
    await pg.fill("#q", "봄약국")
    await pg.wait_for_timeout(900)
    ok("확인 필요 배지 표시", await pg.locator(".pcard .badge.gmoney-q").count() >= 1,
       await pg.locator(".pcard .badge.gmoney-q").count())
    amb_card = pg.locator(".pcard:has(.badge.gmoney-q)").first
    if await amb_card.count():
        # 2026-12-14부터 목록 기본 탭은 ‘이야기’ — apply() 가 탭을 되돌려 카드 목록이 숨는다.
        if await pg.locator("#listTabShops").count() and not await pg.locator("#cardList").is_visible():
            await pg.click("#listTabShops")
            await pg.wait_for_timeout(400)
        await amb_card.click()
        await pg.wait_for_timeout(500)
        body_m = await pg.locator("#modal").inner_text()
        ok("확인 필요 상세 안내", "확인 필요" in body_m and "가맹점일 수 있지만" in body_m, body_m[:60])
        ok("확인 필요 카드는 가맹점 배지 없음", await pg.locator("#mMeta .badge.gmoney").count() == 0)
        await pg.keyboard.press("Escape")
        await pg.wait_for_timeout(400)
    await pg.fill("#q", "")
    await pg.wait_for_timeout(800)

    # ---------- 분야 필터 ----------
    await pg.locator('#catChips .chip[data-cat="health"]').click()
    await pg.wait_for_timeout(450)
    ok("건강 필터 503", n(await pg.locator("#resCount").inner_text()) == 503,
       await pg.locator("#resCount").inner_text())
    badges = await pg.locator(".pcard .badge").all_inner_texts()
    ok("건강 카드 배지", await pg.locator(".pcard .badge.health").count() == 40 and len(badges) >= 40)

    await pg.locator('#catChips .chip[data-cat="shop"]').click()
    await pg.wait_for_timeout(400)
    ok("동네가게 408", n(await pg.locator("#resCount").inner_text()) == 408)

    await pg.locator('#catChips .chip[data-cat="se"]').click()
    await pg.wait_for_timeout(400)
    ok("사경단체(온가게) 209", n(await pg.locator("#resCount").inner_text()) == 209)

    # ---------- 동네·세부 필터 ----------
    await reset(pg)
    await pg.select_option("#dongSel", "철산3동")
    await pg.wait_for_timeout(450)
    cnt = n(await pg.locator("#resCount").inner_text())
    ok("철산3동 필터", 100 < cnt < 200, cnt)
    pills = set(await pg.locator(".pcard .dong-pill").all_inner_texts())
    ok("철산3동만 표시", pills == {"철산3동"}, pills)

    subs = await pg.locator("#subSel option").all_inner_texts()
    ok("동네 선택 시 세부 분류 갱신", len(subs) > 3, len(subs))
    target = None
    for s in subs[1:6]:
        name = s.rsplit(" (", 1)[0]
        await pg.select_option("#subSel", name)
        await pg.wait_for_timeout(350)
        c2 = n(await pg.locator("#resCount").inner_text())
        if c2 > 0:
            target = name
            break
    ok("세부 분류 필터 동작", target is not None, target)

    # ---------- 검색 ----------
    await reset(pg)
    await pg.fill("#q", "치과")
    await pg.wait_for_timeout(450)
    ok("검색 '치과'", 50 < n(await pg.locator("#resCount").inner_text()) < 300,
       await pg.locator("#resCount").inner_text())
    ok("검색어 하이라이트", await pg.locator(".pcard h3 mark").count() > 0)

    await pg.fill("#q", "없는상호명zzz")
    await pg.wait_for_timeout(400)
    ok("결과 없음 안내", await pg.locator(".empty").count() == 1)
    await pg.click("#qClear")
    await pg.wait_for_timeout(400)
    after_clear = n(await pg.locator("#resCount").inner_text())
    ok("검색 지우기", after_clear == 1013, after_clear)

    # ---------- 정렬 ----------
    await pg.select_option("#sortSel", "old")
    await pg.wait_for_timeout(400)
    first_tags = await pg.locator(".pcard .tag.age").all_inner_texts()
    years = [int(t[:4]) for t in first_tags if t[:4].isdigit()]
    ok("업력순 정렬(오래된 순)", years and years[0] <= min(years), years[:3])
    await pg.select_option("#sortSel", "category")
    await pg.wait_for_timeout(300)

    # ---------- 3) 온가게 우선 정렬 · 반응량 칩 정렬 · 고정 핀 ----------
    await reset(pg)
    firsts = await pg.evaluate("[...document.querySelectorAll('.pcard')].map(c => (c.querySelector('.badge')||{}).className || '')")
    ok("통합 정렬: 1페이지 40곳 모두 온가게", len(firsts) == 40 and all("se" in x for x in firsts), firsts[:3])
    order = await pg.evaluate("window.__ISSULJIDO_APP__.chipOrder('cat')")
    reacts = [await pg.evaluate("window.__ISSULJIDO_APP__.reactionOf('cat','%s')" % k) for k in order]
    ok("칩 반응순 자동 정렬", reacts == sorted(reacts, reverse=True), (order, reacts))
    ok("반응 1위 = 온가게 칩", order[0] == "se", order)
    await pg.locator('#catChips [data-pin-kind="cat"][data-pin="health"]').click()
    await pg.wait_for_timeout(320)
    first_cat = await pg.evaluate("document.querySelector('#catChips .chip[data-cat]:not([data-cat=all])').dataset.cat")
    ok("건강 고정 → 반응순보다 우선", first_cat == "health", first_cat)
    ok("고정 핀 표시", await pg.locator('#catChips .chip-pin[aria-pressed="true"]').count() >= 1)
    await pg.locator('#catChips [data-pin-kind="cat"][data-pin="health"]').click()
    await pg.wait_for_timeout(320)
    ok("고정 해제 → 반응순 복귀", await pg.evaluate("document.querySelector('#catChips .chip[data-cat]:not([data-cat=all])').dataset.cat") == "se")
    await pg.select_option("#catSortSel", "count")
    await pg.wait_for_timeout(320)
    ok("가게수순: 건강 칩이 1위", await pg.evaluate("document.querySelector('#catChips .chip[data-cat]:not([data-cat=all])').dataset.cat") == "health")
    await pg.select_option("#catSortSel", "base")
    await pg.wait_for_timeout(300)
    ok("기본순: 온가게 칩이 맨 앞", await pg.evaluate("document.querySelector('#catChips .chip[data-cat]:not([data-cat=all])').dataset.cat") == "se")
    await pg.select_option("#catSortSel", "react")
    await pg.wait_for_timeout(250)
    before = await pg.evaluate("window.__ISSULJIDO_APP__.reactionOf('cat','care')")
    for _ in range(3):
        await pg.locator('#catChips .chip[data-cat="care"]').click()
        await pg.wait_for_timeout(260)
    after = await pg.evaluate("window.__ISSULJIDO_APP__.reactionOf('cat','care')")
    ok("사용자 반응 누적(조회·클릭)", after > before, (before, after))
    stored = await pg.evaluate("JSON.parse(localStorage.getItem('issuljido.react.v1')||'{}')['c:care'] || 0")
    ok("반응 localStorage 저장", stored >= 6, stored)
    await reset(pg)

    # ---------- 카드 상세 ----------
    await pg.locator('#catChips .chip[data-cat="health"]').click()
    await pg.wait_for_timeout(500)
    card = pg.locator(".pcard").filter(has=pg.locator(".tag.age")).filter(has_text="광명시").first
    name = await card.locator("h3").inner_text()
    await card.click()
    await pg.wait_for_timeout(400)
    ok("상세 모달 열림", await pg.locator("#modal").is_visible())
    ok("모달 제목 = 카드 상호", (await pg.locator("#mTitle").inner_text()).strip() == name.strip())
    mbody = await pg.locator("#mBody").inner_text()
    ok("모달 주소", "광명시" in mbody)
    ok("모달 개업일 라벨", "인허가일" in mbody)
    ok("모달 길찾기 링크", "map.kakao.com/link/to" in await pg.locator("#mBody").inner_html())
    ok("모달 제보 버튼", await pg.locator("#mReport").is_visible())
    await pg.screenshot(path=f"{SHOT}/shot-desktop-modal.png")
    await pg.click("#mClose")
    await pg.wait_for_timeout(250)

    # 전화 링크가 있는 카드 찾기
    telcard = pg.locator(".pcard").filter(has=pg.locator('a[href^="tel:"]')).first
    if await telcard.count():
        await telcard.click()
        await pg.wait_for_timeout(350)
        ok("전화 tel: 링크", await pg.locator('#mBody a[href^="tel:"]').count() == 1)
        await pg.click("#mClose")
        await pg.wait_for_timeout(200)
    else:
        ok("전화 tel: 링크", False, "전화 있는 카드 없음")

    await pg.screenshot(path=f"{SHOT}/preview-desktop.png")

    # ---------- 제보(모달 프리필 → 저장) ----------
    await pg.locator(".pcard").filter(has_text="광명시").first.click()
    await pg.wait_for_timeout(300)
    mname = (await pg.locator("#mTitle").inner_text()).strip()
    await pg.click("#mReport")
    await pg.wait_for_timeout(600)
    ok("제보 탭 전환", await pg.locator("#panel-report").is_visible())
    ok("상호 프리필", (await pg.input_value("#rName")) == mname, await pg.input_value("#rName"))
    ok("주소 프리필", "광명시" in await pg.input_value("#rAddr"))
    ok("동네 프리필", (await pg.input_value("#rDong")) != "")

    await pg.fill("#rText", "주민이 확인한 곳입니다. 주말에도 문을 엽니다.")
    await pg.fill("#rFeat", "주말진료, 광명사랑화폐")
    await pg.fill("#rOpened", "2012-04")
    await pg.check("#rAgree")
    await pg.click("#reportForm button[type=submit]")
    await pg.wait_for_timeout(500)
    ok("제보 저장", (await pg.locator("#repCount").inner_text()) == "1")
    ok("제보 목록 카드", await pg.locator(".rep").count() == 1)
    rep = await pg.locator(".rep").first.inner_text()
    ok("제보 특징 태그", "주말진료" in rep)
    ok("제보 개업일", "2012-04" in rep)

    async with pg.expect_download() as dl:
        await pg.click("#exportBtn")
    d = await dl.value
    ok("제보 JSON 내보내기", d.suggested_filename.endswith(".json"), d.suggested_filename)
    await pg.screenshot(path=f"{SHOT}/shot-desktop-report.png")

    # 잘못된 입력 검증
    await pg.fill("#rName", "")
    await pg.fill("#rText", "")
    await pg.click("#reportForm button[type=submit]")
    await pg.wait_for_timeout(300)
    ok("필수값 검증", await pg.locator("#fName.invalid").count() == 1)

    # ---------- 온가게 탭 ----------
    await reset(pg)
    ok("온가게 탭 존재", await pg.locator("#tab-ongage").is_visible())
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(650)
    ok("온가게 탭 전환", await pg.locator("#tbOg").is_visible() and not await pg.locator("#tbAll").is_visible())
    ok("온가게 전용 섹션", await pg.locator("#ogSections").is_visible())
    og_total = n(await pg.locator("#resCount").inner_text())
    ok("온가게 목록 209곳", og_total == 209, og_total)
    ochips = await pg.locator("#ogChips .chip").count()
    ok("생활 분야 칩 7개(전체+6)", ochips == 7, ochips)
    olabels = await pg.locator("#ogChips .chip").all_inner_texts()
    for need in ("전체", "먹거리", "돌봄·건강", "교육·문화", "환경·생활", "일·디지털", "그 밖에"):
        ok("생활 분야 '" + need + "'", any(need in x for x in olabels))
    ogcard = await pg.locator(".pcard").first.inner_text()
    ok("온가게 카드 배지", "온가게" in ogcard, ogcard.split("\n")[:3])
    ok("온가게 카드 분야", any(g in ogcard for g in ("먹거리", "돌봄·건강", "교육·문화", "환경·생활", "일·디지털", "그 밖에")))

    # 생활 분야 칩: 반응량 순서 + 고정
    og_order = await pg.evaluate("window.__ISSULJIDO_APP__.chipOrder('og')")
    og_reacts = [await pg.evaluate("window.__ISSULJIDO_APP__.reactionOf('og','%s')" % g) for g in og_order]
    ok("온가게 분야 칩 반응순 정렬", og_reacts == sorted(og_reacts, reverse=True), (og_order[:3], og_reacts[:3]))
    await pg.locator('#ogChips [data-pin-kind="og"][data-pin="교육·문화"]').click()
    await pg.wait_for_timeout(350)
    ok("생활 분야 고정 → 맨 앞",
       await pg.evaluate("document.querySelector('#ogChips .chip[data-og]:not([data-og=all])').dataset.og") == "교육·문화")

    # 분야 필터
    counts = {}
    for g in ("먹거리", "돌봄·건강", "교육·문화", "환경·생활", "일·디지털", "그 밖에"):
        await pg.locator('#ogChips .chip[data-og="' + g + '"]').click()
        await pg.wait_for_timeout(320)
        counts[g] = n(await pg.locator("#resCount").inner_text())
        if g == "교육·문화":
            tags = await pg.locator(".pcard .og-grp").all_inner_texts()
            ok("교육·문화 필터 결과", counts[g] > 20 and tags and any("교육·문화" in t for t in tags), counts[g])
    ok("6개 분야 결과 모두 있음", all(v > 0 for v in counts.values()), counts)
    ok("분야 합계 >= 전체", sum(counts.values()) >= og_total, (sum(counts.values()), og_total))
    await pg.locator('#ogChips .chip[data-og="all"]').click()
    await pg.wait_for_timeout(300)

    # 검색·동네
    await pg.fill("#ogQ", "도시락")
    await pg.wait_for_timeout(350)
    ok("온가게 검색 '도시락'", 0 < n(await pg.locator("#resCount").inner_text()) < 60,
       await pg.locator("#resCount").inner_text())
    await pg.click("#ogQClear")
    await pg.wait_for_timeout(300)
    await pg.select_option("#ogDongSel", "소하2동")
    await pg.wait_for_timeout(350)
    pills = set(await pg.locator(".pcard .dong-pill").all_inner_texts())
    ok("온가게 동네 필터", pills == {"소하2동"}, pills)
    await pg.click("#ogResetBtn")
    await pg.wait_for_timeout(300)

    # 상세 모달
    await pg.locator(".pcard").first.click()
    await pg.wait_for_timeout(400)
    mbody = await pg.locator("#mBody").inner_text()
    ok("온가게 모달 배지", "온가게" in await pg.locator("#mMeta").inner_text())
    ok("모달 '어떤 온가게인가요'", "어떤 온가게인가요" in mbody)
    ok("모달 '온가게 이야기'", "온가게 이야기" in mbody)
    ok("모달 출처", "해봄" in mbody or "협동조합 설립" in mbody or "생활지도에서 모은" in mbody)
    await pg.screenshot(path=f"{SHOT}/shot-desktop-ongage-modal.png")
    await pg.click("#mClose")
    await pg.wait_for_timeout(250)

    # ---------- 이야기·소식 탭 (독립 탭으로 분리) ----------
    await pg.click("#tab-stories")
    await pg.wait_for_timeout(650)
    ok("이야기·소식 탭 열림", await pg.locator("#panel-stories").is_visible()
       and not await pg.locator("#panel-map").is_visible())
    ok("탭 이름 = 이야기·소식", "이야기·소식" in (await pg.locator("#tab-stories").inner_text()))
    ok("온가게 탭에는 이야기·소식 카드 없음",
       await pg.locator("#ogSections #ogStories").count() == 0
       and await pg.locator("#ogSections #ogNews").count() == 0)
    ok("온가게 탭에 이야기·소식 안내 카드", await pg.locator("#ogStoriesCta").count() == 1)
    draw = await pg.locator("#ogDrawBanner").inner_text()
    ok("이야기 탭 기프티콘 선착순 20명 안내", "선착순 20명" in draw and "연락처" in draw, draw[:50])
    ok("이야기 카드 헤더 선착순 배지", await pg.locator(".og-card .gift-mini").count() >= 1)
    tpos = await pg.evaluate("Math.round(document.querySelector('#ogStories').getBoundingClientRect().top)")
    ok("탭을 누르면 첫 화면에서 바로 이야기", 0 < tpos < 900, tpos)
    npos = await pg.evaluate("Math.round(document.querySelector('#ogNews').getBoundingClientRect().top)")
    ok("첫 화면에 오늘 소식도 함께", 0 < npos < 1600, npos)

    # 이야기 모음
    stories = await pg.locator("#ogStories .qcard").count()
    ok("온가게 이야기 카드 10건 이상", stories >= 10, stories)
    ex_n = await pg.locator("#ogStoryGuide .ex-card").count()
    ok("예시 카드 슬라이더 5장 이상", ex_n >= 5, ex_n)
    ok("예시 카드에 AI 그림", await pg.locator("#ogStoryGuide .ex-card .ex-img").count() >= 5,
       await pg.locator("#ogStoryGuide .ex-card .ex-img").count())
    ok("예시 카드 1장만 보임", await pg.locator("#ogStoryGuide .ex-card:not([hidden])").count() == 1)
    ok("예시 넘김 표시 1 / n", (await pg.locator("#exCount").inner_text()).strip() == f"1 / {ex_n}",
       await pg.locator("#exCount").inner_text())
    await pg.click("#exNext")
    await pg.wait_for_timeout(300)
    ok("다음 예시로 넘김", (await pg.locator("#exCount").inner_text()).strip() == f"2 / {ex_n}",
       await pg.locator("#exCount").inner_text())
    await pg.click("#exPrev")
    await pg.wait_for_timeout(250)
    ok("예시 카드 앞으로", (await pg.locator("#exCount").inner_text()).strip() == f"1 / {ex_n}",
       await pg.locator("#exCount").inner_text())
    ok("JS 예시 카드 중복 없음", await pg.locator("#ogStories .scard.is-ex").count() == 0)
    first_story = await pg.locator("#ogStories .qcard").first.inner_text()
    await pg.locator("#ogStories .qcard").first.click()
    await pg.wait_for_timeout(400)
    ok("이야기 카드 → 상세", await pg.locator("#modal").is_visible())
    ok("이야기 상세 내용", first_story.strip().split("\n")[0].strip("“\"")[:6] in await pg.locator("#mBody").inner_text(), first_story[:24])
    await pg.click("#mClose")
    await pg.wait_for_timeout(250)

    # 사장님 3문항 폼 (기프티콘 선착순 연락처 안내 포함) — '이야기 보내기' 탭
    await pg.click("#exTabForm")
    await pg.wait_for_timeout(350)
    ok("이야기 보내기 탭 열림", await pg.locator("#ogStoryFormWrap").is_visible()
       and await pg.locator("#ogStoryGuide").is_hidden())
    ok("이야기 폼 전화번호 = 기프티콘 받을 번호", "기프티콘 받으실 전화번호" in await pg.locator("#ogStoryTel").locator("xpath=preceding-sibling::label[1]").inner_text())
    await pg.click("#exTabCards")
    await pg.wait_for_timeout(250)
    ok("예시 이야기 탭 복귀", await pg.locator("#ogStoryGuide").is_visible())

    # 오늘 소식 남기기
    await pg.locator("#ogNewsFormWrap summary").click()
    await pg.wait_for_timeout(250)
    await pg.fill("#ogNewsPlace", "해봄 협동조합")
    await pg.select_option("#ogNewsKind", label="오늘 마감·품절")
    await pg.fill("#ogNewsText", "오늘 도시락은 모두 나갔습니다. 내일 오전에 다시 만나요.")
    await pg.check("#ogNewsAgree")
    await pg.click("#ogNewsForm button[type=submit]")
    await pg.wait_for_timeout(500)
    ok("소식 남기기 저장", (await pg.locator("#ogNewsCnt").inner_text()) == "1건")
    ok("소식 카드 내용", "내일 오전에 다시" in await pg.locator("#ogNews").inner_text())
    ok("이야기·소식 탭 배지 갱신", int(await pg.locator("#tabStoryNum").inner_text()) >= 1)
    await pg.screenshot(path=f"{SHOT}/shot-desktop-stories.png")
    await pg.locator("#ogNews [data-ognews-del]").first.click()
    await pg.wait_for_timeout(300)
    ok("소식 삭제", (await pg.locator("#ogNewsCnt").inner_text()) == "0건")

    # ---------- 의견·설문 탭 (마크 투표 삭제) ----------
    await pg.click("#tab-ask")
    await pg.wait_for_timeout(600)
    ok("의견·설문 탭 분리", await pg.locator("#panel-ask").is_visible() and not await pg.locator("#panel-map").is_visible())
    ok("탭 이름 = 의견·설문", "의견·설문" in (await pg.locator("#tab-ask").inner_text())
       and "투표" not in (await pg.locator("#tab-ask").inner_text()))
    ok("마크 투표 카드 삭제", await pg.locator(".og-mark").count() == 0
       and await pg.locator("#markPicks").count() == 0 and await pg.locator("#markVoteBtn").count() == 0
       and await pg.locator("#askVoteChip").count() == 0)
    ok("의견·설문 탭 상태 칩", await pg.locator("#askSurveyChip").is_visible())
    ok("설문에 기프티콘 선착순 20명 안내", "선착순 20명" in await pg.locator("#ogDrawNote").inner_text())
    ok("선착순 연락처 선택 입력", await pg.locator("#ogDrawTel").is_visible())
    body_ask = await pg.locator("#panel-ask").inner_text()
    ok("의견 탭 문구에 투표 없음", "투표" not in body_ask)

    # 시민 의견(온가게 패스) + 선착순 연락처
    await pg.locator('#ogSurvey input[name="good"]').first.check()
    await pg.locator('#ogSurvey .seg label').first.click()
    await pg.wait_for_timeout(300)
    ok("패스 혜택 문항 열림", await pg.locator("#ogPassMore").is_visible())
    await pg.locator('#ogSurvey input[name="passWant"]').first.check()
    await pg.fill("#ogWish", "가게 찾기가 조금 어려웠어요. 글씨를 키워 주세요.")
    await pg.fill("#ogDrawTel", "010-0000-0000")
    await pg.click("#ogSurvey button[type=submit]")
    await pg.wait_for_timeout(500)
    ok("의견 제출 완료", await pg.locator("#ogDone").is_visible())
    ok("의견 요약", "온가게 패스" in await pg.locator("#ogSum").inner_text())
    ok("의견 요약에 선착순 연락처", "기프티콘 선착순 연락처" in await pg.locator("#ogSum").inner_text())
    async with pg.expect_download() as dl2:
        await pg.click("#ogExportBtn")
    d2 = await dl2.value
    ok("의견 JSON 내보내기", d2.suggested_filename.startswith("ongage-opinions"), d2.suggested_filename)
    await pg.screenshot(path=f"{SHOT}/preview-desktop-ongage.png", full_page=False)

    # ---------- 생활지도 기본 범위: 온가게+건강·돌봄·집수리 / 생활가게·가맹점은 옵션 ----------
    await pg.click("#tab-map")
    await pg.wait_for_timeout(750)
    base = n(await pg.locator("#resCount").inner_text())
    ok("생활지도 기본 범위 1,013곳", base == 1013, base)
    ok("기본 범위에 생활가게(shop) 없음", await pg.locator(".pcard .badge.shop").count() == 0)
    sc = await pg.evaluate("window.__ISSULJIDO_APP__.scope()")
    ok("기본 범위 = 온가게+건강·돌봄·집수리", sc["base"] == 1013 and sc["shops"] is False, sc)
    await pg.click("#shopsBtn")
    await pg.wait_for_timeout(900)
    ok("🏪 생활가게 함께 보기 → 1,421곳", n(await pg.locator("#resCount").inner_text()) == 1421,
       await pg.locator("#resCount").inner_text())
    ok("옵션 칩 활성 표시", await pg.locator("#shopsBtn").get_attribute("aria-pressed") == "true")
    ok("옵션 필터 태그", "생활가게 함께" in await pg.locator("#filterTags").inner_text())
    ok("생활가게 포함 408곳", await pg.evaluate("window.__ISSULJIDO_APP__.filtered().filter(p => p.category === 'shop').length") == 408,
       await pg.evaluate("window.__ISSULJIDO_APP__.filtered().filter(p => p.category === 'shop').length"))
    await pg.click("#shopsBtn")
    await pg.wait_for_timeout(800)
    ok("생활가게 옵션 끄면 1,013곳", n(await pg.locator("#resCount").inner_text()) == 1013,
       await pg.locator("#resCount").inner_text())
    ok("지도 안내문에 기본 범위·옵션", "기본 지도는" in (await pg.evaluate("document.querySelector('#mapNote').textContent"))
       and "광명사랑화폐 가맹점" in (await pg.evaluate("document.querySelector('#mapNote').textContent")))
    await pg.screenshot(path=f"{SHOT}/shot-desktop-map-scope.png")

    # ---------- 상단 설문안내(기프티콘) ----------
    ok("헤더 설문안내(기프티콘) 링크", await pg.locator("#hdGift").is_visible()
       and "설문안내" in (await pg.locator("#hdGift").inner_text()))
    await pg.click("#hdGift")
    await pg.wait_for_timeout(800)
    # 2026-12-13(4)부터 상단 설문안내는 모달 대신 의견·설문 탭의 기프티콘 안내로 바로 갑니다.
    ok("설문안내(기프티콘) → 의견·설문 탭", await pg.locator("#tab-ask").get_attribute("aria-selected") == "true"
       and await pg.locator("#ogDrawNote").is_visible())
    dn_txt = await pg.locator("#ogDrawNote").inner_text()
    ok("의견·설문에 선착순 20명 안내", "선착순 20명" in dn_txt, dn_txt[:60])
    ok("기프티콘 안내 모달·설문 링크 남아 있음", await pg.locator("#giftCard a[href='citizen-survey.html']").count() == 1
       and await pg.locator("#giftCard a[href='survey.html']").count() == 1)
    await pg.screenshot(path=f"{SHOT}/shot-desktop-gift-note.png")
    await pg.click("#tab-map")
    await pg.wait_for_timeout(650)

    # ---------- 4) 개인맞춤형 마이페이지 ----------
    await pg.click("#tab-my")
    await pg.wait_for_timeout(450)
    ok("마이페이지 탭 열림", await pg.locator("#panel-my").is_visible())
    ok("관심 동네 칩 19개", await pg.locator("#myDongs .my-chip").count() == 19,
       await pg.locator("#myDongs .my-chip").count())
    ok("관심 분야 칩 5개", await pg.locator("#myCats .my-chip").count() == 5)
    ok("관심 온가게 분야 6개", await pg.locator("#myGroups .my-chip").count() == 6)
    await pg.locator('[data-mydong="철산3동"]').click()
    await pg.wait_for_timeout(300)
    ok("관심 동네 선택 저장", await pg.locator('[data-mydong="철산3동"]').get_attribute("aria-pressed") == "true")
    ok("관심 저장 localStorage", "철산3동" in (await pg.evaluate("localStorage.getItem('issuljido.my.v1') || ''")))
    await pg.locator('[data-mycat="care"]').click()
    await pg.locator('[data-mygroup="돌봄·건강"]').click()
    await pg.wait_for_timeout(350)
    banner = await pg.locator("#myBanner").inner_text()
    ok("맞춤 요약 배너(동네·분야·온가게 수)", "철산3동" in banner and "추천 온가게" in banner and "돌봄" in banner, banner)
    await pg.click("#myApply")
    await pg.wait_for_timeout(900)
    ok("내 맞춤으로 지도 열림", await pg.locator("#tab-map").get_attribute("aria-selected") == "true")
    ok("내 맞춤 버튼 켜짐", await pg.locator("#mineBtn").get_attribute("aria-pressed") == "true")
    fit_n = n(await pg.locator("#resCount").inner_text())
    ok("맞춤 필터 결과 있음", fit_n >= 1, fit_n)
    pills = set(await pg.locator(".pcard .dong-pill").all_inner_texts())
    ok("맞춤: 고른 동네만", pills == {"철산3동"}, pills)
    ok("맞춤 요약 노출", await pg.locator("#mineSummary").is_visible() and "추천 온가게" in await pg.locator("#mineSummary").inner_text())
    await pg.click("#mineBtn")
    await pg.wait_for_timeout(500)
    ok("내 맞춤 끄기", await pg.locator("#mineBtn").get_attribute("aria-pressed") == "false")

    # 찜(단골) — 카드·상세 양쪽
    await reset(pg)
    await pg.wait_for_timeout(350)
    fav = pg.locator(".pcard [data-fav]").first
    fav_card = fav.locator("xpath=ancestor::article[contains(@class,'pcard')]")
    fav_name = (await fav_card.locator("h3").inner_text()).strip()
    await fav.click()
    await pg.wait_for_timeout(420)
    ok("카드 ♥ 찜 저장", await pg.locator(".pcard [data-fav]").first.get_attribute("aria-pressed") == "true")
    ok("찜 눌러도 상세 안 열림", await pg.locator("#modal").is_hidden())
    await pg.locator(".pcard h3").first.click()
    await pg.wait_for_timeout(450)
    ok("상세 단골 버튼 켜짐", await pg.locator("#mFav").get_attribute("aria-pressed") == "true")
    ok("최근 본 가게 기록", await pg.evaluate("window.__ISSULJIDO_APP__.recent().length") >= 1)
    await pg.click("#mClose")
    await pg.wait_for_timeout(300)
    await pg.click("#tab-my")
    await pg.wait_for_timeout(450)
    ok("마이페이지 찜 목록 1곳", (await pg.locator("#myFavCnt").inner_text()) == "1" and fav_name in await pg.locator("#myFavs").inner_text(), fav_name)
    ok("마이페이지 최근 본", int(await pg.locator("#myRecentCnt").inner_text()) >= 1)
    ok("마이페이지 고정 카테고리", int(await pg.locator("#myPinCnt").inner_text()) >= 1 and "교육·문화" in await pg.locator("#myPins").inner_text())
    ok("마이페이지 반응 기록", int(await pg.locator("#myActCnt").inner_text()) >= 2,
       await pg.locator("#myActs").inner_text())
    ok("반응 기록에 마크 투표 없음", "마크 투표" not in await pg.locator("#myActs").inner_text())

    # JSON 백업·복원
    async with pg.expect_download() as dl3:
        await pg.click("#myExport")
    d3 = await dl3.value
    ok("마이페이지 JSON 백업", d3.suggested_filename.startswith("issuljido-my-"), d3.suggested_filename)
    backup_path = "/tmp/issuljido-my-test.json"
    await d3.save_as(backup_path)
    await pg.set_input_files("#myImportFile", backup_path)
    await pg.wait_for_timeout(900)
    ok("마이페이지 JSON 복원", "복원" in await pg.locator("#toastTxt").inner_text())
    ok("복원 후 찜 유지", (await pg.locator("#myFavCnt").inner_text()) == "1")

    # 새로 열어도 유지
    await pg.reload(wait_until="load")
    await wait_map(pg)
    await pg.click("#tab-my")
    await pg.wait_for_timeout(500)
    ok("새로 열어도 찜 유지", (await pg.locator("#myFavCnt").inner_text()) == "1")
    ok("새로 열어도 관심 동네 유지", await pg.locator('[data-mydong="철산3동"]').get_attribute("aria-pressed") == "true")
    await pg.screenshot(path=f"{SHOT}/shot-desktop-mypage.png")

    # ---------- 5) 새 기능: 스토리 배너·예시 카드·안내판 신청 ----------
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(650)
    banner = await pg.locator(".story-banner").inner_text()
    ok("첫 화면 스토리 배너", await pg.locator(".story-banner").is_visible()
       and "함께할 온가게를 찾고 있습니다" in banner and "가게 이야기 보기" in banner)
    ok("배너 바로가기 2개", await pg.locator("#sbStory").count() == 1 and await pg.locator("#sbMap").count() == 1
       and await pg.locator("#sbSign").count() == 1)
    await pg.click("#sbStory")
    await pg.wait_for_timeout(700)
    ok("'가게 이야기 보기' → 이야기·소식 탭", await pg.locator("#tab-stories").get_attribute("aria-selected") == "true"
       and await pg.locator("#panel-stories").is_visible())
    top = await pg.evaluate("Math.round(document.querySelector('#panel-stories').getBoundingClientRect().top)")
    ok("'가게 이야기 보기' → 탭 첫 화면", -20 <= top <= 160, top)
    ok("이야기 예시 카드 슬라이더(5장 이상)", await pg.locator("#ogStoryGuide .ex-card").count() >= 5,
       await pg.locator("#ogStoryGuide .ex-card").count())
    ok("예시 뱃지 명시", await pg.locator("#ogStoryGuide .ex-tag").count() >= 5)
    guide = await pg.locator("#ogStoryGuide").inner_text()
    ok("사장님 3문항 가이드", all(k in guide for k in ("시작한 계기", "이루고 싶은 가치", "전하는 한마디")), guide[:60])
    all_guide = await pg.evaluate("document.querySelector('#ogStoryGuide').textContent")
    ok("가상 가게 예시 이름", all(x in all_guide for x in ("○○반찬 협동조합", "△△꽃집", "□□수선", "◇◇책방", "☆☆빵집")),
       all_guide[:80])
    ok("소식 예시 카드", await pg.locator("#ogNews .ncard.is-ex").count() >= 2,
       await pg.locator("#ogNews .ncard.is-ex").count())
    before_story = int((await pg.locator("#ogStoryCnt").inner_text()).replace("건", "").strip())
    await pg.click("#exTabForm")
    await pg.wait_for_timeout(350)
    await pg.fill("#ogStoryPlace", "해봄 협동조합")
    await pg.fill("#ogStoryStart", "동네에서 쓰는 물건을 고쳐 쓰는 일을 시작했습니다.")
    await pg.fill("#ogStoryValue", "버리지 않고 오래 쓰는 동네")
    await pg.fill("#ogStoryWord", "언제든 들러 주세요.")
    await pg.click("#ogStoryForm button[type=submit]")
    await pg.wait_for_timeout(350)
    ok("이야기 필수 동의 검증", await pg.locator("#ogStoryAgreeWrap.invalid").count() == 1)
    await pg.check("#ogStoryAgree")
    await pg.click("#ogStoryForm button[type=submit]")
    await pg.wait_for_timeout(450)
    ok("가게 이야기 저장", int((await pg.locator("#ogStoryCnt").inner_text()).replace("건", "").strip()) == before_story + 1,
       await pg.locator("#ogStoryCnt").inner_text())
    await pg.locator("#ogStories").scroll_into_view_if_needed()
    await pg.wait_for_timeout(300)
    ok("내가 보낸 이야기 카드", "내가 보냄" in await pg.locator("#ogStories").inner_text())

    # ---------- 안내판·QR 신청 ----------
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(650)
    await pg.click("#sbSign")
    await pg.wait_for_timeout(350)
    ok("안내판 신청 모달", await pg.locator("#signModal").is_visible())
    img_w = await pg.evaluate("(() => { const i = document.querySelector('#signCard .sign-hero img'); return i ? i.naturalWidth : 0; })()")
    ok("공식 로고 이미지 로드", img_w >= 600, img_w)
    ok("희망 형태 4종", await pg.locator("#signForm input[name=signKind]").count() == 4)
    await pg.click("#signForm button[type=submit]")
    await pg.wait_for_timeout(300)
    ok("신청 필수값 검증", await pg.locator("#fSignName.invalid").count() == 1
       and await pg.locator("#fSignTel.invalid").count() == 1)
    await pg.fill("#signName", "해봄 협동조합")
    await pg.fill("#signTel", "010-1234-5678")
    await pg.locator('#signForm input[name=signKind]').nth(0).check()
    await pg.locator('#signForm input[name=signKind]').nth(2).check()
    await pg.check("#signAgree")
    await pg.click("#signForm button[type=submit]")
    await pg.wait_for_timeout(450)
    # 2026-12-13(4)부터 의견·설문 탭의 안내판 카드(#signCnt·#signList)는 사장님 이야기 폼으로
    # 바뀌었습니다. 신청은 브라우저 기록과 확인 메시지로 확인합니다.
    ok("안내판 신청 저장", await pg.evaluate(
        "JSON.parse(localStorage.getItem('issuljido.signs.v1')||'[]').length") == 1)
    ok("신청 확인 메시지", "담당자가 확인한 뒤" in await pg.locator("#signMsg").inner_text())
    await pg.click("#signClose")
    await pg.wait_for_timeout(300)
    ok("신청 모달 닫힘", await pg.locator("#signModal").is_hidden())

    # ---------- 6) 가게주인 마이페이지 · 고객 찜 관리 ----------
    await pg.click("#tab-my")
    await pg.wait_for_timeout(450)
    ok("가게주인 모드 기본 숨김", await pg.locator("#ownerCard").is_hidden())
    await pg.click('#myModeSeg [data-my-mode="owner"]')
    await pg.wait_for_timeout(400)
    ok("가게주인 카드 열림", await pg.locator("#ownerCard").is_visible())
    ok("내 가게 선택(온가게 전부)", await pg.locator("#ownerPlace option").count() > 200,
       await pg.locator("#ownerPlace option").count())
    pid = await pg.evaluate("document.querySelector('#ownerPlace').options[1].value")
    await pg.select_option("#ownerPlace", pid)
    await pg.wait_for_timeout(400)
    ok("찜한 수 표시", int(await pg.locator("#ownerFavCnt").inner_text()) >= 1,
       await pg.locator("#ownerFavCnt").inner_text())
    ok("찜한 사람 닉네임·메모 목록", await pg.locator(".owner-fav").count() >= 1)
    ok("예시 데이터 표시", "예시" in (await pg.locator("#ownerFavHead").inner_text()) + (await pg.locator("#ownerFavList").inner_text()))
    await pg.click("label.switch .track")
    await pg.wait_for_timeout(200)
    ok("패스 토글 켜짐", await pg.evaluate("document.querySelector('#ownerPassOn').checked"))
    await pg.fill("#ownerPassBenefit", "첫 방문 10% 할인 / 무료 체험 1회")
    await pg.click("#ownerPassSave")
    await pg.wait_for_timeout(500)
    ok("패스 혜택 저장", await pg.evaluate("!!window.__ISSULJIDO_APP__.pass('%s')" % pid))
    ok("패스 저장 안내", "상세 카드" in await pg.locator("#ownerPassMsg").inner_text())
    await pg.click("#ownerPassPreview")
    await pg.wait_for_timeout(500)
    mbody2 = await pg.locator("#mBody").inner_text()
    ok("상세 카드에 패스 혜택", "온가게 패스 혜택" in mbody2 and "10%" in mbody2, mbody2[:60])
    await pg.click("#mClose")
    await pg.wait_for_timeout(250)
    ok("카드에 패스 배지", "온가게 패스" in await pg.locator("#cardList").inner_text())
    await pg.screenshot(path=f"{SHOT}/shot-desktop-owner.png")

    # 고객 모드: 찜 다중 선택 삭제 · 패스 연결
    await pg.click('#myModeSeg [data-my-mode="cust"]')
    await pg.wait_for_timeout(350)
    ok("고객 모드: 가게주인 카드 숨김", await pg.locator("#ownerCard").is_hidden())
    before_fav = int(await pg.locator("#myFavCnt").inner_text())
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(550)
    await pg.locator('.pcard [data-fav][aria-pressed="false"]').nth(0).click()
    await pg.wait_for_timeout(250)
    await pg.locator('.pcard [data-fav][aria-pressed="false"]').nth(0).click()
    await pg.wait_for_timeout(400)
    await pg.click("#tab-my")
    await pg.wait_for_timeout(450)
    ok("찜 2곳 추가", int(await pg.locator("#myFavCnt").inner_text()) == before_fav + 2,
       await pg.locator("#myFavCnt").inner_text())
    await pg.locator("[data-sel-fav]").first.check()
    await pg.wait_for_timeout(250)
    ok("선택 삭제 버튼 활성", not await pg.locator("#favDelSel").is_disabled()
       and "1" in await pg.locator("#favDelSel").inner_text())
    pg.once("dialog", lambda d: asyncio.ensure_future(d.accept()))
    await pg.click("#favDelSel")
    await pg.wait_for_timeout(450)
    ok("선택한 찜만 삭제", int(await pg.locator("#myFavCnt").inner_text()) == before_fav + 1,
       await pg.locator("#myFavCnt").inner_text())
    await pg.locator("#myFavs .pass-btn").first.click()
    await pg.wait_for_timeout(350)
    ok("찜 옆 패스 연결 토글", await pg.locator("#myFavs .pass-btn").first.get_attribute("aria-pressed") == "true")
    ok("패스 연결 가게 수", "1곳" in await pg.locator("#myPassCnt").inner_text(),
       await pg.locator("#myPassCnt").inner_text())
    await pg.screenshot(path=f"{SHOT}/shot-desktop-mypp.png")

    # ---------- 레이아웃 ----------
    sw = await pg.evaluate("document.documentElement.scrollWidth")
    ok("가로 스크롤 없음", sw <= 1441, sw)
    ok("콘솔 오류 없음", not errs, errs[:3])
    await ctx.close()


async def run_fallback(b):
    """카카오·타일 모두 차단 → 동 SVG 지도 폴백."""
    ctx = await b.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
    await ctx.route("**/*", lambda route: asyncio.ensure_future(
        route.abort() if ("dapi.kakao.com" in route.request.url or "tile.openstreetmap" in route.request.url)
        else route.continue_()) if True else None)
    pg = await ctx.new_page()
    await pg.goto(URL, wait_until="load")
    await wait_map(pg, 16000)
    mode = await pg.evaluate("window.__ISSULJIDO_APP__.mapMode()")
    ok("폴백: 동 지도 모드", mode == "svg", mode)
    await pg.click("#tab-map")
    await pg.wait_for_timeout(600)
    ok("폴백: 동 19개", await pg.locator("#mapSvg .dong").count() == 19)
    ok("폴백: 동 버블", await pg.locator("#mapSvg .bub").count() > 5)
    await pg.locator('#mapSvg .dong[data-dong="철산3동"]').click()
    await pg.wait_for_timeout(400)
    ok("폴백: 동 클릭 필터", n(await pg.locator("#resCount").inner_text()) > 50,
       await pg.locator("#resCount").inner_text())
    await pg.screenshot(path=f"{SHOT}/shot-offline-fallback.png")
    await ctx.close()


async def run_adapter(b):
    """저장 어댑터 — 기본 localStorage, 시트(서버) 전환, 실패 시 대기열 폴백."""
    ctx = await b.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
    await mock_store(ctx)
    pg = await ctx.new_page()
    page_errs = []
    pg.on("pageerror", lambda e: page_errs.append(str(e)))
    await pg.goto(URL, wait_until="load")
    await wait_map(pg)

    seen = []

    async def ok_post(route):
        req = route.request
        if req.method == "POST":
            seen.append((req.headers.get("content-type", ""), req.post_data))
        await route.fulfill(status=200, body='{"ok":true}',
                            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})

    async def fav_get(route):
        await route.fulfill(status=200, body=json.dumps([
            {"placeId": "h84c92b35", "nick": "시트이웃", "memo": "패스로 다녀왔어요"}]),
            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})

    await ctx.route("https://sheet.example/**", ok_post)
    # 기본 저장 위치는 data/config.json 이 정한다 — 엔드포인트가 비어 있으면 이 브라우저,
    # 채워져 있으면 그 서버(시트)가 기본이 된다. 두 상태 모두를 검증한다.
    cfg = await pg.evaluate("window.__ISSULJIDO_CONFIG__ || {}")
    mode_now = await pg.evaluate("window.__ISSULJIDO_APP__.store.status().mode")
    if (cfg.get("sheet_endpoint") or "") or (cfg.get("api_base_url") or ""):
        ok("어댑터: 기본은 설정된 서버(시트)", mode_now == "remote", mode_now)
        ok("어댑터: 저장 위치 배지", "서버" in await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"),
           await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"))
        ok("어댑터: 설정된 주소로 연결",
           await pg.evaluate("window.__ISSULJIDO_APP__.store.status().endpoint") ==
           (cfg.get("sheet_endpoint") or (cfg.get("api_base_url", "").rstrip("/") + "/api/store")))
    else:
        ok("어댑터: 기본은 이 브라우저", mode_now == "local", mode_now)
        ok("어댑터: 저장 위치 배지", "이 브라우저" in await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"))
    ok("어댑터: 규격 type 6종(투표 제외)", await pg.evaluate("window.__ISSULJIDO_APP__.store.types()")
       == ["news", "survey", "report", "owner_pass", "sign_request", "favorite"])

    await pg.evaluate("window.__ISSULJIDO_APP__.store.setEndpoint('https://sheet.example/exec')")
    await pg.wait_for_timeout(250)
    ok("어댑터: 엔드포인트 → 서버 모드", await pg.evaluate("window.__ISSULJIDO_APP__.store.status().mode") == "remote")

    await pg.click("#tab-stories")
    await pg.wait_for_timeout(500)
    if await pg.locator("#ogNewsFormWrap").get_attribute("open") is None:
        await pg.locator("#ogNewsFormWrap summary").click()
        await pg.wait_for_timeout(200)
    await pg.fill("#ogNewsPlace", "어댑터 시험 협동조합")
    await pg.fill("#ogNewsText", "시트로도 보내지는지 확인하는 소식입니다.")
    await pg.check("#ogNewsAgree")
    await pg.click("#ogNewsForm button[type=submit]")
    await pg.wait_for_timeout(900)
    ok("어댑터: 서버로 POST", len(seen) >= 1, seen[:1])
    if seen:
        ctype, raw = seen[-1]
        body = json.loads(raw)
        ok("어댑터: Content-Type text/plain", ctype.startswith("text/plain"), ctype)
        ok("어댑터: payload {type,payload,ts}", set(body.keys()) == {"type", "payload", "ts"}, list(body.keys()))
        ok("어댑터: type=news · 내용 보존", body["type"] == "news" and body["payload"]["name"] == "어댑터 시험 협동조합")
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(600)
    await pg.locator(".pcard [data-fav]").first.click()
    await pg.wait_for_timeout(700)
    ok("어댑터: 찜도 서버로(favorite)", any(json.loads(x[1]).get("type") == "favorite" for x in seen),
       [json.loads(x[1]).get("type") for x in seen])
    ok("어댑터: 전송 뒤 대기 0", await pg.evaluate("window.__ISSULJIDO_APP__.store.pending()") == 0)
    ok("어댑터: 배지가 서버 저장", "서버" in await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"),
       await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"))

    # GET — 가게주인 찜 기록을 시트에서 받아 온다
    await ctx.unroute("https://sheet.example/**")
    await ctx.route("https://sheet.example/**", fav_get)
    rows = await pg.evaluate("window.__ISSULJIDO_APP__.store.pull('favorite')")
    ok("어댑터: GET 으로 찜 기록 받기", isinstance(rows, list) and rows and rows[0].get("nick") == "시트이웃", rows)
    await pg.evaluate("window.__ISSULJIDO_APP__.myMode('owner')")
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(400)
    await pg.select_option("#ownerPlace", "h84c92b35")
    await pg.wait_for_timeout(350)
    ok("어댑터: 찜 기록이 서버 기록으로", "서버 기록" in await pg.locator("#ownerFavSrc").inner_text()
       and "시트이웃" in await pg.locator("#ownerFavList").inner_text())

    # 실패 → 로컬 보존 + 대기열
    await ctx.unroute("https://sheet.example/**")

    async def fail(route):
        await route.abort()

    await ctx.route("https://sheet.example/**", fail)
    await pg.click("#tab-stories")
    await pg.wait_for_timeout(500)
    if await pg.locator("#ogNewsFormWrap").get_attribute("open") is None:
        await pg.locator("#ogNewsFormWrap summary").click()
        await pg.wait_for_timeout(200)
    await pg.fill("#ogNewsPlace", "연결 실패 시험")
    await pg.fill("#ogNewsText", "서버가 없어도 이 브라우저에는 남아야 합니다.")
    await pg.check("#ogNewsAgree")
    await pg.click("#ogNewsForm button[type=submit]")
    await pg.wait_for_timeout(700)
    ok("어댑터: 실패해도 로컬 저장", "연결 실패 시험" in await pg.locator("#ogNews").inner_text())
    ok("어댑터: 실패분은 대기열", await pg.evaluate("window.__ISSULJIDO_APP__.store.pending()") >= 1,
       await pg.evaluate("window.__ISSULJIDO_APP__.store.pending()"))
    ok("어댑터: 배지 연결 대기", "대기" in await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"),
       await pg.evaluate("window.__ISSULJIDO_APP__.syncBadge()"))
    ok("어댑터: 콘솔 페이지오류 없음", not page_errs, page_errs[:2])
    await pg.screenshot(path=f"{SHOT}/shot-adapter.png")
    await ctx.close()


async def run_forms(b):
    """메인 지도(index.html)의 모든 참여·의견 폼이 하나도 빠짐없이 시트(어댑터)로 나가는지."""
    ctx = await b.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
    await mock_store(ctx)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    seen = []

    async def capture(route):
        if route.request.method == "POST":
            try:
                seen.append(json.loads(route.request.post_data))
            except Exception:
                pass
        await route.fulfill(status=200, body='{"ok":true,"dropped":[]}',
                            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})

    await ctx.route("https://sheet.example/**", capture)
    await pg.goto(URL, wait_until="load")
    await wait_map(pg)
    await pg.evaluate("window.__ISSULJIDO_APP__.store.setEndpoint('https://sheet.example/exec')")
    await pg.wait_for_timeout(300)

    def types():
        return [x.get("type") for x in seen]

    # 1) 오늘 소식
    await pg.click("#tab-stories")
    await pg.wait_for_timeout(500)
    if await pg.locator("#ogNewsFormWrap").get_attribute("open") is None:
        await pg.locator("#ogNewsFormWrap summary").click()
        await pg.wait_for_timeout(200)
    await pg.fill("#ogNewsPlace", "폼점검 협동조합")
    await pg.fill("#ogNewsText", "모든 폼이 시트로 가는지 확인하는 소식입니다.")
    await pg.check("#ogNewsAgree")
    await pg.click("#ogNewsForm button[type=submit]")
    await pg.wait_for_timeout(800)
    ok("폼: 오늘 소식 → news", "news" in types(), types())

    # 2) 가게 이야기(사장님 3문항)
    await pg.click("#exTabForm")
    await pg.wait_for_timeout(350)
    await pg.fill("#ogStoryPlace", "폼점검 협동조합")
    await pg.fill("#ogStoryStart", "이웃과 함께 쓰는 물건을 만들고 싶어서 시작했습니다.")
    await pg.check("#ogStoryAgree")
    await pg.click("#ogStoryForm button[type=submit]")
    await pg.wait_for_timeout(800)
    stories = [x for x in seen if x.get("type") == "news" and x["payload"].get("kind") == "가게 이야기"]
    ok("폼: 가게 이야기 → news(kind=가게 이야기)", len(stories) == 1, types())

    # 3) 온가게 의견(시민 설문) — 기프티콘 선착순 연락처까지 answer 에
    await pg.click("#tab-ask")
    await pg.wait_for_timeout(500)
    await pg.locator('#ogSurvey input[name="good"]').first.check()
    await pg.locator('#ogSurvey .seg[data-q="pass"] label').first.click()
    await pg.wait_for_timeout(200)
    await pg.fill("#ogDrawTel", "010-7777-8888")
    await pg.click("#ogSurvey button[type=submit]")
    await pg.wait_for_timeout(800)
    surveys = [x for x in seen if x.get("type") == "survey"]
    ok("폼: 온가게 의견 → survey", len(surveys) == 1, types())
    ok("폼: 완료 안내문이 실제 저장 결과", "구글시트로 보냈습니다" in await pg.locator("#ogDoneMsg").inner_text(),
       await pg.locator("#ogDoneMsg").inner_text())
    if surveys:
        pl = surveys[0]["payload"]
        ok("폼: 온가게 의견 question_id=온가게설문", pl.get("question_id") == "온가게설문", pl.get("question_id"))
        ok("폼: 온가게 의견 선착순 연락처 보존", "010-7777-8888" in str(pl.get("answer")) and "온가게 패스 의향" in str(pl.get("answer")),
           str(pl.get("answer"))[:120])
        ok("폼: 온가게 의견 규격 키 4개", set(pl.keys()) == {"question_id", "answer", "respondent_id", "comment"}, list(pl.keys()))

    # 3-1) 의견·설문 탭의 사장님 이야기 폼(2026-12-13(4)에 안내판 카드 자리로 옮겨 온 폼)
    await pg.fill("#askStoryPlace", "폼점검 이야기 협동조합")
    await pg.fill("#askStoryStart", "동네에서 함께 쓰는 물건을 만들고 싶어서 시작했습니다.")
    await pg.check("#askStoryAgree")
    await pg.click("#askStoryForm button[type=submit]")
    await pg.wait_for_timeout(800)
    stories2 = [x for x in seen if x.get("type") == "news" and x["payload"].get("kind") == "가게 이야기"]
    ok("폼: 의견·설문 탭 이야기 → news(kind=가게 이야기)", len(stories2) == 2, types())

    # 4) 정보 보완·제보
    await pg.click("#tab-report")
    await pg.wait_for_timeout(500)
    await pg.fill("#rName", "폼점검 손만두")
    await pg.select_option("#rDong", index=1)
    await pg.fill("#rText", "폼 연결을 확인하려고 남기는 제보입니다.")
    await pg.check("#rAgree")
    await pg.click("#reportForm button[type=submit]")
    await pg.wait_for_timeout(800)
    ok("폼: 제보 → report", "report" in types(), types())

    # 5) 안내판·QR 신청
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(600)
    await pg.click("#sbSign")
    await pg.wait_for_timeout(400)
    ok("폼: 안내판 신청 모달", await pg.locator("#signModal").is_visible())
    await pg.fill("#signName", "폼점검 안내판 가게")
    await pg.fill("#signTel", "010-3333-4444")
    await pg.locator("#signForm input[name=signKind]").nth(0).check(force=True)
    await pg.evaluate("document.querySelector('#signAgree').checked = true")
    # 모달 안쪽 스크롤·겹친 칩 때문에 실제 클릭이 가려지므로 값만 채워 submit 이벤트를 보낸다.
    #   (사람이 직접 눌러 신청하는 흐름은 run_desktop 의 ‘안내판·QR 신청’ 검증이 맡는다.)
    await pg.evaluate("document.querySelector('#signForm').requestSubmit()")
    await pg.wait_for_timeout(900)
    ok("폼: 안내판·QR → sign_request", "sign_request" in types(), types())
    await pg.click("#signClose")
    await pg.wait_for_timeout(300)

    # 6) 사장님 온가게 패스
    await pg.evaluate("window.__ISSULJIDO_APP__.myMode('owner')")
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(500)
    await pg.select_option("#ownerPlace", index=1)
    await pg.wait_for_timeout(300)
    await pg.click("label.switch .track")
    await pg.wait_for_timeout(200)
    await pg.fill("#ownerPassBenefit", "첫 방문 10% 할인")
    await pg.click("#ownerPassSave")
    await pg.wait_for_timeout(800)
    ok("폼: 사장님 패스 → owner_pass", "owner_pass" in types(), types())

    # 7) 찜
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(600)
    if await pg.locator("#listTabShops").count():
        await pg.click("#listTabShops")
        await pg.wait_for_timeout(400)
    await pg.locator(".pcard [data-fav]").first.click()
    await pg.wait_for_timeout(700)
    ok("폼: 찜 → favorite", "favorite" in types(), types())

    ok("폼: 여섯 가지 type 모두 전송", set(types()) >= {"news", "survey", "report", "sign_request", "owner_pass", "favorite"},
       sorted(set(types())))
    ok("폼: 보낸 뒤 대기 0", await pg.evaluate("window.__ISSULJIDO_APP__.store.pending()") == 0)
    ok("폼: 콘솔 페이지오류 없음", not errs, errs[:2])
    await ctx.close()


def jwt_token(payload):
    """구글 ID 토큰 모양(JWT) — 서명은 검사하지 않으므로 payload 만 맞으면 된다."""
    import base64

    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return b64({"alg": "none", "typ": "JWT"}) + "." + b64(payload) + ".sig"


async def run_customer(b):
    """로그인(구글·카카오)과 고객정보 시트 동기화 — 비로그인 동작은 그대로인지까지."""
    ctx = await b.new_context(viewport={"width": 1366, "height": 950}, locale="ko-KR")
    posts = []
    state = {"customer": None}

    async def sheet(route):
        req = route.request
        if req.method == "POST":
            try:
                posts.append(json.loads(req.post_data))
            except Exception:
                posts.append({"raw": req.post_data})
            body = json.dumps({"ok": True, "created": True, "updated": False})
        elif "type=customer" in req.url:
            body = json.dumps({"ok": True, "customer": state["customer"]})
        else:
            body = json.dumps({"ok": True, "items": []})
        await route.fulfill(status=200, body=body,
                            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})

    await ctx.route("https://script.google.com/**", sheet)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    def cust_posts():
        return [p for p in posts if p.get("type") == "customer"]

    def types():
        return [p.get("type") for p in posts]

    await pg.goto(URL, wait_until="load")
    await wait_map(pg)

    # ---------- 1) 로그인 전 — 예전과 똑같이 이 브라우저에만 ----------
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(400)
    ok("로그인: 마이페이지 위 로그인 카드", await pg.locator("#loginCard").is_visible())
    ok("로그인: 구글·카카오 버튼", await pg.locator("#btnGoogle").is_visible()
       and await pg.locator("#btnKakao").is_visible())
    ok("로그인: 이어짐 안내문", "다른 기기에서도 관심 동네·찜·단골 패스" in await pg.locator("#loginSub").inner_text(),
       await pg.locator("#loginSub").inner_text())
    ok("로그인: 헤더 로그인 버튼", await pg.locator("#hdLogin").is_visible()
       and await pg.locator("#hdLoginLbl").inner_text() == "로그인")
    ok("로그인: 로그인 전에는 고객정보를 시트로 안 보냄", not cust_posts(), types())
    await pg.click("#btnGoogle")
    await pg.wait_for_timeout(300)
    ok("로그인: Google Client ID 가 비면 설정 안내", await pg.locator("#loginGoogleNote").is_visible()
       and "Google Client ID" in await pg.locator("#loginGoogleNote").inner_text(),
       await pg.locator("#loginGoogleNote").inner_text())
    ok("로그인: 계정 표시는 숨김", await pg.locator("#loginIn").is_hidden())

    # 이 브라우저에 기록을 만들어 둔다(찜 1곳 + 관심 동네 1개)
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('ongage')")
    await pg.wait_for_timeout(600)
    if await pg.locator("#listTabShops").count():
        await pg.click("#listTabShops")
        await pg.wait_for_timeout(400)
    first = await pg.locator(".pcard [data-fav]").first.get_attribute("data-fav")
    await pg.locator(".pcard [data-fav]").first.click()
    await pg.wait_for_timeout(400)
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(400)
    await pg.locator("#myDongs .my-chip").first.click()
    await pg.wait_for_timeout(400)
    lok = await pg.evaluate("window.__ISSULJIDO_APP__.my()")
    ok("로그인: 비로그인 기록은 브라우저에 그대로", first in await pg.evaluate("window.__ISSULJIDO_APP__.favs()")
       and bool(lok["dongs"]), lok)
    ok("로그인: 그동안에도 고객정보 전송 없음", not cust_posts(), types())

    pl = await pg.evaluate("window.__ISSULJIDO_APP__.auth.payload()")
    ok("동기화: payload = 고객정보 13개 열", set(pl.keys()) == {
        "customer_id", "provider", "name", "email", "dongs", "cats", "groups", "pins",
        "favs", "pass_used", "recent", "mymode", "owner_place"}, sorted(pl.keys()))
    ok("동기화: payload 배열·객체 모양", isinstance(pl["dongs"], list) and isinstance(pl["pins"], dict)
       and isinstance(pl["pass_used"], dict) and pl["favs"] == [first] and pl["mymode"] in ("cust", "owner"),
       {k: pl[k] for k in ("dongs", "favs", "pins", "mymode")})

    # ---------- 2) 구글 로그인(리디렉션 id_token) — 시트에 없던 고객이면 지금 기록을 올린다 ----------
    token = jwt_token({"sub": "10987654321", "name": "채준배", "email": "jurinwiz@gmail.com"})
    # 해시만 바꾸면 문서가 다시 열리지 않는다 — 쿼리를 하나 붙여 실제로 다시 연다.
    await pg.goto(URL + "?iss_login=1#id_token=" + token, wait_until="load")
    await wait_map(pg)
    await pg.wait_for_timeout(2000)
    who = await pg.evaluate("window.__ISSULJIDO_APP__.auth.get()")
    ok("구글: id_token 으로 로그인", (who or {}).get("customer_id") == "google:10987654321", who)
    ok("구글: 주소의 토큰 흔적 정리", "id_token" not in (await pg.evaluate("location.hash")))
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(500)
    ok("구글: 프로필 배지·이름", await pg.locator("#loginIn").is_visible()
       and "Google" in await pg.locator("#authBadge").inner_text()
       and "채준배" in await pg.locator("#authName").inner_text(),
       await pg.locator("#authBadge").inner_text())
    ok("구글: 헤더 버튼이 계정 표시로", await pg.locator("#hdLoginLbl").inner_text() == "Google")
    ok("구글: 시트 동기화됨 표시", "구글시트 동기화됨" in await pg.locator("#custSync").inner_text(),
       await pg.locator("#custSync").inner_text())
    first_post = cust_posts()[-1] if cust_posts() else {}
    ok("구글: 첫 로그인 = 이 브라우저 기록 올리기", bool(first_post)
       and first_post.get("payload", {}).get("customer_id") == "google:10987654321"
       and first_post["payload"].get("favs") == [first]
       and bool(first_post["payload"].get("dongs")), first_post.get("payload") if first_post else None)
    ok("구글: POST 규격 {type,payload,ts}", first_post and set(first_post.keys()) == {"type", "payload", "ts"},
       sorted(first_post.keys()) if first_post else None)

    # ---------- 3) 다른 기기에서 로그인 — 시트 기록을 받아 병합 ----------
    state["customer"] = {
        "customer_id": "google:10987654321", "provider": "google", "name": "채준배",
        "email": "jurinwiz@gmail.com", "dongs": ["하안동"], "cats": ["health"], "groups": [],
        "pins": {"cat": ["health"], "og": []}, "favs": [first], "pass_used": {},
        "recent": [first], "mymode": "cust", "owner_place": "",
        "updated_at": "2026-12-14 01:00", "created_at": "2026-12-13 22:00",
    }
    before = len(cust_posts())
    await pg.goto(URL, wait_until="load")
    await wait_map(pg)
    await pg.wait_for_timeout(2200)
    my = await pg.evaluate("window.__ISSULJIDO_APP__.my()")
    ok("병합: 시트 관심 동네가 더해짐", "하안동" in my["dongs"], my["dongs"])
    ok("병합: 시트 관심 분야가 더해짐", "health" in my["cats"], my["cats"])
    ok("병합: 시트 칩 고정 반영", (await pg.evaluate("window.__ISSULJIDO_APP__.pins()"))["cat"] == ["health"],
       await pg.evaluate("window.__ISSULJIDO_APP__.pins()"))
    merged = cust_posts()[before:]
    ok("병합: 병합 결과를 다시 시트로", bool(merged) and "하안동" in merged[-1]["payload"]["dongs"],
       merged[-1]["payload"]["dongs"] if merged else None)

    # ---------- 4) 고객이 바꾸면 600ms 모아서 저장 ----------
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('ongage')")
    await pg.wait_for_timeout(700)
    if await pg.locator("#listTabShops").count():
        await pg.click("#listTabShops")
        await pg.wait_for_timeout(400)
    n0 = len(cust_posts())
    await pg.locator(".pcard [data-fav]").nth(1).click()
    await pg.wait_for_timeout(250)
    ok("저장: 바뀐 직후에는 보내지 않고 모음", len(cust_posts()) == n0, types()[-3:])
    await pg.wait_for_timeout(1100)
    ok("저장: 찜을 바꾸면 고객정보를 저장", len(cust_posts()) == n0 + 1, types()[-3:])
    favs_now = await pg.evaluate("window.__ISSULJIDO_APP__.favs()")
    last_post = cust_posts()[-1]["payload"] if cust_posts() else {}
    ok("저장: 저장한 내용 = 지금 찜 목록", last_post.get("favs") == favs_now, (favs_now, last_post.get("favs")))

    # ---------- 5) 시트가 아직 customer 를 모를 때 — 멈추지 않고 안내만 ----------
    async def unknown(route):
        if route.request.method == "POST":
            body = json.dumps({"ok": False, "error": "unknown type: customer"})
        else:
            body = json.dumps({"ok": True, "customer": None, "error": "unknown type: customer"})
        await route.fulfill(status=200, body=body,
                            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})

    await ctx.unroute("https://script.google.com/**")
    await ctx.route("https://script.google.com/**", unknown)
    await pg.locator(".pcard [data-fav]").nth(2).click()
    await pg.wait_for_timeout(1400)
    await pg.evaluate("window.__ISSULJIDO_APP__.tab('my')")
    await pg.wait_for_timeout(500)
    ok("준비대기: 시트가 customer 를 모르면 안내", "시트 연동 준비 대기" in await pg.locator("#custSync").inner_text(),
       await pg.locator("#custSync").inner_text())
    ok("준비대기: 정확한 안내문", "브라우저에 저장됨" in await pg.locator("#custSyncNote").inner_text(),
       await pg.locator("#custSyncNote").inner_text())
    ok("준비대기: 화면은 계속 동작(찜 3곳)", len(await pg.evaluate("window.__ISSULJIDO_APP__.favs()")) == 3,
       await pg.evaluate("window.__ISSULJIDO_APP__.favs()"))
    ok("준비대기: 로그인 상태 유지", await pg.locator("#loginIn").is_visible())

    # ---------- 6) 로그아웃 → 카카오 로그인(SDK) ----------
    await ctx.unroute("https://script.google.com/**")
    await ctx.route("https://script.google.com/**", sheet)
    state["customer"] = None

    async def kakao_sdk(route):
        body = """
          window.Kakao = {
            _inited: false,
            isInitialized: function () { return this._inited; },
            init: function (k) { this.key = k; this._inited = true; },
            Auth: { login: function (o) { setTimeout(function () { o.success({}); }, 20); return null; } },
            API: { request: function (o) { o.success({ id: 555000111, kakao_account: {
              email: 'kakao@example.com', profile: { nickname: '광명이웃' } } }); } }
          };
        """
        await route.fulfill(status=200, body=body,
                            headers={"Content-Type": "application/javascript", "Access-Control-Allow-Origin": "*"})

    await ctx.route("https://t1.kakaocdn.net/**", kakao_sdk)
    await pg.evaluate("window.__ISSULJIDO_APP__.auth.logout()")
    await pg.wait_for_timeout(400)
    ok("로그아웃: 로그인 버튼으로 돌아감", await pg.locator("#loginOut").is_visible()
       and await pg.locator("#loginIn").is_hidden()
       and await pg.evaluate("localStorage.getItem('issuljido.auth.v1')") is None)
    await pg.click("#btnKakao")
    await pg.wait_for_timeout(2200)
    kwho = await pg.evaluate("window.__ISSULJIDO_APP__.auth.get()")
    ok("카카오: 회원번호로 로그인", (kwho or {}).get("customer_id") == "kakao:555000111", kwho)
    ok("카카오: 배지·닉네임", "카카오" in await pg.locator("#authBadge").inner_text()
       and "광명이웃" in await pg.locator("#authName").inner_text(),
       (await pg.locator("#authBadge").inner_text(), await pg.locator("#authName").inner_text()))
    kposts = [p for p in cust_posts() if p["payload"].get("customer_id") == "kakao:555000111"]
    ok("카카오: 고객정보를 시트로 저장", bool(kposts) and kposts[-1]["payload"].get("provider") == "kakao",
       kposts[-1]["payload"] if kposts else None)
    ok("카카오: 이 브라우저 기록이 그대로 올라감", bool(kposts) and len(kposts[-1]["payload"]["favs"]) == 3,
       kposts[-1]["payload"]["favs"] if kposts else None)

    ok("동기화: 콘솔 페이지오류 없음", not errs, errs[:2])
    await pg.screenshot(path=f"{SHOT}/shot-customer-login.png", full_page=False)
    await ctx.close()


SURVEY_CASES = [
    {
        "file": "survey.html", "qid": "상점주설문", "label": "상점주 설문",
        "step1": [("fill", "#storeName", "시트연결 확인 가게"), ("fill", "#address", "광명시 철산로 1"),
                  ("fill", "#drawTel", "010-0000-0000")],
        "bump": ("#storeName", "시트연결 확인 가게 (수정)"), "bump_step": 1,
    },
    {
        "file": "citizen-survey.html", "qid": "시민설문", "label": "시민 설문",
        "step1": [("check", 'input[name="need"][value="매우 필요해요"]', None),
                  ("check", 'input[name="use"][value="꼭 이용해 볼래요"]', None)],
        "step3": [("select", "#dong", "철산3동"),
                  ("check", 'input[name="age"][value="40대"]', None),
                  ("fill", "#drawTel", "010-2222-3333")],
        "bump": ("#drawTel", "010-2222-3334"), "bump_step": 3,
    },
    {
        "file": "org-survey.html", "qid": "기관설문", "label": "기관 설문",
        "step1": [("fill", "#orgName", "시트연결 시험 협동조합"),
                  ("check", 'input[name="orgType"][value="협동조합"]', None),
                  ("select", "#dong", "철산3동"),
                  ("check", 'input[name="intent"][value="적극 참여하고 싶어요"]', None),
                  ("fill", "#contact", "010-1111-2222")],
        "bump": ("#contact", "010-1111-2223"), "bump_step": 1,
    },
]


async def _apply(pg, acts):
    for kind, sel, val in acts or []:
        if kind == "fill":
            await pg.fill(sel, val)
        elif kind == "check":
            await pg.locator(sel).check()
        elif kind == "select":
            await pg.select_option(sel, val)


async def _to_step3(pg):
    for to in (2, 3):
        await pg.locator(f'[data-go="{to}"]:visible').first.click()
        await pg.wait_for_timeout(250)


async def run_surveys(b):
    """설문 3종 — 완료하면 구글시트로 POST, 같은 응답 중복 방지, 실패 시 대기·재전송."""
    base = BASE.rstrip("/") + "/"
    for case in SURVEY_CASES:
        ctx = await b.new_context(viewport={"width": 420, "height": 900}, locale="ko-KR")
        seen, fl = [], {"fail": False}

        async def cfg(route):
            await route.fulfill(status=200,
                                body=json.dumps({"sheet_endpoint": "https://sheet.example/exec", "api_base_url": ""}),
                                headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})

        async def store(route):
            if fl["fail"]:
                await route.abort()
                return
            if route.request.method == "POST":
                try:
                    seen.append(json.loads(route.request.post_data))
                except Exception:
                    pass
            await route.fulfill(status=200, body='{"ok":true,"id":"survey_test","sheet":"시민설문","dropped":[]}',
                                headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})

        await ctx.route("**/data/config.json", cfg)
        await ctx.route("https://sheet.example/**", store)
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(base + case["file"], wait_until="load")
        tag = case["label"]

        await _apply(pg, case.get("step1"))
        await _to_step3(pg)
        await _apply(pg, case.get("step3"))
        await pg.click("#submitBtn")
        await pg.wait_for_timeout(1000)

        ok(f"설문({tag}): 결과 화면", await pg.locator("#result").is_visible())
        ok(f"설문({tag}): 저장 상태 보임", await pg.locator("#saveState").is_visible())
        txt = await pg.locator("#saveStateText").inner_text()
        ok(f"설문({tag}): 구글시트 자동 저장 안내", "구글시트에 자동 저장되었습니다" in txt, txt)
        ok(f"설문({tag}): POST 1건", len(seen) == 1, len(seen))
        if seen:
            body = seen[0]
            pl = body.get("payload") or {}
            ok(f"설문({tag}): type=survey", body.get("type") == "survey", body.get("type"))
            ok(f"설문({tag}): payload 키 4개", set(pl.keys()) == {"question_id", "answer", "respondent_id", "comment"}, list(pl.keys()))
            ok(f"설문({tag}): question_id={case['qid']}", pl.get("question_id") == case["qid"], pl.get("question_id"))
            ok(f"설문({tag}): 응답 전체가 answer 로", len(str(pl.get("answer", ""))) > 60 and "▸" in str(pl.get("answer", "")))
            ok(f"설문({tag}): 응답자 id", bool(str(pl.get("respondent_id", "")).startswith("r")), pl.get("respondent_id"))
            ok(f"설문({tag}): ts 규격", len(str(body.get("ts", ""))) >= 16, body.get("ts"))
        if case["qid"] == "시민설문" and seen:
            ok("설문(시민): 선착순 연락처가 시트로", "010-2222-3333" in str(seen[0]["payload"].get("answer")))
        if case["qid"] == "상점주설문" and seen:
            ok("설문(상점주): 선착순 연락처가 시트로", "010-0000-0000" in str(seen[0]["payload"].get("answer")))
        ok(f"설문({tag}): 복사·JSON 기능 유지",
           await pg.locator("#copySummary").is_visible() and await pg.locator("#saveJson").is_visible())

        # 같은 응답을 다시 완료 → 시트에 또 쓰지 않는다
        await pg.click("#editAgain")
        await pg.wait_for_timeout(300)
        await pg.click("#submitBtn")
        await pg.wait_for_timeout(800)
        ok(f"설문({tag}): 같은 응답 중복 전송 없음", len(seen) == 1, len(seen))
        ok(f"설문({tag}): 이미 저장됨 안내", "이미 저장된" in await pg.locator("#saveStateText").inner_text(),
           await pg.locator("#saveStateText").inner_text())

        # 내용을 고치고, 서버가 죽은 상태로 보내 실패 → [다시 저장]으로 성공
        fl["fail"] = True
        await pg.click("#editAgain")
        await pg.wait_for_timeout(250)
        await pg.locator('[data-go="2"]:visible').first.click()
        await pg.wait_for_timeout(250)
        await pg.locator('[data-go="1"]:visible').first.click()
        await pg.wait_for_timeout(300)
        if case.get("bump_step", 1) == 1:
            await pg.fill(case["bump"][0], case["bump"][1])
        await _to_step3(pg)
        if case.get("bump_step", 1) == 3:
            await pg.fill(case["bump"][0], case["bump"][1])
        await pg.click("#submitBtn")
        await pg.wait_for_timeout(1200)
        ok(f"설문({tag}): 실패해도 결과 화면 유지", await pg.locator("#result").is_visible())
        ok(f"설문({tag}): 실패 안내", "안 됩니다" in await pg.locator("#saveStateText").inner_text(),
           await pg.locator("#saveStateText").inner_text())
        ok(f"설문({tag}): [다시 저장] 버튼", await pg.locator("#saveRetry").is_visible())
        fl["fail"] = False
        await pg.click("#saveRetry")
        await pg.wait_for_timeout(1200)
        ok(f"설문({tag}): 다시 저장 성공", "구글시트에 자동 저장되었습니다" in await pg.locator("#saveStateText").inner_text()
           and len(seen) == 2, len(seen))
        ok(f"설문({tag}): 페이지 오류 없음", not errs, errs[:2])
        await ctx.close()


async def run_mobile(b):
    ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                              is_mobile=True, has_touch=True, locale="ko-KR")
    await mock_store(ctx)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(URL, wait_until="load")
    await wait_map(pg)
    ok("모바일: 가로 스크롤 없음", await pg.evaluate("document.documentElement.scrollWidth <= 391"))
    ok("모바일: 첫 화면 온가게", await pg.locator("#tbOg").is_visible() and await pg.locator("#ogSections").is_visible())
    ok("모바일: 온가게 지도/목록 토글", await pg.locator("#viewSegOg").is_visible())
    await pg.screenshot(path=f"{SHOT}/preview-mobile.png")
    ok("모바일: 헤더 설문안내(기프티콘) 버튼", await pg.locator("#hdGift").is_visible()
       and await pg.evaluate("(() => { const b = document.getElementById('hdGift').getBoundingClientRect(); return b.right <= innerWidth && b.top > 0; })()"))
    await pg.click("#tab-map")
    await pg.wait_for_timeout(700)
    ok("모바일: 지도/목록 토글", await pg.locator("#viewSeg").is_visible())
    ok("모바일: 지도 기본 표시", await pg.locator("#mapLayout").get_attribute("data-view") == "map")
    ok("모바일: 지도 영역 높이", await pg.evaluate("document.querySelector('.kakao-wrap').clientHeight") > 250)

    # 모바일 광명사랑화폐 레이어(핀·숫자 클러스터)
    ok("모바일: 광명사랑화폐 필터 칩", await pg.locator("#gmoneyBtn").is_visible())
    await pg.click("#gmoneyBtn")
    await pg.wait_for_timeout(2600)
    ok("모바일: 가맹점 숫자 클러스터", await pg.locator("#kakaoMap .gmcl").count() > 0,
       await pg.locator("#kakaoMap .gmcl").count())
    ok("모바일: 가맹점 레이어 가로 넘침 없음", await pg.evaluate("document.documentElement.scrollWidth <= 391"))
    await pg.screenshot(path=f"{SHOT}/shot-mobile-gmoney.png")
    await pg.click("#gmoneyBtn")
    await pg.wait_for_timeout(800)

    await pg.locator('#viewSeg button[data-view="list"]').click()
    await pg.wait_for_timeout(350)
    ok("모바일: 목록 전환", await pg.locator("#cardList").is_visible())
    await pg.screenshot(path=f"{SHOT}/preview-mobile-list.png")

    await pg.locator(".pcard").first.click()
    await pg.wait_for_timeout(400)
    ok("모바일: 상세 모달", await pg.locator("#modal").is_visible())
    ok("모바일: 모달 제보 버튼", await pg.locator("#mReport").is_visible())
    await pg.screenshot(path=f"{SHOT}/preview-mobile-modal.png")
    await pg.click("#mClose")
    await pg.wait_for_timeout(300)

    # 모바일 온가게
    await pg.click("#tab-ongage")
    await pg.wait_for_timeout(650)
    ok("모바일: 온가게 탭", await pg.locator("#tbOg").is_visible() and await pg.locator("#ogSections").is_visible())
    ok("모바일: 온가게 분야 찍", await pg.locator("#ogChips .chip").count() == 7)
    ok("모바일: 온가게 가로 넘침 없음", await pg.evaluate("document.documentElement.scrollWidth <= 391"))
    await pg.locator('#ogChips .chip[data-og="교육·문화"]').click()
    await pg.wait_for_timeout(400)
    ok("모바일: 분야 필터", n(await pg.locator("#resCount").inner_text()) > 20,
       await pg.locator("#resCount").inner_text())
    await pg.screenshot(path=f"{SHOT}/preview-mobile-ongage.png")

    # 모바일 이야기·소식 탭
    await pg.click("#tab-stories")
    await pg.wait_for_timeout(650)
    ok("모바일: 이야기·소식 탭", await pg.locator("#panel-stories").is_visible()
       and await pg.locator("#ogStories").is_visible())
    ok("모바일: 기프티콘 안내 보임", await pg.locator("#ogDrawBanner").is_visible())
    ok("모바일: 이야기·소식 가로 넘침 없음", await pg.evaluate("document.documentElement.scrollWidth <= 391"))
    await pg.screenshot(path=f"{SHOT}/preview-mobile-stories.png")
    ok("모바일: 이야기 카드", await pg.locator("#ogStories .qcard").count() >= 10)
    await pg.locator("#ogStories .qcard").first.click()
    await pg.wait_for_timeout(400)
    ok("모바일: 온가게 상세", "온가게 이야기" in await pg.locator("#mBody").inner_text())
    await pg.screenshot(path=f"{SHOT}/shot-mobile-ongage-modal.png")
    await pg.click("#mClose")
    await pg.wait_for_timeout(300)
    await pg.click("#tab-ask")
    await pg.wait_for_timeout(500)
    ok("모바일: 의견·설문 탭", await pg.locator("#panel-ask").is_visible() and await pg.locator("#ogSurvey").is_visible())
    ok("모바일: 설문 기프티콘 안내", await pg.locator("#ogDrawNote").is_visible())
    ok("모바일: 헤더 설문안내 링크 보임", await pg.locator("#hdGift").is_visible())
    ok("모바일: 배너 가로 넘침 없음", await pg.evaluate("document.documentElement.scrollWidth <= 391"))
    await pg.screenshot(path=f"{SHOT}/preview-mobile-ask.png")
    ok("모바일: 콘솔 오류 없음", not errs, errs[:2])
    await ctx.close()


async def main():
    # ISS_ONLY=forms,surveys 처럼 지정하면 그 묶음만 돌린다(화면을 고치는 중에 저장 연결만 확인할 때).
    only = {x.strip() for x in os.environ.get("ISS_ONLY", "").split(",") if x.strip()}
    def want(name):
        return not only or name in only
    if not LIVE:
        serve()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        print(f"== 대상: {URL}" + (f" · only={sorted(only)}" if only else ""))
        if want("desktop"):
            await run_desktop(b)
        if want("fallback") and not LIVE:
            await run_fallback(b)
        if want("adapter"):
            await run_adapter(b)
        if want("forms"):
            await run_forms(b)
        if want("customer"):
            await run_customer(b)
        if want("surveys"):
            await run_surveys(b)
        if want("mobile"):
            await run_mobile(b)
        await b.close()
    print(f"\n{PASS} passed, {len(FAIL)} failed")
    if FAIL:
        print("실패: " + " | ".join(FAIL))
        sys.exit(1)


asyncio.run(main())
