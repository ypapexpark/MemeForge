# MemeForge Design Document

**Product name:** MemeForge (밈포지)  
**Tagline:** 웃긴 얼굴 합성 · 사진/영상 합성 · 자연어 파이프라인  
**Status:** personal_free MVP (isolated project)  
**Repo root:** `/Users/ghp/Projects/MemeForge` (standalone — not part of GodOfTrading)

---

## 1. Product intent

사용자가 원하는 핵심:

> 원본 영상 + 얼굴 사진 → 웃긴(밈 품질) 합성 영상  
> + 사진 오버레이 / 자막 / 자연어로 이미지 생성·파이프라인

**아닌 것:** Kling/Seedance급 파운데이션 모델 자체 학습·운영  
**인 것:** 웹 스튜디오 + 로컬/서버 렌더 파이프라인 + (옵션) 외부 이미지 API

### Positioning

- 초반 UX: Premiere 타임라인 복제 ❌ → **업로드 → 명령/프리셋 → 결과** ⭕
- 품질 목표 day-1: **밈급** (OpenCV). 이후 InsightFace/FaceFusion으로 엔진 교체 가능.
- 법적: 본인·동의 얼굴 중심. 유명인 무단 사칭 합성은 제품 기본 경로에서 권장하지 않음.

---

## 2. Modes & cost

| Mode | 용도 | 크레딧 |
|---|---|---|
| `personal_free` | 본인 로컬 사용 (현재) | 차감 없음. job에 `estimated_cost_units`만 기록 |
| `commercial_credits` | 상용화 시 | 유저 ledger reserve/capture (미구현 체크리스트) |

연산비 주체:

- 외부 API 호출 → 운영자 계정 청구 → 유저에게 소매(크레딧)
- 로컬 CPU/GPU 스왑·FFmpeg → 운영자 머신 비용

무료 오픈소스 모델 ≠ 무한 공짜 실행. **모델 파일과 실행 비용은 별개.**

---

## 3. Architecture

```text
Browser (static UI)
   │  X-Access-Token
   ▼
FastAPI (app/)
   ├── /api/upload   → data/uploads/
   ├── /api/jobs     → SQLite queue + worker loop
   └── /api/files/*  → uploads & outputs (token required)
         │
         ▼
   workers/
     face_swap  (OpenCV Haar + seamlessClone + color match)
     compose    (FFmpeg overlay + subtitle PNG)
     image_gen  (OpenAI if key else placeholder)
     pipeline   (intent parse → chain workers)
```

### Stack

- Backend: Python 3.9+, FastAPI, uvicorn, SQLite
- Media: FFmpeg / ffprobe (shell=False argv only), OpenCV headless 4.x, Pillow
- Frontend: single-page static (`app/static`)

### Isolation rules

1. **Own directory & own git repo** — never commit into GodOfTrading or monorepo paths.
2. **Own port** — default `127.0.0.1:8790` (avoid collisions with other local apps).
3. **Own data dir** — `./data` relative to this repo only.
4. **No shared DB / shared secrets** with other projects.

---

## 4. Job types

| job_type | Inputs | Output |
|---|---|---|
| `face_swap` | video + face image | mp4 |
| `compose` | video + optional image + subtitle/position/scale | mp4 |
| `image_gen` | prompt | png |
| `pipeline` | command (+ optional media) | mp4/png via chain |

Pipeline intents (KR/EN keywords): face swap, image gen, overlay, subtitle.

---

## 5. Security (day-1)

See `SECURITY.md`. Summary:

- Shared access token (`X-Access-Token`, constant-time compare)
- Upload allowlist + magic-byte sniff + size limit
- Path resolve under base only
- FFmpeg never `shell=True`
- CORS localhost only
- Rate limit + concurrent job backpressure
- Secrets only in server `.env`

---

## 6. Roadmap

1. **Now:** personal_free MVP, meme-grade swap, compose, pipeline, cancel job  
2. **Next:** InsightFace engine behind same `face_swap` API  
3. **Later:** accounts + credits ledger + object storage + public HTTPS  

---

## 7. Naming

| 항목 | 값 |
|---|---|
| English | **MemeForge** |
| Korean informal | 밈포지 |
| Package / paths | `app/`, token storage key `memeforge_token` |
| Logo mark | `MF` |

이름 변경 시 이 문서 + README + UI brand 문자열을 함께 수정한다.
