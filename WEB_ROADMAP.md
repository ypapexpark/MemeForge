# MemeForge · Web-first development plan

## Strategy

| Phase | What | Where you test |
|---|---|---|
| **1. Web local (now)** | Full studio in browser on your MacBook | `http://127.0.0.1:8790` |
| **2. Web harden** | Quality, reliability, API contract freeze | Same Mac + maybe LAN later |
| **3. App clients** | iOS/Android thin clients call the same API | Phone + backend |

We **do not** start native apps until web compose + identity transfer feel good on Mac.

```text
Mac browser  →  FastAPI (this repo)  →  workers (compose / identity / gen)
                     ▲
            later: mobile apps use same REST API
```

## Phase 1 goals (current)

1. One command start on Mac: `./scripts/dev.sh`
2. Auto browser open + auto unlock (loopback only)
3. One-click compose demo without finding sample files
4. Drag-drop uploads for real media
5. Identity transfer (InsightFace) + compose + image gen usable end-to-end

## How you test today

```bash
cd /Users/ghp/Projects/MemeForge
./scripts/doctor.sh    # optional preflight
./scripts/dev.sh       # starts server + opens browser
```

Then:

1. Page should unlock automatically (loopback bootstrap)
2. Click **원클릭 합성 데모** — sample video+sticker compose
3. Drop your own video + face photo → **아이덴티티 전송**
4. Drop video + graphic → **사진 + 영상 합성**

## Phase 2 (web harden)

- Identity quality tuning (real footage cases)
- Temporal stability / multi-face
- Better progress + error copy
- Optional LAN access behind explicit opt-in (security review)

## Phase 3 (app expansion)

- Freeze OpenAPI-ish job contract (`/api/upload`, `/api/jobs`, poll, download)
- Mobile app = upload + job create + poll + play
- Server may move from Mac to GPU host later; app only changes base URL

## Security rules for local web

- Default bind: `127.0.0.1` only
- `ALLOW_LOCAL_BOOTSTRAP=true` only with loopback
- Never ship bootstrap token endpoint on public hosts
- Token still required for all job/file APIs
