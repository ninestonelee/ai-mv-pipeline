#!/usr/bin/env python3
"""
Vertex AI Veo 3 — Story JSON 기반 일괄 영상 생성 + ffmpeg concat + 자막

사용법:
  python3 batch_generate.py --story storyboard/prompts.json --output-dir ./clips
  python3 batch_generate.py --story prompts.json --output-dir ./clips --concat --subtitles
  python3 batch_generate.py --story prompts.json --output-dir ./clips --delay 120 --max-retries 5
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

# generate_clip 모듈 재사용
sys.path.insert(0, str(Path(__file__).parent))
from generate_clip import load_env, get_model_id


def generate_single(client, prompt, model_id, aspect_ratio, bucket_uri, project_id,
                    output_path, max_retries=3):
    """단일 클립 생성 + 다운로드. 재시도 포함."""
    from google.genai.types import GenerateVideosConfig

    for attempt in range(1, max_retries + 1):
        try:
            operation = client.models.generate_videos(
                model=model_id,
                prompt=prompt,
                config=GenerateVideosConfig(
                    aspect_ratio=aspect_ratio,
                    output_gcs_uri=bucket_uri,
                ),
            )

            start = time.time()
            while not operation.done:
                elapsed = int(time.time() - start)
                print(f"    생성 중... ({elapsed}초)", end="\r")
                time.sleep(15)
                operation = client.operations.get(operation)

            elapsed = int(time.time() - start)

            if operation.error:
                error_msg = str(operation.error)
                if "RESOURCE_EXHAUSTED" in error_msg and attempt < max_retries:
                    wait = 60 * attempt
                    print(f"    Rate limit! {wait}초 대기 후 재시도 ({attempt}/{max_retries})")
                    time.sleep(wait)
                    continue
                print(f"    실패: {operation.error}")
                return None

            if operation.result is None:
                print(f"    실패: 결과 없음 (안전 필터 차단, {elapsed}초)")
                return None

            gcs_uri = operation.result.generated_videos[0].video.uri
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)

            result = subprocess.run(
                ["gcloud", "storage", "cp", gcs_uri, output_path, "--project", project_id],
                capture_output=True, text=True,
            )

            if result.returncode != 0:
                print(f"    다운로드 실패: {result.stderr}")
                return None

            size_mb = os.path.getsize(output_path) / (1024 * 1024)
            print(f"    완료: {output_path} ({size_mb:.1f}MB, {elapsed}초)")
            return output_path

        except Exception as e:
            if attempt < max_retries:
                wait = 60 * attempt
                print(f"    오류: {e} — {wait}초 후 재시도 ({attempt}/{max_retries})")
                time.sleep(wait)
            else:
                print(f"    최종 실패: {e}")
                return None

    return None


def concat_clips(clip_paths, output_path):
    """ffmpeg으로 클립 이어붙이기"""
    list_file = Path(output_path).parent / "concat_list.txt"
    with open(list_file, "w") as f:
        for path in clip_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")

    cmd = ["ffmpeg", "-f", "concat", "-safe", "0", "-i", str(list_file),
           "-c", "copy", output_path, "-y"]
    result = subprocess.run(cmd, capture_output=True, text=True)

    list_file.unlink(missing_ok=True)

    if result.returncode != 0:
        print(f"  concat 실패: {result.stderr[:200]}")
        return None

    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"  concat 완료: {output_path} ({size_mb:.1f}MB)")
    return output_path


def build_srt(scenes, clip_paths):
    """씬 자막 정보로 SRT 파일 생성"""
    srt_lines = []
    current_time = 0.0
    clip_duration = 8.0  # Veo 3 기본 클립 길이

    for i, (scene, clip) in enumerate(zip(scenes, clip_paths)):
        subtitle = scene.get("subtitle", "").strip()
        if not subtitle or clip is None:
            current_time += clip_duration
            continue

        start = format_srt_time(current_time)
        end = format_srt_time(current_time + clip_duration)

        srt_lines.append(f"{i + 1}")
        srt_lines.append(f"{start} --> {end}")
        srt_lines.append(subtitle)
        srt_lines.append("")

        current_time += clip_duration

    return "\n".join(srt_lines)


def format_srt_time(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def burn_subtitles(input_path, srt_path, output_path):
    """ffmpeg으로 자막 burn-in"""
    # SRT 경로의 특수문자 이스케이프 (ffmpeg subtitles 필터용)
    escaped_srt = str(srt_path).replace("'", "'\\''").replace(":", "\\:")

    cmd = [
        "ffmpeg", "-i", input_path,
        "-vf", f"subtitles={escaped_srt}:force_style='FontName=Noto Sans CJK KR Bold,FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Shadow=1,MarginV=40,Alignment=2'",
        "-c:a", "copy", output_path, "-y"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"  자막 burn-in 실패: {result.stderr[:200]}")
        return None

    print(f"  자막 완료: {output_path}")
    return output_path


def flatten_story(story):
    """중첩 구조(scenes > images > video_prompt)를 플랫 클립 리스트로 변환.
    character_lock 묘사를 video_prompt에 자동 주입."""
    style_prefix = story.get("style_prefix", "")
    character_lock = story.get("character_lock", {})
    scenes = story.get("scenes", [])
    clips = []

    for scene in scenes:
        images = scene.get("images", [])
        # 플랫 구조 폴백 (images 없으면 씬 자체가 클립)
        if not images:
            clips.append({
                "id": scene.get("id", f"scene_{scene.get('scene', 0):02d}"),
                "prompt": scene.get("video_prompt") or scene.get("prompt", ""),
                "filename": scene.get("filename", ""),
                "subtitle": scene.get("prompt_ko", ""),
            })
            continue

        for img in images:
            video_prompt = img.get("video_prompt", "")
            if not video_prompt:
                continue

            # character_lock 묘사 주입
            char_desc_parts = []
            for char_ref in img.get("characters", []):
                if "." in char_ref:
                    name, variant = char_ref.split(".", 1)
                else:
                    name, variant = char_ref, "default"

                lock = character_lock.get(name)
                if isinstance(lock, dict):
                    desc = lock.get(variant) or lock.get("default", "")
                elif isinstance(lock, str):
                    desc = lock
                else:
                    desc = ""
                if desc:
                    char_desc_parts.append(desc)

            # 최종 프롬프트: style_prefix + character descriptions + video_prompt
            parts = []
            if style_prefix:
                parts.append(style_prefix)
            if char_desc_parts:
                parts.append("Characters: " + " | ".join(char_desc_parts))
            parts.append(video_prompt)
            full_prompt = ". ".join(parts)

            # 파일명: 이미지 filename 기반으로 clip 파일명 생성
            img_filename = img.get("filename", "")
            if img_filename:
                clip_filename = Path(img_filename).stem + ".mp4"
            else:
                clip_filename = f"clip_{img.get('id', 'unknown')}.mp4"

            clips.append({
                "id": img.get("id", ""),
                "prompt": full_prompt,
                "filename": clip_filename,
                "subtitle": img.get("prompt_ko", ""),
            })

    return clips


def main():
    parser = argparse.ArgumentParser(description="Vertex AI Veo 3 일괄 영상 생성")
    parser.add_argument("--story", required=True, help="Story JSON 파일 경로")
    parser.add_argument("--output-dir", default="./clips", help="클립 출력 폴더")
    parser.add_argument("--concat", action="store_true", help="클립 자동 이어붙이기")
    parser.add_argument("--subtitles", action="store_true", help="자막 자동 burn-in")
    parser.add_argument("--delay", type=int, default=90, help="요청 간 대기 초 (rate limit)")
    parser.add_argument("--skip-existing", action="store_true", help="기존 클립 건너뛰기")
    parser.add_argument("--model", default="standard", choices=["standard", "fast", "3.1"])
    parser.add_argument("--max-retries", type=int, default=3, help="실패 시 최대 재시도")
    parser.add_argument("--project", default=None, help="GCP 프로젝트 ID")
    parser.add_argument("--bucket", default=None, help="GCS 버킷 URI")
    parser.add_argument("--final-name", default="final", help="최종 파일명 (확장자 제외)")
    parser.add_argument("--only", default=None, help="특정 클립만 생성 (콤마 구분, 예: 01,05,12)")
    parser.add_argument("--dry-run", action="store_true", help="프롬프트만 출력, 실제 생성 안 함")
    args = parser.parse_args()

    load_env()

    project_id = args.project or os.environ.get("VEO_GCP_PROJECT_ID")
    bucket_uri = args.bucket or os.environ.get("VEO_GCS_BUCKET")

    if not args.dry_run and (not project_id or not bucket_uri):
        print("VEO_GCP_PROJECT_ID, VEO_GCS_BUCKET 환경변수를 설정하세요.")
        sys.exit(1)

    # Story JSON 로드 + 플랫화
    with open(args.story) as f:
        story = json.load(f)

    clips = flatten_story(story)
    aspect_ratio = story.get("aspect_ratio", "16:9")
    model_id = get_model_id(args.model)

    # --only 필터
    if args.only:
        only_ids = [s.strip() for s in args.only.split(",")]
        clips = [c for c in clips if any(oid in c["filename"] or oid in c["id"] for oid in only_ids)]

    print(f"=== Vertex AI Veo 3 일괄 생성 ===")
    print(f"  스토리: {args.story} ({len(clips)}클립)")
    print(f"  모델: {model_id}")
    print(f"  비율: {aspect_ratio}")
    print(f"  요청 간격: {args.delay}초")
    if args.dry_run:
        print(f"  [DRY RUN] 프롬프트만 출력합니다.")
    print()

    # dry-run 모드
    if args.dry_run:
        for i, clip in enumerate(clips):
            print(f"[{i+1}/{len(clips)}] {clip['filename']}")
            print(f"    ID: {clip['id']}")
            print(f"    프롬프트: {clip['prompt'][:120]}...")
            print()
        print(f"총 {len(clips)}개 클립, 예상 비용: ~${len(clips) * 0.50:.2f}")
        return

    from google import genai

    # 클라이언트 초기화
    client = genai.Client(vertexai=True, project=project_id, location="us-central1")
    os.makedirs(args.output_dir, exist_ok=True)

    clip_paths = []
    success_count = 0

    for i, clip in enumerate(clips):
        output_path = os.path.join(args.output_dir, clip["filename"])

        # 기존 파일 건너뛰기
        if args.skip_existing and os.path.exists(output_path):
            print(f"[{i+1}/{len(clips)}] {clip['filename']} — 이미 존재, 건너뜀")
            clip_paths.append(output_path)
            success_count += 1
            continue

        if not clip["prompt"]:
            print(f"[{i+1}/{len(clips)}] {clip['filename']} — 프롬프트 없음, 건너뜀")
            clip_paths.append(None)
            continue

        print(f"[{i+1}/{len(clips)}] {clip['filename']}")
        print(f"    프롬프트: {clip['prompt'][:70]}{'...' if len(clip['prompt']) > 70 else ''}")

        result = generate_single(
            client, clip["prompt"], model_id, aspect_ratio, bucket_uri,
            project_id, output_path, args.max_retries,
        )

        clip_paths.append(result)
        if result:
            success_count += 1

        # Rate limit 대기
        if i < len(clips) - 1:
            print(f"    다음 요청까지 {args.delay}초 대기...")
            time.sleep(args.delay)

    print(f"\n=== 결과: {success_count}/{len(clips)}클립 성공 ===")

    # 유효 클립만 필터
    valid_clips = [p for p in clip_paths if p is not None]

    if not valid_clips:
        print("성공한 클립이 없습니다.")
        sys.exit(1)

    # concat
    if args.concat and len(valid_clips) > 1:
        final_path = os.path.join(args.output_dir, f"{args.final_name}.mp4")
        concat_clips(valid_clips, final_path)

        # 자막
        if args.subtitles:
            flat_scenes = [{"subtitle": c["subtitle"]} for c in clips]
            srt_content = build_srt(flat_scenes, clip_paths)
            if srt_content.strip():
                srt_path = os.path.join(args.output_dir, "subtitles.srt")
                with open(srt_path, "w", encoding="utf-8") as f:
                    f.write(srt_content)
                subtitled_path = os.path.join(args.output_dir, f"{args.final_name}_subtitled.mp4")
                burn_subtitles(final_path, srt_path, subtitled_path)

    print("\n완료!")


if __name__ == "__main__":
    main()
