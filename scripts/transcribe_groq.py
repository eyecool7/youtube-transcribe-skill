#!/usr/bin/env python3
"""
YouTube 영상 트랜스크립션 스크립트
- 오디오를 10분 단위 청크로 분할
- Groq Whisper API로 트랜스크립션
- 진행 상황 저장 (중단 후 이어받기 가능)
- 결과를 마크다운 파일로 출력

사용법:
  GROQ_API_KEY="your_key" python3 transcribe_groq.py \\
    --audio source_audio.mp3 \\
    --output transcript.md \\
    --language en \\
    --title "영상 제목" \\
    --url "https://youtube.com/watch?v=..."
"""

import os
import subprocess
import json
import time
import sys
import argparse
import re
from pathlib import Path


def get_args():
    parser = argparse.ArgumentParser(description="Groq Whisper 트랜스크립션")
    parser.add_argument("--audio", required=True, help="입력 오디오 파일 경로")
    parser.add_argument("--output", default="transcript.md", help="출력 마크다운 파일 경로")
    parser.add_argument("--language", default="en", help="오디오 언어 (en, ko, ja 등)")
    parser.add_argument("--title", default="Transcript", help="문서 제목")
    parser.add_argument("--url", default="", help="원본 YouTube URL")
    parser.add_argument("--chunk-dir", default=None, help="청크 저장 디렉토리")
    parser.add_argument("--chunk-duration", type=int, default=600, help="청크 길이(초), 기본 600(10분)")
    return parser.parse_args()


def split_audio(audio_file, chunks_dir, chunk_duration):
    """오디오를 청크로 분할"""
    chunks_dir.mkdir(exist_ok=True)

    result = subprocess.run(
        ["ffmpeg", "-i", str(audio_file)],
        capture_output=True, text=True
    )
    duration_line = [l for l in result.stderr.split("\n") if "Duration" in l][0]
    parts = duration_line.split("Duration:")[1].split(",")[0].strip().split(":")
    total_seconds = int(float(parts[0])) * 3600 + int(float(parts[1])) * 60 + float(parts[2])

    num_chunks = int(total_seconds // chunk_duration) + 1
    print(f"Total duration: {total_seconds:.0f}s → {num_chunks} chunks of {chunk_duration}s")

    existing = sorted(chunks_dir.glob("chunk_*.mp3"))
    if len(existing) >= num_chunks:
        print(f"Already have {len(existing)} chunks, skipping split.")
        return sorted(chunks_dir.glob("chunk_*.mp3"))

    for i in range(num_chunks):
        start = i * chunk_duration
        chunk_path = chunks_dir / f"chunk_{i:03d}.mp3"
        if chunk_path.exists():
            print(f"  Chunk {i:03d} exists, skipping")
            continue
        print(f"  Splitting chunk {i:03d}/{num_chunks-1} (start={start}s)...")
        subprocess.run([
            "ffmpeg", "-y", "-i", str(audio_file),
            "-ss", str(start), "-t", str(chunk_duration),
            "-acodec", "libmp3lame", "-ab", "64k", "-ar", "16000", "-ac", "1",
            str(chunk_path)
        ], capture_output=True)

    return sorted(chunks_dir.glob("chunk_*.mp3"))


def transcribe_chunk(chunk_path, api_key, language, max_retries=10):
    """Groq Whisper API로 청크 트랜스크립션"""
    for attempt in range(max_retries):
        try:
            result = subprocess.run([
                "curl", "-s", "-X", "POST",
                "https://api.groq.com/openai/v1/audio/transcriptions",
                "-H", f"Authorization: Bearer {api_key}",
                "-F", f"file=@{chunk_path}",
                "-F", "model=whisper-large-v3",
                "-F", f"language={language}",
                "-F", "response_format=verbose_json",
            ], capture_output=True, text=True, timeout=300)

            data = json.loads(result.stdout)

            if "error" in data:
                error_msg = data["error"].get("message", str(data["error"]))
                if "rate_limit" in error_msg.lower() or "Rate limit" in error_msg:
                    match = re.search(r'(\d+)m(\d+\.?\d*)s', error_msg)
                    if match:
                        wait = int(match.group(1)) * 60 + float(match.group(2)) + 5
                    else:
                        wait = 300
                    print(f"    Rate limited. Waiting {wait:.0f}s ({wait/60:.1f}min)...")
                    time.sleep(wait)
                    continue
                else:
                    print(f"    API error: {error_msg}")
                    if attempt < max_retries - 1:
                        time.sleep(10)
                        continue
                    return None

            return data.get("text", "")

        except (json.JSONDecodeError, subprocess.TimeoutExpired) as e:
            print(f"    Error: {e}, retrying in 10s...")
            time.sleep(10)

    return None


def format_timestamp(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def main():
    args = get_args()
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        print("Error: GROQ_API_KEY not set")
        sys.exit(1)

    audio_file = Path(args.audio)
    if not audio_file.exists():
        print(f"Error: Audio file not found: {audio_file}")
        sys.exit(1)

    output_file = Path(args.output)
    chunks_dir = Path(args.chunk_dir) if args.chunk_dir else audio_file.parent / "audio_chunks"
    progress_file = audio_file.parent / "transcribe_progress.json"
    log_file = audio_file.parent / "transcribe_log.txt"

    # Logging
    class Logger:
        def __init__(self, log_path):
            self.terminal = sys.stdout
            self.log = open(log_path, "a")
        def write(self, message):
            self.terminal.write(message)
            self.log.write(message)
            self.log.flush()
        def flush(self):
            self.terminal.flush()
            self.log.flush()

    sys.stdout = Logger(log_file)

    print("=== Step 1: Splitting audio ===")
    chunks = split_audio(audio_file, chunks_dir, args.chunk_duration)
    print(f"Total chunks: {len(chunks)}")

    print("\n=== Step 2: Transcribing via Groq ===")
    progress = {}
    if progress_file.exists():
        with open(progress_file) as f:
            progress = json.load(f)

    for i, chunk in enumerate(chunks):
        chunk_name = chunk.name
        if chunk_name in progress:
            print(f"  [{i+1}/{len(chunks)}] {chunk_name} — already done, skipping")
            continue

        print(f"  [{i+1}/{len(chunks)}] {chunk_name} — transcribing...")
        text = transcribe_chunk(chunk, api_key, args.language)

        if text:
            progress[chunk_name] = text
            with open(progress_file, "w") as f:
                json.dump(progress, f)
            print(f"    ✓ {len(text)} chars")
        else:
            print(f"    ✗ Failed, will retry on next run")

        time.sleep(2)

    print("\n=== Step 3: Combining transcript ===")
    with open(output_file, "w") as f:
        f.write(f"# {args.title}\n\n")
        if args.url:
            f.write(f"Source: {args.url}\n\n---\n\n")

        for i, chunk in enumerate(chunks):
            chunk_name = chunk.name
            timestamp = format_timestamp(i * args.chunk_duration)
            text = progress.get(chunk_name, "[MISSING]")
            f.write(f"## [{timestamp}]\n\n{text}\n\n---\n\n")

    done = sum(1 for c in chunks if c.name in progress)
    print(f"\nDone! {done}/{len(chunks)} chunks transcribed.")
    print(f"Output: {output_file}")

    if done < len(chunks):
        print("Some chunks failed. Run the script again to retry.")


if __name__ == "__main__":
    main()
