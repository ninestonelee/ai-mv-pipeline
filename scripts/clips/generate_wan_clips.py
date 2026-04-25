#!/usr/bin/env python3
"""Generate image-to-video clips with fal.ai Wan 2.2 for this project."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import fal_client
import httpx


PROJECT_DIR = Path(__file__).resolve().parents[1]
WORKSPACE_DIR = PROJECT_DIR.parent
DEFAULT_STORYBOARD = PROJECT_DIR / "storyboard" / "prompts.json"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "clips"
DEFAULT_ENV_FILE = WORKSPACE_DIR / ".env"
DEFAULT_MODEL_ID = os.environ.get(
    "WAN_MODEL_ID",
    "fal-ai/wan/v2.2-a14b/image-to-video",
)


def load_project_config() -> dict[str, Any]:
    config_path = PROJECT_DIR / "project.json"
    if not config_path.exists():
        return {}
    return json.loads(config_path.read_text(encoding="utf-8"))


PROJECT_CONFIG = load_project_config()
DEFAULT_IMAGE_DIR = PROJECT_DIR / PROJECT_CONFIG.get("image_dir", "images")


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


def load_storyboard(storyboard_path: Path) -> list[dict[str, Any]]:
    payload = json.loads(storyboard_path.read_text(encoding="utf-8"))
    clips: list[dict[str, Any]] = []

    if "scenes" not in payload:
        for index, (filename, prompt_bundle) in enumerate(payload.items(), start=1):
            clips.append(
                {
                    "scene": None,
                    "scene_title": "",
                    "id": f"clip_{index:02d}",
                    "filename": filename,
                    "prompt": prompt_bundle.get("en", ""),
                    "prompt_ko": prompt_bundle.get("ko", ""),
                }
            )
        return clips

    for scene in payload.get("scenes", []):
        for image in scene.get("images", []):
            clips.append(
                {
                    "scene": scene.get("scene"),
                    "scene_title": scene.get("title", ""),
                    "id": image["id"],
                    "filename": image["filename"],
                    "prompt": image.get("video_prompt") or image.get("prompt_en", ""),
                    "prompt_ko": image.get("prompt_ko", ""),
                }
            )

    return clips


def build_output_name(index: int, total: int, filename: str) -> str:
    del index, total
    stem = Path(filename).stem
    return f"{stem}.mp4"


def select_targets(clips: list[dict[str, Any]], ids: set[str], limit: int | None) -> list[tuple[int, dict[str, Any]]]:
    selected: list[tuple[int, dict[str, Any]]] = []

    for index, clip in enumerate(clips, start=1):
        output_name = build_output_name(index, len(clips), clip["filename"])
        if ids:
            candidates = {
                str(index),
                clip["id"],
                clip["filename"],
                Path(clip["filename"]).stem,
                output_name,
            }
            if not (ids & candidates):
                continue
        selected.append((index, clip))
        if limit is not None and len(selected) >= limit:
            break

    return selected


def extract_video_url(result: dict[str, Any]) -> str:
    candidates = [
        result.get("video"),
        result.get("video_url"),
    ]

    for candidate in candidates:
        if isinstance(candidate, str) and candidate:
            return candidate
        if isinstance(candidate, dict):
            url = candidate.get("url")
            if isinstance(url, str) and url:
                return url

    videos = result.get("videos")
    if isinstance(videos, list) and videos:
        first = videos[0]
        if isinstance(first, str) and first:
            return first
        if isinstance(first, dict):
            url = first.get("url")
            if isinstance(url, str) and url:
                return url

    raise ValueError(f"Could not find a video URL in response keys: {sorted(result.keys())}")


def download_file(url: str, output_path: Path) -> None:
    with httpx.Client(follow_redirects=True, timeout=300.0, verify=False) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with output_path.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate fal.ai Wan 2.2 clips for 0404_Ragnarok2_MV.")
    parser.add_argument("--storyboard", type=Path, default=DEFAULT_STORYBOARD, help="Path to storyboard/prompts.json")
    parser.add_argument("--image-dir", type=Path, default=DEFAULT_IMAGE_DIR, help="Directory containing source images")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory for output mp4 clips")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE, help="Path to .env file containing FAL_KEY")
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID, help="fal.ai application id for Wan image-to-video")
    parser.add_argument("--aspect-ratio", default="16:9", help="Requested aspect ratio")
    parser.add_argument("--resolution", default="720p", help="Requested output resolution")
    parser.add_argument("--limit", type=int, help="Generate only the first N selected clips")
    parser.add_argument("--ids", help="Comma-separated ids, filenames, output names, or numeric indexes")
    parser.add_argument("--force", action="store_true", help="Overwrite existing output files")
    parser.add_argument("--dry-run", action="store_true", help="Print the generation plan without calling fal.ai")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file(args.env_file)

    if not os.environ.get("FAL_KEY"):
        print(f"FAL_KEY is missing. Set it in the environment or in {args.env_file}.", file=sys.stderr)
        return 1

    clips = load_storyboard(args.storyboard)
    if not clips:
        print(f"No clips found in {args.storyboard}.", file=sys.stderr)
        return 1

    selected_ids = {part.strip() for part in (args.ids or "").split(",") if part.strip()}
    selected = select_targets(clips, selected_ids, args.limit)
    if not selected:
        print("No matching clips selected.", file=sys.stderr)
        return 1

    args.output_dir.mkdir(parents=True, exist_ok=True)
    total = len(clips)

    print(f"Storyboard: {args.storyboard}")
    print(f"Image dir : {args.image_dir}")
    print(f"Output dir: {args.output_dir}")
    print(f"Model     : {args.model_id}")
    print(f"Targets   : {len(selected)} / {total}")

    for index, clip in selected:
        image_path = args.image_dir / clip["filename"]
        output_name = build_output_name(index, total, clip["filename"])
        output_path = args.output_dir / output_name

        print("")
        print(f"[{index:02d}/{total}] {clip['id']} -> {output_name}")
        print(f"  scene  : {clip['scene']} / {clip['scene_title']}")
        print(f"  image  : {image_path}")
        print(f"  prompt : {clip['prompt']}")

        if not image_path.exists():
            print("  status : missing image")
            continue

        if output_path.exists() and not args.force:
            print("  status : skip existing")
            continue

        if args.dry_run:
            print("  status : dry-run")
            continue

        print("  status : uploading image")
        image_url = fal_client.upload_file(str(image_path))

        print("  status : generating")
        result = fal_client.subscribe(
            args.model_id,
            arguments={
                "image_url": image_url,
                "prompt": clip["prompt"],
                "aspect_ratio": args.aspect_ratio,
                "resolution": args.resolution,
            },
            with_logs=True,
        )

        video_url = extract_video_url(result)
        print(f"  status : downloading {video_url}")
        download_file(video_url, output_path)
        print(f"  saved  : {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
