# MemeForge — 다른 지역 사용자에게 무료로 열기

## 목표

- **다른 Wi‑Fi / 다른 도시**에서도 접속
- **토큰 입력 없이** 링크만 열면 바로 사용 (무료 공개 서비스)

기본 설정: `REQUIRE_ACCESS_TOKEN=false`

---

## 당신이 할 일 (운영자 · Mac)

### 1) 설정 확인

`.env`:

```env
REQUIRE_ACCESS_TOKEN=false
HOST=127.0.0.1
PORT=8790
MAX_CONCURRENT_JOBS=1
RATE_LIMIT_PER_MINUTE=30
MAX_VIDEO_SECONDS=60
```

### 2) 서버 실행

```bash
cd /Users/ghp/Projects/MemeForge
./scripts/dev.sh --no-open
```

터미널에 `Access: OPEN FREE (no token)` 이 보이면 성공.

### 3) 인터넷 공개 URL 만들기 (터널)

같은 네트워크가 아니므로 **터널**이 필요합니다. 예: Cloudflare 임시 터널.

```bash
# cloudflared 설치되어 있다면
cloudflared tunnel --url http://127.0.0.1:8790
```

출력 예:

```text
https://random-words-xxxx.trycloudflare.com
```

이 **https 주소**를 친구에게 보내면 됩니다.  
Mac이 켜져 있고 서버·터널이 떠 있는 동안만 접속됩니다.

(안정 URL이 필요하면 Cloudflare named tunnel / 클라우드 서버 배포를 나중에.)

### 4) 방화벽

터널 방식이면 보통 포트 공개가 필요 없습니다 (로컬 → Cloudflare 출구).

---

## 친구에게 보낼 메시지 (복붙)

```
[MemeForge — 무료 영상 스튜디오]

링크만 열면 됩니다. 로그인·토큰 없어요.

👉 https://(여기에-터널-주소)

쓰는 법
1) 링크 열기
2) 바로 스튜디오가 열림
3) 위 메뉴 「사용 안내」 참고
4) 추천: 먼저 「샘플 체험」 눌러보기
5) 그다음 짧은 영상 + 얼굴 사진으로 「얼굴 바꾸기」
6) 플랫폼은 Instagram / TikTok / YouTube Shorts / YouTube 중 선택
   → 그 규격(예: 1080×1920)으로 저장됨
7) 결과 다운로드 후 SNS 업로드

주의
· 본인·동의된 얼굴만 사용
· 서버 켠 동안만 접속됨 (링크가 안 열리면 운영자에게 문의)
· 과다 사용 시 잠시 대기가 걸릴 수 있음
```

---

## 사용자 입장 FAQ

| 질문 | 답 |
|---|---|
| 토큰 넣어야 해? | **아니요.** 공개 무료 모드면 링크만 열면 됨 |
| 앱 설치? | 필요 없음. **모바일/PC 브라우저** |
| 같은 Wi‑Fi? | **필요 없음** (터널 URL이면 어디서나) |
| 안 열려 | 운영자 Mac/서버/터널이 꺼졌을 수 있음 |

---

## 남용 방지 (이미 있는 것)

- IP당 분당 요청 제한 (`RATE_LIMIT_PER_MINUTE`)
- 업로드 용량 / 영상 길이 상한
- 동시 렌더 수 제한
- 파일 타입·경로 검증

계정별 한도·결제·악성 업로드 완전 차단은 아직 없습니다.  
불특정 다수·장기간 공개 시 클라우드 GPU 서버 + 대기열 분리를 권장합니다.

---

## 다시 비공개(토큰)로 돌리기

```env
REQUIRE_ACCESS_TOKEN=true
APP_ACCESS_TOKEN=아주_긴_비밀
ALLOW_LOCAL_BOOTSTRAP=false
```

서버 재시작 후, 지인에게만 토큰 전달.

---

## 체크리스트

- [ ] `REQUIRE_ACCESS_TOKEN=false`
- [ ] `./scripts/dev.sh` 실행 · OPEN FREE 로그 확인
- [ ] 터널 URL 생성
- [ ] 본인 폰 셀룰러로 링크 테스트 (다른 네트워크)
- [ ] 샘플 체험 성공
- [ ] 친구에게 링크만 공유 (토큰 없음)
