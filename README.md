# minervini_senei

개인 매매 의사결정 루프를 코드로 만든 **리서치 · 저널링 앱**입니다.

> 리서치 → 차트 선별 → 정성 분석 → 매크로 메모 → 매수 기록 → 수익·기회비용 추적 → **과거 기록을 다음 매매에 반영**

종목 CSV(티커 리스트, **증권사 HTS 내보내기 파일 그대로도 가능**)만 넣으면 한국(KOSPI/KOSDAQ)·
미국(NYSE/NASDAQ) 가격과 재무를 자동 수집하고, 일/주/월봉 캔들 + 이동평균 + **Minervini
추세템플릿**으로 선별한 뒤, 매수/미매수 종목 모두의 수익률을 선별 기준일 대비로 추적합니다.
선택한 종목은 **미너비니·버핏 등 AI 에이전트**가 각자의 관점으로 분석해 보고서를 남기고,
매매 회고·교훈·원칙은 다음 매수 시점에 자동으로 다시 떠올려 줍니다.

## 핵심 기능
- **📥 유니버스 업로드** — 티커 CSV(HTS 내보내기 포함) → 가격 자동 수집, 선별 기준일(기회비용 기준점) 고정
- **📈 차트 선별** — 일/주/월봉 캔들(주봉+월봉 동시 보기, 6~24개월) + 이동평균 + 거래량 + Minervini 8조건 추세템플릿 배지, 원클릭 `선택/선택안함`
- **🔬 정성 분석** — 분기/연도 매출·영업이익 추이(+영업이익률·성장률), 사업 내용·워크플로우 메모
- **🌐 매크로 비교** — 글로벌/종목별 매크로 thesis·근거·국면, 전 종목 비교표
- **💵 매수 기록** — 결정 시점에 과거 매매·동일 섹터·교훈·원칙 체크리스트·에이전트 verdict를 자동 노출
- **📊 수익·기회비용 추적** — 보유(평가손익) / 청산(실현손익) / **모든 후보(선택 vs 패스) 선별일 대비 수익률**
- **📚 회고·원칙** — 매매 교훈 태깅, 승률·기대값 집계, 나만의 매매 원칙 관리
- **🤖 AI 에이전트 분석** — 선택 종목을 마크 미너비니·워렌 버핏·피터 린치·윌리엄 오닐 페르소나가 분석,
  `매수적합/관망/회피 + 확신도` verdict와 마크다운 보고서 저장

손익은 **수익률(%) 중심**으로 집계해 한·미 종목을 한 표에서 비교합니다(환율 환산 없음).

## 설치 & 실행 (로컬)

### 윈도우 (가장 쉬운 방법)
1. [python.org/downloads](https://www.python.org/downloads/)에서 Python 설치 — 설치 화면에서 **"Add python.exe to PATH" 체크 필수**
2. 이 저장소를 받기 (아래 중 하나)
   - Git 사용: `git clone https://github.com/chadol0130-arch/minervini_senei.git`
   - 또는 GitHub에서 `Code → Download ZIP` 후 압축 해제
3. 폴더 안의 **`start.bat` 더블클릭** — 패키지 설치와 실행이 자동으로 진행되고 브라우저가 열립니다

이후에는 언제든 `start.bat`만 더블클릭하면 됩니다. 종료는 검은 창에서 `Ctrl+C` 또는 창 닫기.

### Claude Code로 조작하기 (선택, 권장)
[claude.com/claude-code](https://claude.com/claude-code)에서 Claude Code를 설치하면:
- 폴더 안의 **`claude-start.bat` 더블클릭** → 이 프로젝트를 이해한 Claude가 바로 뜹니다.
  (또는 터미널에서 `cd 프로젝트폴더` 후 `claude` 입력 — 같은 것입니다)
- "앱 실행해줘", "테스트 돌려줘", "버핏 에이전트 말투 바꿔줘" 처럼 말로 시키면 됩니다.
  프로젝트 가이드(`CLAUDE.md`)가 들어 있어 Claude가 구조를 이미 알고 시작합니다.
- 🤖 **AI 에이전트 분석의 LLM도 이 설치로 자동 연결**됩니다 (별도 API 키 불필요).

### macOS / Linux
```bash
pip install -r requirements.txt

# (선택) 한국 재무를 쓰려면 OpenDART 무료 키 설정
cp .env.example .env
#   .env 안에 OPENDART_API_KEY=발급받은키   (https://opendart.fss.or.kr/)

streamlit run app.py
```
브라우저가 열리면 좌측 사이드바에서 단계별 페이지를 이동합니다.
샘플 유니버스: `data/samples/sample_universe.csv`

> 🔑 **OpenDART 키는 한국 재무(매출·영업이익) 수집에만 필요**합니다.
> 키가 없어도 가격·차트·추세템플릿·매매기록·기회비용 추적은 모두 동작합니다.

## CSV 형식
두 가지 형식을 자동 인식합니다.

**① 간단 형식** — 헤더에 `ticker` 컬럼(선택: `name`)만 있으면 됩니다.
```csv
ticker,name
005930,삼성전자
AAPL,Apple
```

**② 증권사 HTS 내보내기** — 관심종목 등을 CSV로 내보낸 파일을 **그대로** 업로드하면 됩니다.
`Version=1.0` 첫 줄, CP949(한글) 인코딩, `'BDL`처럼 어퍼스트로피가 붙은 `종목코드`,
한글 `종목명`을 자동 처리하고 등락·거래량 등 나머지 컬럼은 무시합니다.
`업종` 컬럼이 있으면 저장되어 업종 필터·업종별 비교·동일 섹터 학습에 쓰입니다.

- 한국: 6자리 코드(`005930`). 키움식 `A005930`·`KP005930/KQ035720` 접두어와
  엑셀에서 앞자리 0이 사라진 `5930`도 자동 보정합니다. 업종이 비어 있으면 KRX 상장목록에서 자동 보완.
- 미국: 심볼(`AAPL`). 시장은 코드 형식으로 자동 판별됩니다.

## AI 에이전트 분석
**🤖 Agent Analysis** 페이지에서 `선택`한 종목을 페르소나 에이전트가 분석합니다.
가격·추세템플릿·RS·재무·**내가 쓴 정성/매크로 메모**까지 컨텍스트로 전달되고, 각 에이전트는
`매수적합/관망/회피 + 확신도 n/10` verdict와 근거·리스크 보고서를 남깁니다.

LLM 연결은 자동 감지됩니다 (추가 설정 없이 동작하는 걸 우선):
1. `.env`에 `ANTHROPIC_API_KEY`가 있으면 **Anthropic API**
2. 없으면 로컬에 설치된 **`claude` CLI** (Claude Code 구독 그대로 사용)
3. 둘 다 없으면 페이지에 설정 안내만 표시 (다른 기능은 전부 정상 동작)

## 데이터 소스
| 종류 | 한국 | 미국 |
|---|---|---|
| 가격(OHLCV) | FinanceDataReader → yfinance 폴백 | FinanceDataReader → yfinance 폴백 |
| 재무(분기/연도 매출·영업이익) | OpenDART (키 필요) | yfinance |

모든 데이터는 SQLite(`data/journal.db`)에 캐시됩니다. 가격은 누락 구간만 증분 수집하며,
네트워크가 안 되더라도 이미 캐시된 데이터로 차트·추적이 동작합니다.

## 프로젝트 구조
```
config.py                # 경로·캐시 TTL·MA 윈도우·추세템플릿 파라미터·기능 플래그
app.py                   # Streamlit 홈/대시보드
core/
  tickers.py             # 시장 감지 + 티커 정규화 (.KS/.KQ 캐시 조회)
  providers/             # 가격(FDR/yf) · 재무(yf/DART) provider + registry(폴백)
  db/{schema,engine,repo}.py  # SQLite 스키마 / 엔진 / CRUD
  prices.py              # 캐시-or-fetch OHLCV, 주봉/월봉 리샘플
  fundamentals.py        # 재무 캐시 + 추이(영업이익률·성장률) 계산
  charts.py              # 캔들 차트 + Minervini 추세템플릿
  screening.py           # 세션/결정 + 선별가 앵커링
  analysis.py            # 정성분석·매크로 CRUD
  trades.py              # 매수/매도 + 실현손익(%)
  performance.py         # 기회비용(%)·포지션 평가(%)·RS 백분위·집계
  learning.py            # 과거기록 조회·원칙·교훈·집계 (학습 루프)
  agents.py              # AI 페르소나 에이전트 (컨텍스트 빌더·프로바이더·verdict)
  uiutil.py              # Streamlit 공통 헬퍼
pages/                   # Streamlit 멀티페이지 (1~8)
tests/                   # 티커/CSV/리샘플/추세템플릿/기회비용/에이전트 단위테스트
data/samples/            # 예시 CSV
```

## Minervini 추세템플릿 (8조건)
종가 > 150·200일선 / 150 > 200 / 200일선 상승 / 50 > 150 > 200 정배열 / 종가 > 50일선 /
52주 저점 +30% 이상 / 52주 고점의 75% 이상 / 상대강도(RS) ≥ 70.
※ RS는 업로드한 유니버스 내 12개월 수익률 백분위로 **근사**한 값입니다(IBD 정식 RS 아님).

## 테스트
```bash
python -m pytest
```

## 비고
- 데이터 수집은 외부 API(FinanceDataReader/yfinance/OpenDART)를 사용하므로 인터넷 연결이 필요합니다.
  방화벽/프록시 환경에서는 해당 호스트 접근을 허용해야 합니다.
- `data/journal.db`와 `.env`는 개인 데이터/비밀이라 git에 포함되지 않습니다.
