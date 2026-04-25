#!/usr/bin/env python3
"""Generate storyboard images with fal.ai Qwen Image."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import fal_client
import httpx


PROJECT_DIR = Path(__file__).resolve().parents[1]
WORKSPACE_DIR = PROJECT_DIR.parent
DEFAULT_STORYBOARD = PROJECT_DIR / "storyboard" / "prompts.json"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "images"
DEFAULT_ENV_FILE = WORKSPACE_DIR / ".env"
DEFAULT_MODEL_ID = os.environ.get("QWEN_IMAGE_MODEL_ID", "fal-ai/qwen-image")


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'").strip('"'))


def resolve_character_prompt(image_data: dict, character_lock: dict) -> str:
    characters = image_data.get("characters", [])
    if not characters:
        return ""

    parts: list[str] = []
    for char_ref in characters:
        if "." in char_ref:
            name, timeline = char_ref.split(".", 1)
        else:
            name, timeline = char_ref, "default"

        char_data = character_lock.get(name, {})
        if isinstance(char_data, str):
            parts.append(char_data)
            continue
        if isinstance(char_data, dict):
            desc = char_data.get(timeline, char_data.get("default", ""))
            if desc:
                parts.append(desc)

    return ". ".join(parts)


def build_full_prompt(image_data: dict, style_prefix: str, character_lock: dict) -> str:
    parts = [style_prefix.strip()]
    char_desc = resolve_character_prompt(image_data, character_lock)
    if char_desc:
        parts.append(char_desc)
    parts.append(image_data.get("prompt_en", "").strip())
    return " ".join(part for part in parts if part)


def load_storyboard(storyboard_path: Path) -> tuple[str, dict, list[dict]]:
    payload = json.loads(storyboard_path.read_text(encoding="utf-8"))
    style_prefix = payload.get("style_prefix", "")
    character_lock = payload.get("character_lock", {})
    images: list[dict] = []
    for scene in payload.get("scenes", []):
        for image in scene.get("images", []):
            images.append(image)
    return style_prefix, character_lock, images


def download_image(url: str, output_path: Path) -> None:
    with httpx.Client(follow_redirects=True, timeout=300.0, verify=False) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with output_path.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)


def describe_queue_update(update: object) -> str:
    status = getattr(update, "status", None) or getattr(update, "state", None) or update.__class__.__name__
    position = getattr(update, "queue_position", None)
    eta = getattr(update, "eta", None)

    parts = [str(status)]
    if position is not None:
        parts.append(f"queue={position}")
    if eta is not None:
        parts.append(f"eta={eta}")
    return ", ".join(parts)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Qwen Image outputs for 0404_Ragnarok2_MV.")
    parser.add_argument("--storyboard", type=Path, default=DEFAULT_STORYBOARD, help="Path to storyboard/prompts.json")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory for generated images")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE, help="Path to .env containing FAL_KEY")
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID, help="fal.ai text-to-image model id")
    parser.add_argument("--width", type=int, default=1280, help="Output width")
    parser.add_argument("--height", type=int, default=720, help="Output height")
    parser.add_argument("--num-inference-steps", type=int, default=28, help="Inference steps")
    parser.add_argument("--guidance-scale", type=float, default=2.5, help="Guidance scale")
    parser.add_argument("--negative-prompt", default="blurry, ugly, distorted anatomy, duplicate characters, extra limbs, low detail", help="Negative prompt")
    parser.add_argument("--use-turbo", action="store_true", help="Enable Qwen Image turbo mode")
    parser.add_argument("--start-timeout", type=float, default=30.0, help="Seconds to wait for queue start")
    parser.add_argument("--client-timeout", type=float, default=120.0, help="Seconds to wait for each fal.ai request")
    parser.add_argument("--missing", action="store_true", help="Generate only missing files")
    parser.add_argument("--only", default="", help="Comma-separated filename prefixes (example: 01,02,15)")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts without calling fal.ai")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file(args.env_file)

    if not os.environ.get("FAL_KEY"):
        print(f"FAL_KEY is missing. Set it in the environment or in {args.env_file}.", file=sys.stderr)
        return 1

    style_prefix, character_lock, images = load_storyboard(args.storyboard)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    only_prefixes = [item.strip() for item in args.only.split(",") if item.strip()]
    filtered: list[dict] = []
    for image in images:
        filename = image["filename"]
        if only_prefixes and not any(filename.startswith(prefix) for prefix in only_prefixes):
            continue
        if args.missing and (args.output_dir / filename).exists():
            continue
        filtered.append(image)

    print(f"Project   : {PROJECT_DIR.name}")
    print(f"Storyboard: {args.storyboard}")
    print(f"Output dir: {args.output_dir}")
    print(f"Model     : {args.model_id}")
    print(f"Targets   : {len(filtered)} / {len(images)}")
    print(f"Turbo     : {args.use_turbo}")

    if not filtered:
        print("Nothing to generate.")
        return 0

    for index, image in enumerate(filtered, start=1):
        filename = image["filename"]
        output_path = args.output_dir / filename
        prompt = build_full_prompt(image, style_prefix, character_lock)

        print("")
        print(f"[{index:02d}/{len(filtered)}] {filename}")
        print(f"  characters: {image.get('characters', [])}")
        print(f"  prompt    : {prompt}")

        if args.dry_run:
            print("  status    : dry-run")
            continue

        print("  status    : requesting", flush=True)
        result = fal_client.subscribe(
            args.model_id,
            arguments={
                "prompt": prompt,
                "image_size": {
                    "width": args.width,
                    "height": args.height,
                },
                "num_inference_steps": args.num_inference_steps,
                "guidance_scale": args.guidance_scale,
                "num_images": 1,
                "enable_safety_checker": True,
                "output_format": "jpeg",
                "negative_prompt": args.negative_prompt,
                "acceleration": "none",
                "use_turbo": args.use_turbo,
            },
            with_logs=True,
            start_timeout=args.start_timeout,
            client_timeout=args.client_timeout,
            on_enqueue=lambda request_id, name=filename: print(
                f"  queued    : {name} request_id={request_id}",
                flush=True,
            ),
            on_queue_update=lambda update, name=filename: print(
                f"  queue     : {name} {describe_queue_update(update)}",
                flush=True,
            ),
        )

        images_out = result.get("images", [])
        if not images_out:
            print("  status    : failed (no image in response)")
            continue

        image_url = images_out[0]["url"]
        print(f"  download  : {image_url}", flush=True)
        download_image(image_url, output_path)
        print(f"  saved     : {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
