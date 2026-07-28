# minervini_senei — Claude Code 프로젝트 가이드

개인 매매 의사결정 루프(리서치 → 차트 선별 → 정성분석 → 매매기록 → 수익·기회비용 추적 → 회고)를
지원하는 **Streamlit 앱**. 사용자는 비개발자이므로 요청을 처리할 때 설명은 쉽게, 실행은 대신 해줄 것.

## 자주 쓰는 명령
```bash
py -m pip install -r requirements.txt   # 의존성 설치 (윈도우; mac/linux는 python3 -m ...)
py -m streamlit run app.py              # 앱 실행 → 브라우저 자동 오픈 (start.bat과 동일)
py -m pytest                            # 단위테스트 (네트워크 불필요, 전부 오프라인)
```
"앱 실행해줘/켜줘" 요청 = `py -m streamlit run app.py` 를 백그라운드로 실행하고 브라우저 접속을 안내.

## 구조 지도
- `config.py` — 경로·캐시·이동평균 윈도우·추세템플릿 파라미터·에이전트(LLM) 설정. 상수 조정은 여기부터.
- `core/tickers.py` — 티커 정규화(한국 6자리/미국 심볼, `'BDL` 어퍼스트로피 제거, 키움 `A005930`·`KP/KQ` 접두어, `.KS/.KQ`)
- `core/ingest.py` — CSV 파싱(간단 형식 + 증권사 HTS 내보내기: CP949, `Version=1.0` 프리앰블, `업종` 컬럼 → securities.sector 저장) → 세션 생성 → 가격 수집. **"CSV가 안 읽혀요" 문제는 여기.**
- `core/providers/` — 가격(FinanceDataReader→yfinance 폴백), 재무(미국 yfinance / 한국 OpenDART 키 필요)
- `core/prices.py` — OHLCV 캐시(누락 구간만 증분 수집), 주봉/월봉 리샘플
- `core/charts.py` — plotly 캔들차트 + **Minervini 추세템플릿 8조건** (조건 수정 시 config.py의 TT_* 상수도 확인)
- `core/screening.py`, `core/performance.py` — 선별 결정, 선별일 대비 수익률(기회비용), RS 백분위
- `core/sectors.py` — **섹터 강도**(최근 상승률)·**세션 간 중복 판정**·**일/주/월 타임라인**. 업종은 `ingest.py`가 CSV `업종`컬럼에서 캡처. "섹터 분석/중복 제외"는 여기 + `pages/11`.
- `core/trades.py`, `core/learning.py` — 매매기록(% 손익), 과거기록·원칙·교훈 조회(학습 루프)
- `core/agents.py` — **AI 페르소나 에이전트** (미너비니/버핏/린치/오닐). 프롬프트는 `PERSONAS` dict.
  LLM 자동감지: ANTHROPIC_API_KEY → 로컬 `claude` CLI 순. **"에이전트 말투/관점 바꿔줘"는 여기.**
- `core/coaching.py` — **매매 코칭**: 전체 매매기록 지표 분석 + 미너비니·라이언·종합 코치 리포트(agents LLM 재사용).
  근거 원칙 임베드(`*_PRINCIPLES` 상수), 제안원칙 파싱. **"코치 원칙/어조 바꿔줘"는 여기.**
- `docs/coaching_minervini_ryan.md` — 코칭 근거가 되는 두 트레이더의 **수집 원칙 코퍼스**(출처 URL 포함).
- `core/brokers/toss.py`, `core/toss_sync.py` — **토스증권 Open API**(읽기 전용: 계좌/보유/체결내역) → 매매일지 FIFO 반영.
- `core/db/` — SQLite 스키마(`schema.py`)·CRUD(`repo.py`). 새 테이블은 `create_all`이 자동 생성.
- `pages/1~8` — Streamlit 페이지 (업로드/차트선별/정성분석/매크로/매수기록/성과/회고/에이전트분석)
- `docs/kiwoom_조건식.md` — **키움 조건검색(0150) 추세추종 전략 레시피 7종** (턴어라운드/삼각수렴/추세템플릿/신고가/눌림목/박스돌파/골든크로스). "조건식·검색식 보여줘/추가해줘" 요청은 이 파일.
- `tests/` — 오프라인 단위테스트. 코드 수정 후 반드시 `py -m pytest` 로 확인.

## 주의사항
- `data/journal.db` 는 사용자의 **개인 매매 기록**이다. 삭제·초기화·커밋 금지 (.gitignore에 이미 제외됨).
- `.env` 에는 API 키가 들어간다. 커밋 금지, 내용 출력 자제.
- 손익·수익률은 **% 중심** 설계(통화 무관, 한·미 혼합 비교). 절대금액 합산 기능을 추가할 땐 환율 처리가 필요함.
- 가격/재무 수집은 외부 API라서 네트워크가 필요하다. 실패해도 캐시된 데이터로 차트·추적은 동작해야 한다(기존 패턴 유지).
- 날짜는 ISO 문자열(YYYY-MM-DD)로 SQLite에 저장한다.
