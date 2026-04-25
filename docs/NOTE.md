# 대시보드 서버 안내 (Ragnarok2 MV 작업 노트)

이 프로젝트는 **hub_server.py**로 통합 관리됩니다.
개별 server.py를 실행하지 마세요 — 포트 충돌이 발생합니다.

## 허브 서버 실행
```bash
cd <your-video-creator-root>
python3 hub_server.py
# → http://localhost:8787
```

project.json이 있으면 자동으로 이 프로젝트가 허브에 등록됩니다.

## Wan 2.2 클립 생성 예시
```bash
# 프로젝트 루트에서
python3 scripts/images/generate_flux2_pro_images.py --dry-run
python3 scripts/images/generate_flux2_pro_images.py --missing --limit 29
python3 scripts/clips/generate_wan_clips.py --dry-run
python3 scripts/clips/generate_wan_clips.py
```

- `FAL_KEY`는 루트 환경변수 파일 또는 현재 셸에 있어야 합니다.
- 이미지 생성 모델은 `fal-ai/flux-2-pro`입니다.
- 현재 메인 이미지 폴더는 `images_flux2_pro/`입니다.
- 기본 영상 모델은 `fal-ai/wan/v2.2-a14b/image-to-video`입니다.
- 부분 생성 예시: `--ids s03_01,s03_02 --limit 2`

> 이 노트는 Ragnarok2 MV 실전 작업에서 도출된 운영 가이드입니다.
