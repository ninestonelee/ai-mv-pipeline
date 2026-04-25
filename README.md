# MV Clip Factory

> AI 뮤직비디오 제작 파이프라인 — Claude Code Skill
> 음악 + 레퍼런스 영상에서 최종 MV까지 7단계 자동화

[![Version](https://img.shields.io/badge/version-3.0.0-blue.svg)](./SKILL.md)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)
[![Skill](https://img.shields.io/badge/Claude%20Code-Skill-purple.svg)](https://docs.anthropic.com/en/docs/claude-code/skills)

## 무엇인가

**왕사님 MV 시행착오** (72시간, $34) → **3원칙 도출** → **현재** (12시간, $20)로 단축한 노하우를 그대로 코드화한 [Claude Code Skill](https://docs.anthropic.com/en/docs/claude-code/skills)입니다.

음원 한 개와 레퍼런스 영상만 있으면, 가사 작성부터 스토리보드, 이미지 생성, 영상 클립 생성, 최종 편집까지 한 번에 진행할 수 있습니다.

## 핵심 원칙 3가지

1. **음원 먼저, 씬 나중** — librosa로 RMS·비트 분석 후 씬 분할
2. **한 번에 확정, 한 번에 생성** — `--dry-run`으로 확인, 한 번에 일괄 생성
3. **1장 테스트, N장 실행** — 도구 선택 전 대표 1장으로 비교 (Veo/Kling/fal.ai)

## 7단계 파이프라인

```
1. 음원 확보       → music.wav
2. 가사 작성       → lyrics.md
3. 씬 분할 (librosa) → scenes.json
4. 스토리보드      → storyboard/
5. 이미지 일괄 생성 → images/  (Flux 2 Pro / Qwen / Wan)
6. 영상 클립 생성   → clips/   (Veo 3 / Wan 2.2 폴백)
7. 최종 MV 컴포지션 → output/MV.mp4 (build_mv.sh)
```

## 설치

### Claude Code 글로벌 스킬로
```bash
git clone https://github.com/<owner>/mv-clip-factory.git ~/.claude/skills/mv-clip-factory
```

### 프로젝트 로컬 스킬로
```bash
cd <your-project>
git clone https://github.com/<owner>/mv-clip-factory.git .claude/skills/mv-clip-factory
```

## 사용법

Claude Code 세션에서 자연어로:

> "이 음원으로 MV 만들고 싶어"
> "레퍼런스: youtube.com/xxx, 음원: ./music.wav"

스킬이 자동 활성화되어 7단계 파이프라인을 안내합니다.

## 폴더 구조

```
mv-clip-factory/
├── SKILL.md                   # Claude Code Skill 정의 (3원칙 + 7단계)
├── README.md                  # 이 파일
├── LICENSE                    # MIT
├── scripts/
│   ├── images/                # 이미지 생성 (Flux 2 Pro, Qwen, Wan)
│   ├── clips/                 # 영상 클립 생성
│   │   └── veo3/              # Google Veo 3 (단일/배치)
│   └── build_mv.sh            # ffmpeg 기반 최종 MV 컴포지션
├── examples/                  # 사용 예시
└── docs/
    └── NOTE.md                # Ragnarok2 MV 작업 노트
```

## 의존성

- Python 3.10+
- ffmpeg
- librosa (음원 분석)
- API 키:
  - `FAL_KEY` (fal.ai - Flux 2 Pro, Wan 2.2)
  - `GEMINI_API_KEY` (Google Veo 3)
  - 그 외 사용 모델별

## 환경변수

`.env` 파일에 다음 키를 설정하세요 (`.env.example` 참조):

```bash
FAL_KEY=your_fal_key
GEMINI_API_KEY=your_gemini_key
```

## 라이선스

MIT — 자유롭게 사용·수정·배포 가능.

## Changelog

- **v3.0.0** (2026-04-25): 실행 스크립트 통합. Ragnarok2 MV 실전 코드 흡수. GitHub 공개.
- **v2.0.0**: gstack 통합 포인트 추가, 공유 모듈 마커 삽입.
- **v1.0.0**: 초기 릴리즈 (왕사님 MV 시행착오 기반).

## 크레딧

왕사님 MV (1차 시행착오) → 도깨비 MV → 파리대사관 → Ragnarok2 MV (실전 검증) 과정에서 도출.
