# MemeForge Design Document

**Product name:** MemeForge (밈포지)  
**Product class:** High-fidelity photo & video generation / editing studio (Higgsfield-class intent)  
**Repo:** `/Users/ghp/Projects/MemeForge` (standalone)  
**Version:** 0.3  

**Roles on every change (this window):** UI/UX designer · fullstack engineer · security engineer

---

## 1. Product pillars (non-negotiable)

1. **고품질·고화질 영상/사진 생성기·편집기**  
   기본 제품 포지션은 “밈 장난감”이 아니라 **스튜디오급 생성·편집 웹앱**이다.
2. **사진 + 동영상 합성**  
   핵심 편집 기능. 사진/그래픽/자막을 영상 타임라인 위에 합성한다.
3. **사실적 얼굴 아이덴티티 전송**  
   인물 사진 → 영상 속 인물 얼굴에 **사실적으로 입히기** (face identity transfer).  
   목표 품질: 데모에서 “실제 그 사람이 찍은 것처럼” 보이는 수준.  
   day-1 엔진: InsightFace + inswapper (ONNX). fallback: OpenCV draft.

### What we are not (yet)

- Kling/Seedance 수준의 **자체 파운데이션 모델 학습**
- 전문가용 Premiere 타임라인 1:1 복제 (1차 UX는 결과 중심 스튜디오)

---

## 2. UX principles

| 원칙 | 적용 |
|---|---|
| Result-first | 업로드 → 품질 티어 → 렌더 → 프리뷰 |
| Core tabs first | Identity · Compose · Generate · Director |
| Honest quality tiers | Studio / Balanced / Draft 라벨을 숨기지 않음 |
| Safety in product | 초상권·동의 가이드를 아이덴티티 탭에 상시 노출 |
| Progress is UX | 장시간 렌더는 상태·취소·최근 작업이 필수 |

시각 톤: 다크 시네마틱, 보라/시안 액센트, 넉넉한 패널, 짧은 한글 카피.

---

## 3. Architecture

```text
Browser (static studio UI)
   │  X-Access-Token
   ▼
FastAPI
   ├── upload / jobs / files
   ├── face_swap  → face_engines/
   │                 insightface (studio)
   │                 opencv (draft fallback)
   ├── compose    → FFmpeg overlay + subtitle
   ├── image_gen  → OpenAI or placeholder
   └── pipeline   → intent chain
```

### Face identity pipeline (studio)

```text
identity photo → detect face (buffalo_l)
video frames   → detect target face
               → inswapper_128 identity transfer
               → H.264 high-quality mux (audio preserve)
```

Models live under `data/models/` (project-local, gitignored).  
Download only from **allowlisted** HTTPS hosts (see `model_bootstrap.py`).

---

## 4. Quality tiers

| Tier | Meaning |
|---|---|
| `studio` | Full-frame InsightFace + CRF 16 encode |
| `balanced` | Full-frame + slightly faster encode |
| `draft` | Stride / OpenCV path for quick preview |

---

## 5. Security (always)

- Shared access token, constant-time compare
- Upload allowlist + magic-byte sniff + size cap
- Path resolve under base only
- FFmpeg `shell=False`
- Model URLs allowlisted (huggingface.co / hf.co only)
- Optional SHA256 pin for inswapper (production)
- Prompt safety filter on image gen
- Secrets only in server `.env`
- Legal UX: consented faces; no celebrity spoofing as default path

---

## 6. Modes & cost

| Mode | Behavior |
|---|---|
| `personal_free` | No credit debit; estimate only |
| `commercial_credits` | Future ledger |

Generation/API cost is always **operator-side** until retail credits exist.

---

## 7. Roadmap

1. **Now:** Studio identity (InsightFace) + compose + gen + director UI  
2. **Next:** Temporal smoothing, multi-face select, mask/tracking compose  
3. **Later:** GPU workers, accounts/credits, public HTTPS, stronger model pin  

---

## 8. Naming

| | |
|---|---|
| English | MemeForge |
| Korean | 밈포지 |
| Mark | MF |
| Job API | `face_swap` (internal) · product language: **아이덴티티 전송** |
