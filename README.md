# minervini_senei

개인 매매 의사결정 루프를 코드로 만든 **리서치 · 저널링 앱**입니다.

> 리서치 → 차트 선별 → 정성 분석 → 매크로 메모 → 매수 기록 → 수익·기회비용 추적 → **과거 기록을 다음 매매에 반영**

종목 CSV(티커 리스트)만 넣으면 한국(KOSPI/KOSDAQ)·미국(NYSE/NASDAQ) 가격과 재무를 자동 수집하고,
일봉/주봉 캔들 + 이동평균 + **Minervini 추세템플릿**으로 선별한 뒤, 매수/미매수 종목 모두의
수익률을 선별 기준일 대비로 추적합니다. 매매 회고·교훈·원칙은 다음 매수 시점에 자동으로 다시 떠올려 줍니다.

## 핵심 기능
- **📥 유니버스 업로드** — 티커 CSV → 가격 자동 수집, 선별 기준일(기회비용 기준점) 고정
- **📈 차트 선별** — 일/주봉 캔들 + 50/150/200 이동평균 + 거래량 + Minervini 8조건 추세템플릿 배지
- **🔬 정성 분석** — 분기/연도 매출·영업이익 추이(+영업이익률·성장률), 사업 내용·워크플로우 메모
- **🌐 매크로 비교** — 글로벌/종목별 매크로 thesis·근거·국면, 전 종목 비교표
- **💵 매수 기록** — 결정 시점에 과거 매매·동일 섹터·교훈·원칙 체크리스트를 자동 노출
- **📊 수익·기회비용 추적** — 보유(평가손익) / 청산(실현손익) / **모든 후보(선택 vs 패스) 선별일 대비 수익률**
- **📚 회고·원칙** — 매매 교훈 태깅, 승률·기대값 집계, 나만의 매매 원칙 관리

손익은 **수익률(%) 중심**으로 집계해 한·미 종목을 한 표에서 비교합니다(환율 환산 없음).

## 설치 & 실행 (로컬)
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
헤더에 `ticker` 컬럼(선택: `name`)만 있으면 됩니다.
```csv
ticker,name
005930,삼성전자
AAPL,Apple
```
- 한국: 6자리 코드(`005930`). 엑셀에서 앞자리 0이 사라진 `5930`도 자동 보정합니다.
- 미국: 심볼(`AAPL`). 시장은 코드 형식으로 자동 판별됩니다.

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
  prices.py              # 캐시-or-fetch OHLCV, 주봉 리샘플
  fundamentals.py        # 재무 캐시 + 추이(영업이익률·성장률) 계산
  charts.py              # 캔들 차트 + Minervini 추세템플릿
  screening.py           # 세션/결정 + 선별가 앵커링
  analysis.py            # 정성분석·매크로 CRUD
  trades.py              # 매수/매도 + 실현손익(%)
  performance.py         # 기회비용(%)·포지션 평가(%)·RS 백분위·집계
  learning.py            # 과거기록 조회·원칙·교훈·집계 (학습 루프)
  uiutil.py              # Streamlit 공통 헬퍼
pages/                   # Streamlit 멀티페이지 (1~7)
tests/                   # 티커/주봉/추세템플릿/기회비용 단위테스트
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
