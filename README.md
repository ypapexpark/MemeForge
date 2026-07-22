# MemeForge (밈포지)

**고화질 사진·영상 생성 · 합성 편집 · 사실적 얼굴 아이덴티티 전송** 웹 스튜디오.

Higgsfield류 **고품질 생성/편집** 제품을 목표로 하며, 세 기둥이 기본입니다.

1. 고품질 영상/사진 생성  
2. 사진 + 동영상 합성  
3. 사진 얼굴을 영상에 **사실적으로** 입히기 (InsightFace studio engine)

> 독립 저장소: GodOfTrading / LinguaFlow 등과 코드를 섞지 마세요.  
> 설계: [`DESIGN.md`](./DESIGN.md) · 보안: [`SECURITY.md`](./SECURITY.md)

| | |
|---|---|
| **버전** | 0.3 |
| **모드** | `personal_free` (지금) |
| **URL** | http://127.0.0.1:8790 |
| **Face engine** | `insightface` (기본) → 실패 시 `opencv` draft |

## 역할 (이 창 기본)

모든 변경은 아래 관점을 동시에 만족해야 합니다.

- **UI/UX 디자이너** — 결과 중심 스튜디오 UX, 품질 티어 정직 노출  
- **풀스택** — FastAPI + static UI + worker 파이프라인  
- **시큐리티 엔지니어** — 토큰, 업로드 검증, 모델 allowlist, path/shell 안전

## 빠른 시작

```bash
cd /Users/ghp/Projects/MemeForge
./scripts/run.sh
# http://127.0.0.1:8790  · 터미널 Token 붙여넣기
```

최초 아이덴티티 렌더 시 `buffalo_l` + `inswapper_128.onnx` 가  
`data/models/` 로 자동 다운로드됩니다 (수 백 MB, 1회).

```bash
./scripts/smoke_test.sh   # compose 경로 스모크
```

## 환경 변수

`.env.example` 참고.

| 변수 | 설명 |
|---|---|
| `APP_ACCESS_TOKEN` | UI/API 비밀 |
| `FACE_SWAP_ENGINE` | `auto` \| `insightface` \| `opencv` |
| `FACE_SWAP_QUALITY` | `studio` \| `balanced` \| `draft` |
| `OPENAI_API_KEY` | 있으면 실 이미지 생성 |
| `PORT` | 기본 `8790` |

## API (요약)

- `POST /api/upload`
- `POST /api/jobs` — `face_swap` \| `compose` \| `image_gen` \| `pipeline`
- `POST /api/jobs/{id}/cancel`
- `GET /api/health` — active face engine 포함

`face_swap` body 예:

```json
{
  "job_type": "face_swap",
  "video_file": "….mp4",
  "face_file": "….jpg",
  "quality": "studio"
}
```

## 법적 메모

본인·동의된 얼굴만 사용하세요.  
유명인 무단 사칭 합성·배포는 초상권/딥페이크 리스크가 큽니다.
