# ds-paper-study

AI·데이터사이언스 분야의 대표 논문을 매주 골라 정리하는 저장소입니다.

| 폴더 | 내용 |
| --- | --- |
| `docs/` | GitHub Pages로 공개되는 HTML (주간 다이제스트, 학습 노트) |
| `config/` | 추적 분야와 대상 레포 설정 |
| `scripts/backtest/` | 선별 규칙을 과거 데이터로 검증하기 위한 수집 스크립트 |
| `data/backtest/` | 과거 재현용 수집 결과 (GitHub Actions가 저장) |
| `.github/workflows/` | 수집 워크플로 |

## 과거 재현 수집

`scripts/backtest/params.env`의 기간을 고쳐 올리거나 Actions 탭에서 `backtest-collect`를 직접 실행합니다.

- Hugging Face Daily Papers는 날짜별 목록과 업보트를 저장합니다. 업보트는 수집 시점까지 누적된 값입니다.
- GitHub 별 증가량은 star history API의 일별 값을 저장합니다.
