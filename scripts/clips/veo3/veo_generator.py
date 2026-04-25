#!/usr/bin/env python3
"""
Vertex AI Veo 3 — 재사용 가능한 영상 생성 모듈

0331Vertex_Veo3_workflow 프로젝트에서 실전 검증된 코드.
단일 클립 생성, 다운로드, 한번에 생성+다운로드를 클래스로 제공한다.

사용법:
    from veo_generator import Veo3Generator

    gen = Veo3Generator()  # 환경변수에서 자동 로드
    gen.create_and_download("A cinematic shot of...", "./clip_01.mp4")

환경변수:
    VEO_GCP_PROJECT_ID  — GCP 프로젝트 ID
    VEO_GCS_BUCKET      — GCS 버킷 URI (gs://...)
"""

import os
import time
import subprocess
from pathlib import Path


def load_env(env_path=None):
    """프로젝트 .env 파일에서 환경변수를 로드한다."""
    candidates = [env_path, Path(".env"), Path("../.env")]
    for p in candidates:
        if p and Path(p).exists():
            with open(p) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, _, value = line.partition("=")
                        value = value.strip('"').strip("'")
                        os.environ.setdefault(key.strip(), value)
            break


class Veo3Generator:
    """Vertex AI Veo 3 영상 생성기.

    GCP 프로젝트와 GCS 버킷을 사용하여 텍스트→영상을 생성하고
    로컬로 다운로드한다.
    """

    MODELS = {
        "standard": "veo-3.0-generate-preview",
        "fast": "veo-3.0-fast-generate-preview",
        "3.1": "veo-3.1-generate-preview",
    }

    def __init__(self, project_id=None, bucket_uri=None, location="us-central1"):
        """
        Args:
            project_id: GCP 프로젝트 ID (기본: 환경변수 VEO_GCP_PROJECT_ID)
            bucket_uri: GCS 버킷 URI (기본: 환경변수 VEO_GCS_BUCKET)
            location: Vertex AI 리전 (기본: us-central1, 현재 Veo 3 유일 지원)
        """
        from google import genai

        self.project_id = project_id or os.environ.get("VEO_GCP_PROJECT_ID", "")
        self.bucket_uri = bucket_uri or os.environ.get("VEO_GCS_BUCKET", "")
        self.location = location

        if not self.project_id:
            raise ValueError("VEO_GCP_PROJECT_ID를 설정하세요 (.env 또는 환경변수)")
        if not self.bucket_uri:
            raise ValueError("VEO_GCS_BUCKET을 설정하세요 (.env 또는 환경변수)")

        self.client = genai.Client(
            vertexai=True,
            project=self.project_id,
            location=self.location,
        )
        print(f"Vertex AI 연결 완료 (Project: {self.project_id}, Region: {self.location})")

    def generate_video(self, prompt, aspect_ratio="16:9", model="standard"):
        """텍스트 프롬프트로 영상을 생성하고 GCS URI를 반환한다.

        Args:
            prompt: 영상 생성 프롬프트 (영어 권장)
            aspect_ratio: "16:9" (가로) 또는 "9:16" (세로)
            model: "standard" / "fast" / "3.1" 또는 모델 ID 직접 입력

        Returns:
            GCS URI (gs://...)
        """
        from google.genai.types import GenerateVideosConfig

        model_id = self.MODELS.get(model, model)

        print(f"\n영상 생성 요청:")
        print(f"  프롬프트: {prompt[:80]}{'...' if len(prompt) > 80 else ''}")
        print(f"  모델: {model_id} / 비율: {aspect_ratio}")

        operation = self.client.models.generate_videos(
            model=model_id,
            prompt=prompt,
            config=GenerateVideosConfig(
                aspect_ratio=aspect_ratio,
                output_gcs_uri=self.bucket_uri,
            ),
        )

        start = time.time()
        poll_errors = 0
        while not operation.done:
            elapsed = int(time.time() - start)
            print(f"  생성 중... ({elapsed}초)", end="\r")
            time.sleep(15)
            try:
                operation = self.client.operations.get(operation)
                poll_errors = 0
            except Exception as e:
                poll_errors += 1
                if poll_errors >= 5:
                    raise
                print(f"  재연결 대기 ({poll_errors}/5)...")
                time.sleep(15)

        elapsed = int(time.time() - start)

        if operation.error:
            raise RuntimeError(f"영상 생성 실패 ({elapsed}초): {operation.error}")

        if operation.result is None:
            raise RuntimeError(f"결과 없음 — 안전 필터 차단 가능성 ({elapsed}초)")

        gcs_uri = operation.result.generated_videos[0].video.uri
        print(f"  GCS 저장 완료: {gcs_uri} ({elapsed}초)")
        return gcs_uri

    def download_video(self, gcs_uri, local_path):
        """GCS 영상을 로컬로 다운로드한다.

        Args:
            gcs_uri: GCS 경로 (gs://...)
            local_path: 저장할 로컬 파일 경로 (.mp4)
        """
        Path(local_path).parent.mkdir(parents=True, exist_ok=True)
        print(f"  다운로드: {gcs_uri} → {local_path}")

        result = subprocess.run(
            ["gcloud", "storage", "cp", gcs_uri, local_path, "--project", self.project_id],
            capture_output=True, text=True,
        )

        if result.returncode != 0:
            raise RuntimeError(f"다운로드 실패: {result.stderr}")

        size_mb = os.path.getsize(local_path) / (1024 * 1024)
        print(f"  완료: {local_path} ({size_mb:.1f}MB)")
        return local_path

    def create_and_download(self, prompt, local_path, aspect_ratio="16:9", model="standard"):
        """영상 생성 + 다운로드를 한 번에 실행한다.

        Args:
            prompt: 영상 생성 프롬프트
            local_path: 저장할 로컬 파일 경로
            aspect_ratio: 화면비
            model: 모델 선택

        Returns:
            local_path (성공) 또는 None (실패)
        """
        try:
            gcs_uri = self.generate_video(prompt, aspect_ratio, model)
            return self.download_video(gcs_uri, local_path)
        except Exception as e:
            print(f"  오류: {e}")
            return None


if __name__ == "__main__":
    load_env()
    gen = Veo3Generator()
    gen.create_and_download(
        "A cinematic shot of a coffee mug releasing warm steam on a cozy desk",
        "./output_test.mp4",
    )
