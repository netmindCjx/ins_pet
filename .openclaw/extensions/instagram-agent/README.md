# Instagram Agent Plugin

This is a local OpenClaw workspace plugin scaffold for an Instagram-first agent.

What it does:

- exposes `GET/POST /webhook/instagram`
- verifies Meta webhook requests
- stores shared relationship memory in `MEMORY.md`
- stores per-post memory in `memory/instagram/posts/<media_id>.md`
- maintains `SOUL.md` and `SOUL_STATE.md`
- triggers an OpenClaw agent turn for each inbound comment event
- gives the agent Instagram tools for comment replies, feed posts, and optional Story delegation

Important limitation:

- Instagram Story publishing is not implemented through the Graph API here
- `instagram_publish_story` delegates to `storyPublishWebhookUrl`
- that webhook can be your own browser automation or other private publishing service

## How the event flow works

1. Meta sends a comment webhook to `POST /webhook/instagram`
2. The plugin verifies the signature and parses comment events
3. It updates:
   - `SOUL_STATE.md`
   - `MEMORY.md`
   - `memory/instagram/posts/<media_id>.md`
4. It stores the active event payload for that session
5. It triggers an OpenClaw chat-completions run with a stable per-username session key
6. The `before_prompt_build` hook injects:
   - current soul state
   - active event
   - shared memory
   - per-post memory
7. The agent can then call tools such as:
   - `instagram_reply_comment`
   - `instagram_publish_post`
   - `instagram_publish_story`
   - `instagram_append_user_memory`
   - `instagram_update_soul_state`

## Safe gateway mode

This plugin now supports a safer architecture where your own backend sits in front of OpenClaw.

In that mode:

- your backend receives the raw Instagram webhook
- your backend performs moderation, dedupe, rate limiting, and routing
- your backend forwards a sanitized event to OpenClaw `/v1/chat/completions`
- this plugin parses the forwarded event during `before_prompt_build`
- it persists soul/shared-memory/post state locally before injecting context into the run

The forwarded payload is expected inside these markers:

- `BEGIN_INSTAGRAM_GATEWAY_EVENT`
- `END_INSTAGRAM_GATEWAY_EVENT`

## Local install steps

1. Put this folder under your OpenClaw workspace at:
   - `.openclaw/extensions/instagram-agent/`
2. Merge `sample.openclaw.jsonc` into `~/.openclaw/openclaw.json`
3. Make sure `gateway.http.endpoints.chatCompletions.enabled` is `true`
4. Restart the Gateway
5. Point your Meta webhook to:
   - `GET /webhook/instagram` for verification
   - `POST /webhook/instagram` for events
6. Give the agent permission to use the Instagram tools you want

## What you still need to wire externally

- Meta App and Instagram Graph API credentials
- public HTTPS ingress for the webhook
- a public image URL strategy for feed post publishing
- an optional Story automation endpoint if you want `instagram_publish_story`

## Expected workspace files

The plugin will create these if missing:

- `SOUL.md`
- `SOUL_STATE.md`
- `MEMORY.md`
- `memory/instagram/posts/*.md`
- `memory/instagram/events/*.json`

## Required OpenClaw config

See `sample.openclaw.jsonc` in this folder.
