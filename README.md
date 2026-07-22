# MemeForge (밈포지)

웃긴 얼굴 합성 · 사진/영상 합성 · 자연어 파이프라인을 위한 **독립 웹 스튜디오**.

> **이 프로젝트는 단독 저장소입니다.** GodOfTrading / LinguaFlow 등과 코드를 섞지 마세요.  
> 설계 원문: [`DESIGN.md`](./DESIGN.md) · 보안: [`SECURITY.md`](./SECURITY.md)

| | |
|---|---|
| **이름** | MemeForge (영) / 밈포지 (한) |
| **모드** | `personal_free` (지금) → `commercial_credits` (나중) |
| **기본 URL** | http://127.0.0.1:8790 |
| **버전** | 0.2 |

## 이전 대화와의 관계

네 — **MemeForge는 직전 Grok 세션에서 설계·스캐폴딩한 그 프로젝트**입니다.  
(당시 작업 폴더는 `GodOfTrading`이었지만, 결과물은 처음부터 `~/Projects/MemeForge` 별도 디렉터리에 생성됨.)

## 기능

| Job | 설명 |
|---|---|
| `face_swap` | 영상에 얼굴 사진 합성 (OpenCV Haar + seamlessClone + LAB 색 보정, 밈 품질) |
| `compose` | 이미지 오버레이 + 자막 (FFmpeg) |
| `image_gen` | 자연어 이미지 생성 (OpenAI 키 있으면 실생성, 없으면 플레이스홀더) |
| `pipeline` | 명령어 파싱 후 위 작업 체이닝 |

## 보안 (day-1)

- 모든 작업 API: `X-Access-Token` 필수 (constant-time 비교)
- 업로드: 확장자 allowlist + magic-byte 검증 + 크기 제한
- 파일 접근: basename only (path traversal 차단)
- FFmpeg/subprocess: `shell=False`, argv 리스트만
- CORS: 이 앱 bind 포트 localhost만
- API 키: 서버 `.env` only
- Rate limit + job 취소 API

## 빠른 시작

```bash
cd /Users/ghp/Projects/MemeForge
./scripts/run.sh
# 브라우저: http://127.0.0.1:8790
# 터미널에 출력된 Token 을 UI에 붙여넣기
```

스모크 (서버 켠 다른 터미널):

```bash
./scripts/smoke_test.sh
```

## 환경 변수

`.env.example` 참고.

- `APP_ACCESS_TOKEN` — UI/API 공통 비밀
- `OPENAI_API_KEY` — 있으면 실 이미지 생성
- `PORT` — 기본 `8790` (다른 로컬 앱과 분리)
- `MAX_VIDEO_SECONDS` — 기본 60
- `MAX_UPLOAD_MB` — 기본 80

## 품질 로드맵

1. **지금**: OpenCV 밈급 페이스스왑 + 색 보정 + FFmpeg 합성  
2. **다음**: InsightFace / FaceFusion 엔진을 같은 `face_swap` job 뒤에 교체  
3. **상용**: 유저 계정 + credits ledger + 결제

## 법적 메모

본인·동의된 얼굴 콘텐츠용으로 설계하세요.  
유명인 무단 사칭 합성·배포는 초상권/딥페이크 리스크가 큽니다.
