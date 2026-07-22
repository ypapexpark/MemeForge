# MemeForge (밈포지)

**웹 우선** 고화질 사진·영상 스튜디오 — MacBook에서 바로 테스트하고, 나중에 앱으로 확장.

| 기둥 | 내용 |
|---|---|
| 1 | 고품질 사진·영상 생성 |
| 2 | 사진 + 동영상 합성 |
| 3 | 사실적 얼굴 아이덴티티 전송 (InsightFace) |

설계: [`DESIGN.md`](./DESIGN.md) · 웹 로드맵: [`WEB_ROADMAP.md`](./WEB_ROADMAP.md) · 보안: [`SECURITY.md`](./SECURITY.md)

---

## 맥북에서 웹 테스트 (1분)

```bash
cd /Users/ghp/Projects/MemeForge
./scripts/dev.sh
```

- 서버: **http://127.0.0.1:8790**
- macOS면 브라우저 자동 오픈
- **loopback 자동 잠금해제** (토큰 복붙 불필요)
- 상단 **원클릭 합성 데모** 로 파이프라인 즉시 확인

사전 점검:

```bash
./scripts/doctor.sh
```

| 명령 | 용도 |
|---|---|
| `./scripts/dev.sh` | 웹 스튜디오 실행 (권장) |
| `./scripts/dev.sh --no-open` | 브라우저 안 열기 |
| `./scripts/smoke_test.sh` | CLI compose 스모크 |
| `./scripts/doctor.sh` | ffmpeg/venv/포트 점검 |

---

## 개발 순서 (확정)

```text
[지금] Mac 로컬 웹앱 완성
   → 품질 루프 (합성 · 아이덴티티 · 생성)
   → API 계약 고정
[나중] iOS/Android 앱이 같은 API 호출
```

네이티브 앱은 **웹 렌더가 안정된 뒤** 붙입니다. 앱은 UI 껍데기 + 업로드/폴링 클라이언트로 갑니다.

---

## 스택

- FastAPI + static UI (단일 저장소)
- Workers: compose (FFmpeg), face identity (InsightFace/OpenCV), image gen
- SQLite job queue · personal_free 모드

## 환경 변수

`.env.example` 참고. 로컬 웹 테스트 핵심:

| 변수 | 권장 |
|---|---|
| `HOST` | `127.0.0.1` |
| `PORT` | `8790` |
| `ALLOW_LOCAL_BOOTSTRAP` | `true` (loopback only) |
| `FACE_SWAP_ENGINE` | `auto` |
| `FACE_SWAP_QUALITY` | `studio` |

## 보안 한 줄

토큰 자동 노출(`/api/local/bootstrap`)은 **이 맥의 127.0.0.1에서만**.  
`0.0.0.0` 바인딩과 함께 쓰지 마세요.

## 다른 사람에게 공유 (다른 지역 · 토큰 없음)

기본: **`REQUIRE_ACCESS_TOKEN=false`** → 링크만 열면 무료 사용.

1. `./scripts/dev.sh --no-open`
2. `cloudflared tunnel --url http://127.0.0.1:8790` (예시)
3. 나온 `https://…` 링크만 공유 (토큰 불필요)

가이드: [`TEAM_SHARE_KO.md`](./TEAM_SHARE_KO.md) · 앱 안: `/help`

## 법적 메모

본인·동의된 얼굴만 사용. 유명인 무단 사칭 합성은 비권장.
