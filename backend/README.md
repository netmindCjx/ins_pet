# Backend Gateway

The backend now serves two roles:

- legacy local chat endpoint for development
- gateway layer for Instagram webhook ingress

## Gateway flow

1. Meta sends webhook traffic to `/webhook/instagram`
2. The backend verifies the request signature
3. The backend deduplicates, rate-limits, and moderates the event
4. The backend writes shared soul/memory files into the OpenClaw workspace
5. A normalized event is forwarded to OpenClaw `/v1/chat/completions`
6. OpenClaw handles agent decisions and tool-driven actions

## Forwarded event contract

The backend sends a sanitized event to OpenClaw as a user message with explicit markers:

- `BEGIN_INSTAGRAM_GATEWAY_EVENT`
- `END_INSTAGRAM_GATEWAY_EVENT`
- `BEGIN_GATEWAY_DECISIONS`
- `END_GATEWAY_DECISIONS`

The OpenClaw-side plugin can parse that payload, persist per-user/post memory, update soul state, and then inject the resulting context into the agent turn.

Current practical model:

- the gateway owns persistence
- OpenClaw owns inference and tool use
- memory files still live inside the OpenClaw workspace, so the agent reads the same shared files

## Important environment variables

- `INSTAGRAM_WEBHOOK_VERIFY_TOKEN`
- `FACEBOOK_APP_SECRET`
- `OPENCLAW_BASE_URL`
- `OPENCLAW_GATEWAY_TOKEN`
- `OPENCLAW_AGENT_ID`
- `OPENCLAW_WORKSPACE_DIR`
- `INSTAGRAM_RATE_LIMIT_COUNT`
- `INSTAGRAM_RATE_LIMIT_WINDOW_SECONDS`
- `INSTAGRAM_MODERATION_BLOCKLIST`

## State files

The gateway persists lightweight state under `backend/data/gateway`:

- `processed_events.json`
- `rate_limit.json`
