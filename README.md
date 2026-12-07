# 온가게 이쓸지도 — 광명의 가치소비 생활지도

광명의 **온가게(사회연대경제 기업·사경단체)** 와 **건강·의료 · 돌봄 · 집수리·청소 · 동네가게**를
한 장의 카카오맵에서 찾고, 이웃이 함께 채워 가는 생활지도입니다.
`index.html` 단일 파일로 배포되며, GitHub Pages에서 서비스합니다.

- 라이브: <https://jurinwiz-cell.github.io/issuljido/>
- 배포 저장소 사본: `/workspace/issuljido-repo` (origin `jurinwiz-cell/issuljido`)
- 이름의 유래: 광명 시민참여 소셜리빙랩 6팀(C-2)의 「온가게」 시안과 이 프로젝트의 옛 이름
  「있을지도」를 합쳐 **온가게 이쓸지도**로 부릅니다. 저장소·폴더명은 계속 `issuljido`를 씁니다.

## 무엇이 바뀌었나 (2026-12-07, 온가게 통합)

「온가게」 시안(`https://claude.ai/artifact/SBYXU9K3XNpsKJquK1ZGQ6`)을 이 지도에 통합했습니다.

1. **데이터** — 온가게 시안 안에 들어 있던 광명 사회연대경제 기업 **210행(고유 208곳)** 을
   추출해 기존 사경단체 91곳과 **이름 정규화 매칭으로 병합**했습니다
   (법적 형태 말 주식회사·㈜·(주)·(사) 등을 제거한 뒤 비교. 90곳이 기존 항목과 연결,
   시안의 같은 업체 2줄(이티랩, 한국건물위생관리)은 1곳으로 합침).
   시안의 출처 표기(`h`=해봄 haebom.it 2026-12-06 기준, `r`=한국사회적기업진흥원 협동조합
   설립현황·공공데이터포털 2026-06-30 기준)도 그대로 옮겼습니다.
2. **좌표** — 시안에 주소가 있던 곳은 카카오 로컬 주소 검색으로, 주소가 없고 상호만 있는
   곳은 상호 검색으로 좌표를 얻었습니다(주소 113 · 상호 21 · 못 찾은 74곳).
   못 찾은 곳은 시안의 권역(광명·철산·하안·소하·일직·학온·옥길) 중심 좌표에 흩어
   **동 대표 좌표**로 표시하고, 카드·모달에 그 사실을 알려 줍니다.
3. **온가게(가치소비) 탭** — 사경단체(온가게) 209곳만 모아 보는 전용 지도·목록 뷰.
   시안의 6개 쉬운 생활 분야(**먹거리 · 돌봄·건강 · 교육·문화 · 환경·생활 · 일·디지털 · 그 밖에**)
   칩 필터와 동네 필터, "도시락/청소/공예" 같은 검색을 지원합니다.
4. **온가게 레이어** — 사경단체 카드·상세 모달에 **온가게 배지**, 시안의 유형 설명
   (협동조합·사회적협동조합·마을기업·사회적기업·예비사회적기업·자활기업·일반기업),
   **온가게 이야기**(해봄 미션), **오늘 소식 남기기** 버튼을 붙였습니다.
5. **온가게 전용 섹션** — 시안의 네 가지 참여를 그대로 옮겼습니다.
   - **온가게 이야기 모아보기**: 이야기 11건 + 예시 카드(○○반찬 협동조합)
   - **오늘 소식**: 마감·휴무·새 상품·행사 소식 폼(브라우저 저장, JSON 내보내기)
   - **온가게 마크 투표**: 시안의 마크 후보 3종(하트 문을 같이 쓰는 두 가게 · 불 켜진 가게 ·
     서로 안은 미소)을 SVG로 추출해 그대로 투표 UI로 사용
   - **시민 의견(온가게 패스)**: 쓸모·더할 것·온가게 패스·고칠 점 설문
6. **문구 전환** — 서비스명을 **온가게 이쓸지도**로 바꾸고, 검색 플레이스홀더·빈 상태·
   제보 폼·버튼 라벨을 온가게 시안의 따뜻하고 쉬운 시민 친화적 말투로 통일했습니다
   (제보하기 → 알려 주기, "단골 가게를 아는 이웃은 정보 제공자…" 등).

숫자로 보면: 전체 장소 **1,303곳 → 1,421곳**(사경단체 91 → 209), 개업일 확인 490곳.
지도 엔진(카카오맵 JS SDK → Leaflet/OSM → 동 SVG 폴백)과 기존 생활지도 기능은 그대로입니다.

## 구조

```
data/places.json        통합 장소 1,421곳 (id·name·category·sub_category·dong·address·
                        lat·lng·phone·opened_at·features·summary·kakao_url·source·verified·
                        og{mark,type,groups,works,story,desc,addr,home,src,approx})
data/ongage.json        온가게 208곳(생활 분야·이야기·주소·좌표·연결된 장소 id) + 설문 문항 + 마크 후보
data/ongage-merge-report.json  온가게 210행 → 기존 91곳 매칭 기록
data/stats.json         수집·병합 통계
data/dong-geo.json      광명시 19개 행정동 경계
data/raw/ongage-*.json  온가게 시안 원본(COS 210행, 마크 SVG, 유형·설문 문항)
scripts/collect.py      카카오 로컬 수집(디스크 캐시 .cache/kakao) — 5개 분야
scripts/opened_at.py    개업일(인허가일) 보완 — 공개 인허가 조회 매칭(캐시 .cache/inhu)
scripts/ongage.py       온가게 시안 데이터 추출·지오코딩·병합(캐시 .cache/kakao-og)
build.py                parts/ → index.html (REST 키·브랜드 표기 assert)
parts/head.html         스타일 + 카카오 JS SDK 로더
parts/body.html         마크업(생활지도·온가게·제보 3탭)
parts/app.js            지도·필터·카드·모달·제보·온가게(이야기/소식/투표/의견)
test_app.py             Playwright 전수 테스트 (로컬 113 통과)
```

## 다시 만들기

```bash
python3 scripts/collect.py          # 카카오 로컬 재수집(캐시 사용)
python3 scripts/opened_at.py        # 개업일 보완(이미 조사한 값은 collect가 보존)
python3 scripts/ongage.py           # 온가게 시안 데이터 병합(캐시 사용, --fresh로 재호출)
python3 build.py                    # index.html 생성
LD_LIBRARY_PATH=/workspace/.browser-libs python3 test_app.py
BASE=https://jurinwiz-cell.github.io/issuljido/ LD_LIBRARY_PATH=/workspace/.browser-libs python3 test_app.py --live
```

## 보안

- 카카오 **REST 키**는 `.env.kakao`(gitignore)에만 있고, `index.html`·`data/`·README에 넣지 않는다.
  수집·지오코딩 스크립트(`scripts/collect.py`, `scripts/ongage.py`)만 읽고, `build.py`가
  생성 직후 REST 키 포함 여부를 검사해 실패시킨다.
- `index.html`에 들어가는 것은 GitHub Pages 도메인 제한 **JavaScript 키**뿐이다.
- 이 JS 키는 `jurinwiz-cell.github.io` 도메인이 카카오 콘솔에 등록되어 있어 카카오맵으로
  표시된다. 도메인이 해제되거나 오프라인이면 코드 수정 없이 Leaflet+OSM 보조 지도,
  그다음 동 SVG 지도로 자동 전환된다.

## 바뀐 기록

자세한 변경 이력은 [CHANGELOG.md](CHANGELOG.md)에, 커밋 단위 기록은
[커밋 히스토리](https://github.com/jurinwiz-cell/issuljido/commits/main)에 있다.

## 데이터 출처

카카오맵 로컬 · 광명시 공개데이터 · 해봄(haebom.it, 2026-12-06 기준) ·
한국사회적기업진흥원 협동조합 설립현황(공공데이터포털, 2026-06-30 기준) ·
온가게 시안(광명 시민참여 소셜리빙랩 6팀 C-2) · 이웃 제보.
지도 © Kakao / © OpenStreetMap contributors.
