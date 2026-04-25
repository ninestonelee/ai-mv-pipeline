#!/usr/bin/env python3
"""Generate storyboard images with fal.ai FLUX.2 [pro] into a separate comparison folder."""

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
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "images_flux2_pro"
DEFAULT_ENV_FILE = WORKSPACE_DIR / ".env"
DEFAULT_MODEL_ID = "fal-ai/flux-2-pro"
PROMPT_OVERRIDES = {
    "18_fenrir_roar.jpg": (
        "Final Fantasy XVI cinematic realism, Yoshitaka Amano-inspired aesthetic, epic dark fantasy, "
        "dramatic volumetric lighting, 16:9 ultra-wide cinematic composition, muted desaturated color palette "
        "with glowing magical accents, photorealistic CG cutscene quality. "
        "A colossal spectral wolf formed from dark energy and starlight towers over the frozen battlefield. "
        "Majestic close-up of Fenrir lifting its head toward the storm, luminous energy rippling softly around its silhouette, "
        "snow and shadow swirling in the air, distant terrain illuminated by mystical blue light, dramatic fantasy atmosphere."
    ),
    "23_bahamut_summon.jpg": (
        "Final Fantasy XVI cinematic realism, Yoshitaka Amano-inspired aesthetic, epic dark fantasy, "
        "dramatic volumetric lighting, 16:9 ultra-wide cinematic composition, muted desaturated color palette "
        "with glowing magical accents, photorealistic CG cutscene quality. "
        "A gargantuan crystalline dragon emerges through a radiant tear in the sky, wings unfolding across the horizon. "
        "Floating crystal shards and divine geometric light patterns surround the dragon, while the camera pulls back "
        "to reveal its monumental scale above the world. Awe-inspiring high fantasy revelation, no aggression."
    ),
}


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


def build_prompt(image_data: dict, style_prefix: str, character_lock: dict) -> str:
    override = PROMPT_OVERRIDES.get(image_data.get("filename", ""))
    if override:
        return override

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


def soften_prompt(prompt: str) -> str:
    softened = prompt
    replacements = [
        ("armies colliding", "armies converging in a tense magical standoff"),
        ("massive magical explosions", "massive magical bursts of light"),
        ("shockwave rippling outward", "radiant energy rippling outward"),
        ("soldiers thrown into the air", "figures pushed backward by the magical force"),
        ("camera shakes from the impact", "camera trembles with dramatic energy"),
        ("ground-level chaos", "ground-level tension"),
        ("fighting in close quarters", "moving through a close-quarters confrontation"),
        ("debris flying", "debris swirling"),
        ("dark flames", "shadowy energy flames"),
        ("burning city", "city lit by ominous red light"),
        ("destruction", "upheaval"),
        ("roaring", "howling"),
        ("greatsword dragging and sparking", "greatsword trailing glowing embers"),
    ]
    for source, target in replacements:
        softened = softened.replace(source, target)
    return softened


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate FLUX.2 [pro] comparison images.")
    parser.add_argument("--storyboard", type=Path, default=DEFAULT_STORYBOARD, help="Path to storyboard/prompts.json")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory for generated images")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE, help="Path to .env containing FAL_KEY")
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID, help="fal.ai text-to-image model id")
    parser.add_argument("--width", type=int, default=1280, help="Output width")
    parser.add_argument("--height", type=int, default=720, help="Output height")
    parser.add_argument("--limit", type=int, default=10, help="Generate only the first N selected images")
    parser.add_argument("--only", default="", help="Comma-separated filename prefixes (example: 01,02,15)")
    parser.add_argument("--missing", action="store_true", help="Generate only missing files in the output folder")
    parser.add_argument("--safety-tolerance", default="2", choices=["1", "2", "3", "4", "5"], help="FLUX.2 safety tolerance")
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

    if args.limit:
        filtered = filtered[: args.limit]

    print(f"Project   : {PROJECT_DIR.name}")
    print(f"Storyboard: {args.storyboard}")
    print(f"Output dir: {args.output_dir}")
    print(f"Model     : {args.model_id}")
    print(f"Targets   : {len(filtered)} / {len(images)}")

    if not filtered:
        print("Nothing to generate.")
        return 0

    failed: list[str] = []

    for index, image in enumerate(filtered, start=1):
        filename = image["filename"]
        output_path = args.output_dir / filename
        prompt = build_prompt(image, style_prefix, character_lock)

        print("")
        print(f"[{index:02d}/{len(filtered)}] {filename}")
        print(f"  characters: {image.get('characters', [])}")
        print(f"  prompt    : {prompt}")

        if args.dry_run:
            print("  status    : dry-run")
            continue

        candidate_prompts = [(prompt, "original")]
        softened_prompt = soften_prompt(prompt)
        if softened_prompt != prompt:
            candidate_prompts.append((softened_prompt, "softened"))

        generated = False
        for candidate_prompt, label in candidate_prompts:
            try:
                print(f"  status    : requesting ({label})", flush=True)
                result = fal_client.subscribe(
                    args.model_id,
                    arguments={
                        "prompt": candidate_prompt,
                        "image_size": {
                            "width": args.width,
                            "height": args.height,
                        },
                        "safety_tolerance": args.safety_tolerance,
                        "enable_safety_checker": True,
                        "output_format": "jpeg",
                    },
                    with_logs=True,
                )

                images_out = result.get("images", [])
                if not images_out:
                    raise RuntimeError("no image in response")

                image_url = images_out[0]["url"]
                print(f"  download  : {image_url}", flush=True)
                download_image(image_url, output_path)
                print(f"  saved     : {output_path}")
                generated = True
                break
            except Exception as exc:
                print(f"  retry     : {label} failed ({str(exc)[:180]})", flush=True)

        if not generated:
            failed.append(filename)
            print(f"  failed    : {filename}", flush=True)

    if failed:
        print("")
        print(f"Failed ({len(failed)}): {failed}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
