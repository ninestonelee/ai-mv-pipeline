#!/usr/bin/env python3
"""
Vertex AI Veo 3 — 단일 프롬프트 → 영상 생성 CLI

사용법:
  python3 generate_clip.py --prompt "A cinematic shot of..." --output ./clip.mp4
  python3 generate_clip.py --prompt "..." --ratio 9:16 --model fast --output ./clip.mp4
"""

import argparse
import os
import sys
import time
import subprocess
from pathlib import Path

def load_env():
    """.env 파일에서 환경변수 로드 (현재 디렉토리 → 상위 디렉토리 순)"""
    env_paths = [
        Path(".env"),
        Path("../.env"),
    ]
    for env_path in env_paths:
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, _, value = line.partition("=")
                        value = value.strip('"').strip("'")
                        os.environ.setdefault(key.strip(), value)
            break

def get_model_id(model_name):
    models = {
        "standard": "veo-3.0-generate-preview",
        "fast": "veo-3.0-fast-generate-preview",
        "3.1": "veo-3.1-generate-preview",
    }
    return models.get(model_name, model_name)

def generate_clip(prompt, output_path, aspect_ratio="16:9", model="standard",
                  project_id=None, bucket_uri=None, location="us-central1"):
    from google import genai
    from google.genai.types import GenerateVideosConfig

    project_id = project_id or os.environ.get("VEO_GCP_PROJECT_ID")
    bucket_uri = bucket_uri or os.environ.get("VEO_GCS_BUCKET")

    if not project_id:
        print("VEO_GCP_PROJECT_ID 환경변수를 설정하세요.")
        sys.exit(1)
    if not bucket_uri:
        print("VEO_GCS_BUCKET 환경변수를 설정하세요.")
        sys.exit(1)

    model_id = get_model_id(model)

    print(f"Vertex AI 연결 중... (Project: {project_id}, Region: {location})")
    client = genai.Client(vertexai=True, project=project_id, location=location)

    print(f"\n영상 생성 요청:")
    print(f"  프롬프트: {prompt[:80]}{'...' if len(prompt) > 80 else ''}")
    print(f"  모델: {model_id}")
    print(f"  비율: {aspect_ratio}")

    operation = client.models.generate_videos(
        model=model_id,
        prompt=prompt,
        config=GenerateVideosConfig(
            aspect_ratio=aspect_ratio,
            output_gcs_uri=bucket_uri,
        ),
    )

    start_time = time.time()
    while not operation.done:
        elapsed = int(time.time() - start_time)
        print(f"  생성 중... ({elapsed}초 경과)", end="\r")
        time.sleep(15)
        operation = client.operations.get(operation)

    elapsed = int(time.time() - start_time)
    print(f"  생성 완료 ({elapsed}초 소요)        ")

    if operation.error:
        print(f"  실패: {operation.error}")
        sys.exit(1)

    if operation.result is None:
        print("  실패: 결과 없음 (안전 필터 차단 가능성)")
        sys.exit(1)

    gcs_uri = operation.result.generated_videos[0].video.uri
    print(f"  GCS 저장: {gcs_uri}")

    # 로컬 다운로드
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    print(f"  다운로드 중: {output_path}")

    result = subprocess.run(
        ["gcloud", "storage", "cp", gcs_uri, output_path, "--project", project_id],
        capture_output=True, text=True,
    )

    if result.returncode != 0:
        print(f"  다운로드 실패: {result.stderr}")
        sys.exit(1)

    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"  완료: {output_path} ({size_mb:.1f}MB)")
    return output_path

def main():
    parser = argparse.ArgumentParser(description="Vertex AI Veo 3 영상 생성")
    parser.add_argument("--prompt", required=True, help="영상 생성 프롬프트 (영어 권장)")
    parser.add_argument("--output", default="output.mp4", help="출력 MP4 경로")
    parser.add_argument("--ratio", default="16:9", choices=["16:9", "9:16"], help="화면비")
    parser.add_argument("--model", default="standard", choices=["standard", "fast", "3.1"], help="모델 선택")
    parser.add_argument("--project", default=None, help="GCP 프로젝트 ID (기본: 환경변수)")
    parser.add_argument("--bucket", default=None, help="GCS 버킷 URI (기본: 환경변수)")
    parser.add_argument("--location", default="us-central1", help="Vertex AI 리전")
    args = parser.parse_args()

    load_env()
    generate_clip(
        prompt=args.prompt,
        output_path=args.output,
        aspect_ratio=args.ratio,
        model=args.model,
        project_id=args.project,
        bucket_uri=args.bucket,
        location=args.location,
    )

if __name__ == "__main__":
    main()
