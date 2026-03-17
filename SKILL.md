---
name: youtube-transcribe
description: 자막이 없는 YouTube 영상의 음성을 Groq Whisper API로 트랜스크립션합니다. YouTube URL을 주면 오디오 다운로드 → 청크 분할 → Whisper 트랜스크립션 → 마크다운 결과물 생성까지 자동 수행합니다.
---

# YouTube 영상 트랜스크립션 스킬

## 트리거 조건
사용자가 YouTube 영상의 음성을 텍스트로 변환, 받아적기, 녹취, 트랜스크립션 해달라고 요청할 때 이 스킬을 사용합니다.

## 필수 도구
- `yt-dlp`: YouTube 오디오 다운로드
- `ffmpeg`: 오디오 청크 분할
- `curl`: Groq API 호출
- `python3`: 스크립트 실행

## 환경 변수
- `GROQ_API_KEY`: Groq API 키 (필수). 없으면 사용자에게 요청할 것.

## 워크플로우

### 1단계: 사전 확인
- 사용자에게 YouTube URL 확인
- 먼저 `yt-dlp --list-subs --skip-download <URL>` 으로 자막 유무 확인
- 자막이 있으면: `yt-dlp --write-auto-sub --sub-lang ko --sub-format srt --skip-download` 로 자막 다운로드하고 텍스트 추출 (Whisper 불필요)
- 자막이 없으면: 2단계로 진행

### 2단계: 오디오 다운로드
```bash
yt-dlp -x --audio-format mp3 --audio-quality 96K -o "<output_dir>/source_audio.mp3" "<youtube_url>"
```

### 3단계: 트랜스크립션 스크립트 실행
- 이 스킬 폴더의 `scripts/transcribe_groq.py` 스크립트를 작업 디렉토리에 복사
- 스크립트의 경로 변수들을 작업 디렉토리에 맞게 수정
- 언어는 사용자가 지정하지 않으면 영상 제목/설명에서 자동 판단 (한국어면 `ko`, 영어면 `en`)
- 실행:
```bash
GROQ_API_KEY="<key>" python3 transcribe_groq.py
```

### 4단계: 결과 확인
- 출력 마크다운 파일 생성 확인
- 누락된 청크가 있으면 스크립트 재실행

## 중요 주의사항
- **rate limit**: Groq 무료 tier는 rate limit이 있어 청크당 5~30분 대기 가능. 긴 영상(1시간+)은 수 시간 소요될 수 있음
- **세션 유지 필수**: 백그라운드 실행 시 이 세션을 유지해야 작업이 계속됨. 세션 종료 시 작업도 중단됨. 반드시 사용자에게 "이 세션을 유지해야 합니다"라고 안내할 것
- **이어받기 지원**: progress.json에 진행 상황 저장되므로 중단 후 재실행 시 이어서 진행
- **출력 파일명**: `source_transcript_groq.md` (기본값) 또는 사용자 지정

## 체크리스트
- [ ] YouTube URL 유효성 확인
- [ ] 자막 유무 확인 (있으면 자막 다운로드로 처리)
- [ ] GROQ_API_KEY 설정 확인
- [ ] yt-dlp, ffmpeg 설치 확인
- [ ] 오디오 다운로드 완료
- [ ] 청크 분할 완료
- [ ] 트랜스크립션 완료 (모든 청크)
- [ ] 마크다운 결과 파일 생성 확인
- [ ] 사용자에게 세션 유지 필요성 안내 완료
