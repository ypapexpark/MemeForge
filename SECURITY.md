# MemeForge Security Notes

## Threat model (personal_free)

- Single trusted operator on localhost
- Malicious uploads still possible if token leaks
- Goal: prevent accidental self-DoS, path escape, secret leak, shell injection
- Model supply chain: only allowlisted HTTPS hosts for ONNX download
- Deepfake misuse: product UX discourages non-consensual celebrity identity transfer

## Controls shipped

| Control | Implementation |
|---|---|
| Authn | `X-Access-Token` header, `hmac.compare_digest` |
| Authz | Single shared token (multi-user later) |
| Upload type | Extension allowlist + magic-byte sniff |
| Size limit | `MAX_UPLOAD_MB` streaming abort |
| Path traversal | `Path.name` + resolve-under-base |
| Subprocess | FFmpeg argv list only, never `shell=True` |
| Secrets | `.env` server-side; never returned by API |
| CORS | localhost origins only |
| Rate limit | per IP+token sliding window |
| Concurrency | `MAX_CONCURRENT_JOBS` + queue backpressure |
| Prompt filter | minimal blocked terms for image gen |
| Cost bomb | `MAX_VIDEO_SECONDS` hard truncate |
| Model download | Allowlist `huggingface.co` / `hf.co` only; write under `data/models` |
| Model integrity | Optional SHA256 pin (`INSWAPPER_SHA256`) |
| Inference only | ONNX via onnxruntime — never execute model as code |

## Before commercial_credits

- [ ] Per-user accounts + password/OAuth
- [ ] Credit ledger with reserve/capture/refund
- [ ] Object storage with signed URLs (no open directory)
- [ ] Virus/AV scan optional for public uploads
- [ ] Abuse reports + celebrity likeness policy
- [ ] HTTPS reverse proxy
- [ ] Rotate tokens / API keys
- [ ] Structured audit log

## Operator checklist

1. Set a long random `APP_ACCESS_TOKEN` in `.env`
2. Bind `HOST=127.0.0.1` (default) — do not expose publicly without auth redesign
3. Never put OpenAI keys in frontend
4. Keep `data/uploads` and `data/outputs` out of git
