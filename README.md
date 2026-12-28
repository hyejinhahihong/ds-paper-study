# ds-paper-study

AI·데이터사이언스 분야의 대표 논문을 매주 골라 정리하는 저장소입니다.

| 폴더 | 내용 |
| --- | --- |
| `docs/` | GitHub Pages로 공개되는 HTML (주간 다이제스트, 학습 노트) |
| `config/` | 분야 구분, 신호 기준값, 추적 레포 |
| `scripts/collect/` | 매일 신호 값을 저장하는 수집 스크립트 |
| `scripts/weekly/` | 주간 후보 정리 |
| `scripts/backtest/` | 선별 규칙을 과거 데이터로 검증하는 스크립트 |
| `data/daily/`, `data/papers/`, `data/candidates/` | 매일 수집한 값과 후보 기록 |
| `data/backtest/`, `data/eval/` | 과거 재현 결과와 판정 30편 |
| `RUNBOOK.md` | 주간 발행 절차 |

## 매일 수집

`daily-collect` 워크플로가 매일 05:47(KST)에 실행됩니다. Hugging Face 일간 목록의 업보트와 순위, 추적 레포의 별 증가량을 그날 값 그대로 저장하고, 신호가 처음 뜬 항목을 `data/candidates/`에 기록합니다. 기준값은 `config/signals.json`에서 바꿉니다.

## 과거 재현 수집

`scripts/backtest/params.env`의 기간을 고쳐 올리거나 Actions 탭에서 `backtest-collect`를 직접 실행합니다.

- Hugging Face Daily Papers는 날짜별 목록과 업보트를 저장합니다. 업보트는 수집 시점까지 누적된 값입니다.
- GitHub 별 증가량은 star history API의 일별 값을 저장합니다.

## 결과 분석

```
python3 scripts/backtest/analyze.py --start 2026-06-01 --end 2026-11-30
```

- 분야 구분은 `config/tracks.json`의 정규식으로 합니다. 과거 재현용 근사이며, 실제 발행에서는 초록을 읽고 판정합니다.
- 별 증가량 대상은 기간 안에 만들어지고 수집 시점에 별이 많은 레포입니다. 기간 전에 만들어져 뒤늦게 급증한 레포는 빠져 있습니다.
