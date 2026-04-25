#!/bin/bash
# 최종 편집 스크립트 — ffmpeg concat + 음원 합성
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CLIP_DIR="$PROJECT_DIR/clips"
OUTPUT_DIR="$PROJECT_DIR/output"
MUSIC="$PROJECT_DIR/music.mp3"

mkdir -p "$OUTPUT_DIR"

# 1. concat 목록 생성
CONCAT_LIST="$OUTPUT_DIR/concat_list.txt"
> "$CONCAT_LIST"
for f in $(find "$CLIP_DIR" -maxdepth 1 -type f -name '*.mp4' | sort); do
    echo "file '$f'" >> "$CONCAT_LIST"
done

CLIP_COUNT=$(wc -l < "$CONCAT_LIST" | tr -d ' ')
if [ "$CLIP_COUNT" -eq 0 ]; then
    echo "❌ clips/ 폴더에 mp4 클립이 없습니다."
    exit 1
fi
echo "📎 $CLIP_COUNT개 클립 발견"

# 2. concat (영상만)
echo "🔗 클립 이어붙이기..."
ffmpeg -y -f concat -safe 0 -i "$CONCAT_LIST" \
    -c:v libx264 -preset fast -crf 23 -pix_fmt yuv420p \
    -an "$OUTPUT_DIR/final.mp4"

# 3. 음원 합성 (music.mp3 존재 시)
if [ -f "$MUSIC" ]; then
    echo "🎵 음원 합성..."
    VIDEO_DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUTPUT_DIR/final.mp4")
    ffmpeg -y -i "$OUTPUT_DIR/final.mp4" -i "$MUSIC" \
        -c:v copy -c:a aac -b:a 192k \
        -t "$VIDEO_DUR" -shortest \
        "$OUTPUT_DIR/final_with_music.mp4"
    echo "✅ output/final_with_music.mp4 생성"
else
    echo "ℹ️  music.mp3 없음 — 음원 합성 건너뜀"
fi

# 4. 자막 합성 (subtitles.srt 존재 시)
SRT="$OUTPUT_DIR/subtitles.srt"
if [ -f "$SRT" ]; then
    INPUT="$OUTPUT_DIR/final.mp4"
    [ -f "$OUTPUT_DIR/final_with_music.mp4" ] && INPUT="$OUTPUT_DIR/final_with_music.mp4"
    echo "📝 자막 합성..."
    ffmpeg -y -i "$INPUT" \
        -vf "subtitles=$SRT:force_style='FontSize=24,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BorderStyle=3,Outline=2'" \
        -c:a copy "$OUTPUT_DIR/final_subtitled.mp4"
    echo "✅ output/final_subtitled.mp4 생성"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ 최종 편집 완료!"
ls -lh "$OUTPUT_DIR"/final*.mp4
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
