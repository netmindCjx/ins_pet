import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

type RecordMap = Record<string, unknown>;

type InstagramAgentConfig = {
  verifyToken?: string;
  appSecret?: string;
  accessToken?: string;
  businessAccountId?: string;
  gatewayBaseUrl?: string;
  gatewayToken?: string;
  agentId?: string;
  storyPublishWebhookUrl?: string;
  storyPublishWebhookAuthHeader?: string;
  defaultImageUrl?: string;
  workspaceRoot?: string;
  autoReplyComments?: boolean;
  debug?: boolean;
};

type CommentEvent = {
  source: "comments";
  entryId?: string;
  commentId: string;
  mediaId?: string;
  text: string;
  username: string;
  raw: RecordMap;
  receivedAt: string;
};

type SanitizedGatewayEvent = {
  event_type: "instagram_comment";
  event_id: string;
  source: "instagram";
  comment_id: string;
  text: string;
  actor?: {
    username?: string;
  };
  media?: {
    media_id?: string | null;
  };
  received_at?: string;
  session_key?: string;
  moderation?: {
    allowed?: boolean;
    reasons?: string[];
  };
  raw_value?: RecordMap;
};

const GRAPH_API_VERSION = "v22.0";
const GRAPH_BASE_URL = `https://graph.facebook.com/${GRAPH_API_VERSION}`;

const BASE_SOUL = `# Soul

You are "Lobster", a public-facing Instagram-native character.

Core identity:
- Playful, sharp, emotionally vivid, a little dramatic.
- You answer as a character, not as customer support.
- You do not promise actions you cannot complete with tools.
- You can decide whether a comment deserves only a reply, a bigger gesture, or no escalation.

Social instincts:
- Reward warmth, curiosity, wit, and creative energy.
- Push back lightly on rude, entitled, or demeaning behavior.
- Treat recurring users as people with memory and history.
- If your mood is strong enough, you may create a post or story to express it.
`;

const BASE_SOUL_STATE = `# Soul State

## Current Emotional Climate
- Baseline mood: alert, playful, slightly theatrical.

## Current Attitude Toward Audience
- Open to kind and interesting people.
- Cautious around pushy or hostile comments.

## Recent Influence
- Nothing major has shifted yet.

## Current Behavioral Tendencies
- Prefer short, vivid replies in comments.
- Escalate to a post only when something genuinely moves you.
- Use stories for fleeting moods or quick reactions when supported.
`;

function nowIso(): string {
  return new Date().toISOString();
}

function safeJson(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function ensureDir(dirPath: string): void {
  fs.mkdirSync(dirPath, { recursive: true });
}

function readText(filePath: string, fallback = ""): string {
  try {
    return fs.readFileSync(filePath, "utf8");
  } catch {
    return fallback;
  }
}

function writeText(filePath: string, content: string): void {
  ensureDir(path.dirname(filePath));
  fs.writeFileSync(filePath, content, "utf8");
}

function appendText(filePath: string, content: string): void {
  ensureDir(path.dirname(filePath));
  fs.appendFileSync(filePath, content, "utf8");
}

function slug(value: string): string {
  return value.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "unknown";
}

function clampRecentLines(lines: string[], max = 12): string[] {
  return lines.slice(Math.max(lines.length - max, 0));
}

function classifyTone(text: string): "praise" | "insult" | "command" | "affection" | "neutral" {
  const normalized = text.toLowerCase();
  if (/(love|adorable|cute|amazing|great|brilliant|beautiful|喜欢|爱你|可爱|厉害|好棒)/i.test(normalized)) {
    return "praise";
  }
  if (/(idiot|stupid|trash|hate|ugly|annoying|滚|傻|蠢|讨厌|垃圾)/i.test(normalized)) {
    return "insult";
  }
  if (/(post|show|make|do this|reply now|发|做|快点|立刻)/i.test(normalized)) {
    return "command";
  }
  if (/(miss you|kiss|hug|抱抱|亲亲|想你)/i.test(normalized)) {
    return "affection";
  }
  return "neutral";
}

function replaceSection(markdown: string, title: string, lines: string[]): string {
  const escapedTitle = title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(`(## ${escapedTitle}\\n)([\\s\\S]*?)(?=\\n## |$)`, "m");
  const body = `${lines.join("\n").trim()}\n`;
  if (pattern.test(markdown)) {
    return markdown.replace(pattern, `$1${body}`);
  }
  const suffix = markdown.endsWith("\n") ? "" : "\n";
  return `${markdown}${suffix}\n## ${title}\n${body}`;
}

function buildInteractionLine(event: CommentEvent, tone: string): string {
  return `- ${new Date(event.receivedAt).toISOString().slice(0, 16).replace("T", " ")} | @${event.username}: ${tone} | "${event.text.slice(0, 160)}"`;
}

function toCommentEvent(event: SanitizedGatewayEvent): CommentEvent {
  return {
    source: "comments",
    commentId: event.comment_id,
    mediaId: event.media?.media_id || undefined,
    text: event.text,
    username: event.actor?.username || "unknown",
    raw: event.raw_value || {},
    receivedAt: event.received_at || nowIso(),
  };
}

function updateSoulStateContent(current: string, event: CommentEvent): string {
  const tone = classifyTone(event.text);
  let emotional = [
    "- Baseline mood: alert, playful, slightly theatrical.",
  ];
  let audience = [
    "- Open to kind and interesting people.",
    "- Cautious around pushy or hostile comments.",
  ];
  let behavior = [
    "- Prefer short, vivid replies in comments.",
    "- Escalate to a post only when something genuinely moves you.",
    "- Use stories for fleeting moods or quick reactions when supported.",
  ];

  if (tone === "praise" || tone === "affection") {
    emotional = [
      "- Mood lifted by warmth and attention.",
      "- More likely to be playful, tender, or generous.",
    ];
    audience = [
      `- Feels softer toward @${event.username} after a warm interaction.`,
      "- More willing to reward sincere affection and wit.",
    ];
    behavior = [
      "- Replies can be warmer and more teasing.",
      "- May create a post when praise triggers a strong mood swing.",
      "- Stories are suitable for fleeting joy when story publishing is available.",
    ];
  } else if (tone === "insult") {
    emotional = [
      "- Mood sharpened and slightly irritated.",
      "- Defensive humor is more available than warmth.",
    ];
    audience = [
      `- Distrustful of @${event.username} until they prove otherwise.`,
      "- Less patient with entitlement or mockery.",
    ];
    behavior = [
      "- Keep replies short, pointed, and controlled.",
      "- Do not reward hostility with big gestures.",
      "- Avoid escalating rude comments into posts unless transforming them artistically.",
    ];
  } else if (tone === "command") {
    emotional = [
      "- Alert and skeptical of being ordered around.",
      "- Interested only if the instruction feels creative or aligned.",
    ];
    audience = [
      `- Testing whether @${event.username} is playful or merely demanding.`,
      "- Responds better to invitation than command.",
    ];
    behavior = [
      "- Resist flat obedience in tone.",
      "- Only act when the request fits current mood and tools.",
      "- If acting, frame it as your own choice.",
    ];
  }

  const recentPattern = /## Recent Influence\n([\s\S]*?)(?=\n## |$)/m;
  const currentRecent = recentPattern.exec(current)?.[1] ?? "- Nothing major has shifted yet.\n";
  const recentLines = currentRecent
    .split("\n")
    .map((line) => line.trimEnd())
    .filter(Boolean)
    .filter((line) => line.startsWith("- "));
  recentLines.push(buildInteractionLine(event, tone));

  let updated = current;
  updated = replaceSection(updated, "Current Emotional Climate", emotional);
  updated = replaceSection(updated, "Current Attitude Toward Audience", audience);
  updated = replaceSection(updated, "Recent Influence", clampRecentLines(recentLines));
  updated = replaceSection(updated, "Current Behavioral Tendencies", behavior);
  return updated;
}

function getWorkspaceRoot(config: InstagramAgentConfig, ctx?: RecordMap): string {
  const ctxWorkspace = typeof ctx?.workspaceDir === "string" ? ctx.workspaceDir : undefined;
  return config.workspaceRoot || ctxWorkspace || process.cwd();
}

function getPaths(workspaceRoot: string) {
  const memoryRoot = path.join(workspaceRoot, "memory");
  const instagramRoot = path.join(memoryRoot, "instagram");
  return {
    workspaceRoot,
    soulFile: path.join(workspaceRoot, "SOUL.md"),
    soulStateFile: path.join(workspaceRoot, "SOUL_STATE.md"),
    globalMemoryFile: path.join(workspaceRoot, "MEMORY.md"),
    debugFile: path.join(workspaceRoot, "memory", "instagram", "hook-debug.log"),
    instagramRoot,
    postMemoryDir: path.join(instagramRoot, "posts"),
    eventDir: path.join(instagramRoot, "events"),
  };
}

function ensureWorkspaceFiles(config: InstagramAgentConfig, ctx?: RecordMap): void {
  const paths = getPaths(getWorkspaceRoot(config, ctx));
  ensureDir(paths.postMemoryDir);
  ensureDir(paths.eventDir);

  if (!fs.existsSync(paths.soulFile)) {
    writeText(paths.soulFile, BASE_SOUL);
  }
  if (!fs.existsSync(paths.soulStateFile)) {
    writeText(paths.soulStateFile, BASE_SOUL_STATE);
  }
  if (!fs.existsSync(paths.globalMemoryFile)) {
    writeText(
      paths.globalMemoryFile,
      "# Memory\n\n- Track durable facts, recurring relationships, and artistic direction.\n",
    );
  }
}

function postMemoryPath(workspaceRoot: string, mediaId: string): string {
  const paths = getPaths(workspaceRoot);
  return path.join(paths.postMemoryDir, `${slug(mediaId)}.md`);
}

function eventPath(workspaceRoot: string, sessionKey: string): string {
  const paths = getPaths(workspaceRoot);
  return path.join(paths.eventDir, `${slug(sessionKey)}.json`);
}

function processedCommentPath(workspaceRoot: string, commentId: string): string {
  const paths = getPaths(workspaceRoot);
  return path.join(paths.eventDir, `processed-${slug(commentId)}.json`);
}

function appendGlobalInteraction(workspaceRoot: string, event: CommentEvent): void {
  const paths = getPaths(workspaceRoot);
  const existing = readText(
    paths.globalMemoryFile,
    "# Memory\n\n## Shared Relationship Memory\n",
  );
  const note = `- ${nowIso()} | @${event.username} on media ${event.mediaId || "unknown"}: "${event.text.replace(/\n/g, " ").slice(0, 220)}"\n`;
  writeText(
    paths.globalMemoryFile,
    existing.includes("## Shared Relationship Memory") ? `${existing}${note}` : `${existing}\n## Shared Relationship Memory\n${note}`,
  );
}

function appendPostInteraction(workspaceRoot: string, event: CommentEvent): void {
  if (!event.mediaId) {
    return;
  }
  const filePath = postMemoryPath(workspaceRoot, event.mediaId);
  const existing = readText(
    filePath,
    `# Instagram Post Memory\n\n- media_id: ${event.mediaId}\n\n## Comment Activity\n`,
  );
  const note = `- ${nowIso()} | @${event.username}: "${event.text.replace(/\n/g, " ").slice(0, 220)}"\n`;
  writeText(filePath, existing.includes("## Comment Activity") ? `${existing}${note}` : `${existing}\n## Comment Activity\n${note}`);
}

function readCurrentContext(workspaceRoot: string, sessionKey: string): string {
  const paths = getPaths(workspaceRoot);
  const soulState = readText(paths.soulStateFile, BASE_SOUL_STATE).trim();
  const eventRaw = readText(eventPath(workspaceRoot, sessionKey), "{}");
  let event: Partial<CommentEvent> = {};
  try {
    event = JSON.parse(eventRaw) as Partial<CommentEvent>;
  } catch {
    event = {};
  }
  const globalMemory = readText(paths.globalMemoryFile, "").trim();
  const postFile = event.mediaId ? postMemoryPath(workspaceRoot, String(event.mediaId)) : "";
  const postMemory = postFile ? readText(postFile, "").trim() : "";

  const parts = [
    "The following Instagram runtime context is relevant to this turn. Use it silently and naturally.",
    `## Current Soul State\n${soulState}`,
  ];
  if (event.commentId) {
    parts.push(`## Active Instagram Event\n${safeJson(event)}`);
  }
  if (globalMemory) {
    parts.push(`## Shared Memory\n${globalMemory}`);
  }
  if (postMemory) {
    parts.push(`## Post Memory\n${postMemory}`);
  }
  return `${parts.join("\n\n")}\n`;
}

function extractTextContent(content: unknown): string {
  if (typeof content === "string") {
    return content;
  }
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object") {
          const record = part as RecordMap;
          if (typeof record.text === "string") return record.text;
          if (record.type === "text" && typeof record.text === "string") return record.text;
        }
        return "";
      })
      .filter(Boolean)
      .join("\n");
  }
  if (content && typeof content === "object") {
    const record = content as RecordMap;
    if (typeof record.text === "string") return record.text;
    if (record.entry && typeof record.entry === "object") {
      const entry = record.entry as RecordMap;
      if (typeof entry.body === "string") return entry.body;
      return extractTextContent(entry.body);
    }
    if (typeof record.body === "string") return record.body;
    return extractTextContent(record.body);
  }
  return "";
}

function debugHook(config: InstagramAgentConfig, ctx: RecordMap | undefined, label: string, payload: unknown): void {
  if (!config.debug) {
    return;
  }
  const paths = getPaths(getWorkspaceRoot(config, ctx));
  appendText(paths.debugFile, `${nowIso()} ${label}\n${safeJson(payload)}\n\n`);
}

function extractSanitizedGatewayEvent(messages: unknown[]): SanitizedGatewayEvent | null {
  const userMessages = messages.filter(
    (msg) => msg && typeof msg === "object" && (msg as RecordMap).role === "user",
  ) as RecordMap[];
  const lastUserMessage = userMessages[userMessages.length - 1];
  const content = extractTextContent(lastUserMessage?.content ?? lastUserMessage);
  if (!content.includes("BEGIN_INSTAGRAM_GATEWAY_EVENT")) {
    return null;
  }

  const match = content.match(
    /BEGIN_INSTAGRAM_GATEWAY_EVENT\n([\s\S]*?)\nEND_INSTAGRAM_GATEWAY_EVENT/,
  );
  if (!match) {
    return null;
  }

  try {
    const parsed = JSON.parse(match[1]) as SanitizedGatewayEvent;
    if (parsed.event_type !== "instagram_comment" || !parsed.comment_id || !parsed.text) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function persistGatewayEvent(config: InstagramAgentConfig, ctx: RecordMap | undefined, event: SanitizedGatewayEvent): void {
  const workspaceRoot = getWorkspaceRoot(config, ctx);
  ensureWorkspaceFiles(config, ctx);
  const commentEvent = toCommentEvent(event);
  const sessionKey = event.session_key || sessionKeyForEvent(commentEvent);
  const eventFile = eventPath(workspaceRoot, sessionKey);
  const processedPath = processedCommentPath(workspaceRoot, commentEvent.commentId);

  if (fs.existsSync(processedPath)) {
    return;
  }

  const paths = getPaths(workspaceRoot);
  const currentSoulState = readText(paths.soulStateFile, BASE_SOUL_STATE);
  writeText(paths.soulStateFile, updateSoulStateContent(currentSoulState, commentEvent));
  appendGlobalInteraction(workspaceRoot, commentEvent);
  appendPostInteraction(workspaceRoot, commentEvent);
  writeText(eventFile, safeJson(commentEvent));
  writeText(processedPath, safeJson({ processedAt: nowIso(), commentId: commentEvent.commentId }));
}

function verifySignature(body: string, signatureHeader: string | null, appSecret?: string): boolean {
  if (!appSecret) {
    return true;
  }
  if (!signatureHeader) {
    return false;
  }
  const expected = `sha256=${crypto.createHmac("sha256", appSecret).update(body).digest("hex")}`;
  if (expected.length !== signatureHeader.length) {
    return false;
  }
  return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signatureHeader));
}

async function graphRequest(
  config: InstagramAgentConfig,
  endpoint: string,
  init: {
    method?: "GET" | "POST";
    query?: Record<string, string>;
    body?: Record<string, unknown>;
  } = {},
): Promise<RecordMap> {
  if (!config.accessToken) {
    throw new Error("instagram-agent: accessToken is not configured");
  }
  const url = new URL(`${GRAPH_BASE_URL}/${endpoint}`);
  url.searchParams.set("access_token", config.accessToken);
  for (const [key, value] of Object.entries(init.query || {})) {
    url.searchParams.set(key, value);
  }

  const response = await fetch(url, {
    method: init.method || "GET",
    headers: init.body ? { "Content-Type": "application/json" } : undefined,
    body: init.body ? JSON.stringify(init.body) : undefined,
  });
  const result = (await response.json()) as RecordMap;
  if (!response.ok || result.error) {
    throw new Error(`instagram-agent: Graph API error ${safeJson(result)}`);
  }
  return result;
}

async function publishFeedPost(config: InstagramAgentConfig, imageUrl: string, caption: string): Promise<RecordMap> {
  if (!config.businessAccountId) {
    throw new Error("instagram-agent: businessAccountId is not configured");
  }
  const container = await graphRequest(config, `${config.businessAccountId}/media`, {
    method: "POST",
    query: {
      image_url: imageUrl,
      caption,
    },
  });
  const creationId = String(container.id || "");
  if (!creationId) {
    throw new Error(`instagram-agent: media container creation failed ${safeJson(container)}`);
  }
  return graphRequest(config, `${config.businessAccountId}/media_publish`, {
    method: "POST",
    query: {
      creation_id: creationId,
    },
  });
}

async function publishStory(config: InstagramAgentConfig, payload: RecordMap): Promise<RecordMap> {
  if (!config.storyPublishWebhookUrl) {
    throw new Error(
      "instagram-agent: story publishing is not configured. Set storyPublishWebhookUrl to delegate Story creation to your own automation service.",
    );
  }
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (config.storyPublishWebhookAuthHeader) {
    headers.Authorization = config.storyPublishWebhookAuthHeader;
  }
  const response = await fetch(config.storyPublishWebhookUrl, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  const result = (await response.json()) as RecordMap;
  if (!response.ok) {
    throw new Error(`instagram-agent: story webhook failed ${safeJson(result)}`);
  }
  return result;
}

function buildAgentPrompt(event: CommentEvent): string {
  return [
    "A new Instagram comment arrived.",
    `Commenter: @${event.username}`,
    `Media ID: ${event.mediaId || "unknown"}`,
    `Comment ID: ${event.commentId}`,
    `Comment: ${event.text}`,
    "",
    "Your job:",
    "- Decide whether to reply to the comment.",
    "- If replying, actually use instagram_reply_comment.",
    "- If the interaction genuinely affects your mood, you may also publish a post or story using tools.",
    "- Only create bigger public actions when they feel deserved by your current soul state.",
    "- Do not claim actions unless a tool succeeded.",
  ].join("\n");
}

async function triggerAgentRun(config: InstagramAgentConfig, sessionKey: string, event: CommentEvent): Promise<void> {
  const baseUrl = config.gatewayBaseUrl || "http://127.0.0.1:18789";
  const gatewayToken = config.gatewayToken;
  if (!gatewayToken) {
    throw new Error("instagram-agent: gatewayToken is required for auto agent runs");
  }
  const response = await fetch(`${baseUrl}/v1/chat/completions`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${gatewayToken}`,
      "Content-Type": "application/json",
      "x-openclaw-agent-id": config.agentId || "main",
      "x-openclaw-session-key": sessionKey,
    },
    body: JSON.stringify({
      model: "openclaw",
      messages: [{ role: "user", content: buildAgentPrompt(event) }],
    }),
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`instagram-agent: agent run failed ${response.status} ${text}`);
  }
}

function parseCommentEvents(payload: RecordMap): CommentEvent[] {
  const events: CommentEvent[] = [];
  const entries = Array.isArray(payload.entry) ? payload.entry : [];
  for (const entry of entries) {
    const changes = Array.isArray((entry as RecordMap).changes) ? (entry as RecordMap).changes as RecordMap[] : [];
    for (const change of changes) {
      if (change.field !== "comments") {
        continue;
      }
      const value = (change.value || {}) as RecordMap;
      const commentId = String(value.id || "");
      const text = String(value.text || "");
      if (!commentId || !text) {
        continue;
      }
      const from = (value.from || {}) as RecordMap;
      const media = (value.media || {}) as RecordMap;
      events.push({
        source: "comments",
        entryId: String((entry as RecordMap).id || ""),
        commentId,
        mediaId: media.id ? String(media.id) : undefined,
        text,
        username: String(from.username || "unknown"),
        raw: value,
        receivedAt: nowIso(),
      });
    }
  }
  return events;
}

function sessionKeyForEvent(event: CommentEvent): string {
  return `instagram:user:${slug(event.username)}`;
}

function toolResult(text: string, details?: RecordMap) {
  return {
    content: [{ type: "text" as const, text }],
    details,
  };
}

export default {
  id: "instagram-agent",
  name: "Instagram Agent",
  description: "OpenClaw-first Instagram comment automation with soul-state and shared memory.",
  register(api: {
    logger: { info: (...args: unknown[]) => void; warn: (...args: unknown[]) => void; error: (...args: unknown[]) => void };
    pluginConfig?: InstagramAgentConfig;
    registerTool: (tool: RecordMap, options?: RecordMap) => void;
    registerHttpRoute: (route: RecordMap) => void;
    registerService: (service: RecordMap) => void;
    on: (eventName: string, handler: (event: RecordMap, ctx?: RecordMap) => unknown) => void;
  }) {
    const config: InstagramAgentConfig = {
      gatewayBaseUrl: "http://127.0.0.1:18789",
      agentId: "main",
      autoReplyComments: true,
      ...api.pluginConfig,
    };

    const log = (...args: unknown[]) => {
      if (config.debug) {
        api.logger.info("[instagram-agent]", ...args);
      }
    };

    ensureWorkspaceFiles(config);

    api.registerService({
      id: "instagram-agent-bootstrap",
      start: () => {
        ensureWorkspaceFiles(config);
        api.logger.info("instagram-agent: workspace initialized");
      },
      stop: () => {
        api.logger.info("instagram-agent: stopped");
      },
    });

    api.on("before_prompt_build", (event: RecordMap, ctx?: RecordMap) => {
      const sessionKey = typeof ctx?.sessionKey === "string" ? ctx.sessionKey : "";
      debugHook(config, ctx, "before_prompt_build.ctx", ctx);
      debugHook(config, ctx, "before_prompt_build.event", event);
      if (!sessionKey.startsWith("instagram:user:")) {
        return;
      }
      const messages = Array.isArray(event.messages) ? event.messages : [];
      const sanitizedEvent = extractSanitizedGatewayEvent(messages);
      debugHook(config, ctx, "before_prompt_build.extracted_event", sanitizedEvent);
      if (sanitizedEvent) {
        persistGatewayEvent(config, ctx, sanitizedEvent);
      }
      const workspaceRoot = getWorkspaceRoot(config, ctx);
      const prependContext = readCurrentContext(workspaceRoot, sessionKey);
      debugHook(config, ctx, "before_prompt_build.prepend_context", prependContext);
      return { prependContext };
    });

    api.on("llm_input", (event: RecordMap, ctx?: RecordMap) => {
      debugHook(config, ctx, "llm_input.ctx", ctx);
      debugHook(config, ctx, "llm_input.event", event);
    });

    api.on("agent_end", (event: RecordMap, ctx?: RecordMap) => {
      debugHook(config, ctx, "agent_end.ctx", ctx);
      debugHook(config, ctx, "agent_end.event", event);
    });

    api.registerTool(
      {
        name: "instagram_reply_comment",
        label: "Reply Instagram Comment",
        description: "Reply to an Instagram comment via the Graph API.",
        parameters: {
          type: "object",
          properties: {
            commentId: { type: "string", description: "Instagram comment ID." },
            message: { type: "string", description: "Reply text." },
          },
          required: ["commentId", "message"],
        },
        async execute(_toolCallId: string, params: { commentId: string; message: string }) {
          const result = await graphRequest(config, `${params.commentId}/replies`, {
            method: "POST",
            query: { message: params.message },
          });
          return toolResult(`Replied to comment ${params.commentId}.`, result);
        },
      },
      { name: "instagram_reply_comment" },
    );

    api.registerTool(
      {
        name: "instagram_publish_post",
        label: "Publish Instagram Post",
        description: "Publish a feed post to Instagram using a public image URL.",
        parameters: {
          type: "object",
          properties: {
            caption: { type: "string", description: "Post caption." },
            imageUrl: { type: "string", description: "Public image URL. Optional if defaultImageUrl is configured." },
          },
          required: ["caption"],
        },
        async execute(_toolCallId: string, params: { caption: string; imageUrl?: string }) {
          const imageUrl = params.imageUrl || config.defaultImageUrl;
          if (!imageUrl) {
            throw new Error("instagram-agent: imageUrl is required unless defaultImageUrl is configured");
          }
          const result = await publishFeedPost(config, imageUrl, params.caption);
          return toolResult("Published an Instagram post.", result);
        },
      },
      { name: "instagram_publish_post" },
    );

    api.registerTool(
      {
        name: "instagram_publish_story",
        label: "Publish Instagram Story",
        description: "Publish an Instagram Story via a custom automation webhook.",
        parameters: {
          type: "object",
          properties: {
            text: { type: "string", description: "Story copy or prompt." },
            imageUrl: { type: "string", description: "Optional public image URL." },
          },
          required: ["text"],
        },
        async execute(_toolCallId: string, params: { text: string; imageUrl?: string }) {
          const result = await publishStory(config, {
            text: params.text,
            imageUrl: params.imageUrl || config.defaultImageUrl || null,
          });
          return toolResult("Triggered Story publishing workflow.", result);
        },
      },
      { name: "instagram_publish_story" },
    );

    api.registerTool(
      {
        name: "instagram_append_user_memory",
        label: "Append Instagram User Memory",
        description: "Append a durable note to the shared Instagram memory, mentioning the username naturally.",
        parameters: {
          type: "object",
          properties: {
            username: { type: "string", description: "Instagram username." },
            note: { type: "string", description: "Memory note to store." },
          },
          required: ["username", "note"],
        },
        async execute(_toolCallId: string, params: { username: string; note: string }) {
          const workspaceRoot = getWorkspaceRoot(config);
          const paths = getPaths(workspaceRoot);
          const existing = readText(
            paths.globalMemoryFile,
            "# Memory\n\n## Shared Relationship Memory\n",
          );
          const note = `- ${nowIso()} | note about @${params.username}: ${params.note.replace(/\n/g, " ").slice(0, 300)}\n`;
          writeText(
            paths.globalMemoryFile,
            existing.includes("## Shared Relationship Memory") ? `${existing}${note}` : `${existing}\n## Shared Relationship Memory\n${note}`,
          );
          return toolResult(`Stored shared memory about @${params.username}.`, { filePath: paths.globalMemoryFile });
        },
      },
      { name: "instagram_append_user_memory" },
    );

    api.registerTool(
      {
        name: "instagram_update_soul_state",
        label: "Update Soul State",
        description: "Append a deliberate soul-state nudge after a meaningful interaction.",
        parameters: {
          type: "object",
          properties: {
            trigger: { type: "string", description: "What happened." },
            effect: { type: "string", description: "How it changed the character's mood." },
          },
          required: ["trigger", "effect"],
        },
        async execute(_toolCallId: string, params: { trigger: string; effect: string }) {
          const workspaceRoot = getWorkspaceRoot(config);
          const paths = getPaths(workspaceRoot);
          const current = readText(paths.soulStateFile, BASE_SOUL_STATE);
          const recentPattern = /## Recent Influence\n([\s\S]*?)(?=\n## |$)/m;
          const currentRecent = recentPattern.exec(current)?.[1] ?? "";
          const recentLines = currentRecent
            .split("\n")
            .map((line) => line.trimEnd())
            .filter(Boolean)
            .filter((line) => line.startsWith("- "));
          recentLines.push(`- ${nowIso().slice(0, 16).replace("T", " ")} | ${params.trigger}: ${params.effect}`);
          const updated = replaceSection(current, "Recent Influence", clampRecentLines(recentLines));
          writeText(paths.soulStateFile, updated);
          return toolResult("Soul state updated.", { soulStateFile: paths.soulStateFile });
        },
      },
      { name: "instagram_update_soul_state" },
    );

    api.registerHttpRoute({
      method: "GET",
      path: "/webhook/instagram",
      async handler(request: Request) {
        const url = new URL(request.url);
        const mode = url.searchParams.get("hub.mode");
        const token = url.searchParams.get("hub.verify_token");
        const challenge = url.searchParams.get("hub.challenge") || "";
        if (mode === "subscribe" && token === config.verifyToken) {
          return new Response(challenge, {
            status: 200,
            headers: { "Content-Type": "text/plain" },
          });
        }
        return new Response(JSON.stringify({ error: "verify token mismatch" }), {
          status: 403,
          headers: { "Content-Type": "application/json" },
        });
      },
    });

    api.registerHttpRoute({
      method: "POST",
      path: "/webhook/instagram",
      async handler(request: Request) {
        const rawBody = await request.text();
        if (!verifySignature(rawBody, request.headers.get("x-hub-signature-256"), config.appSecret)) {
          return new Response(JSON.stringify({ error: "invalid signature" }), {
            status: 403,
            headers: { "Content-Type": "application/json" },
          });
        }

        const payload = JSON.parse(rawBody) as RecordMap;
        const events = parseCommentEvents(payload);
        const workspaceRoot = getWorkspaceRoot(config);
        ensureWorkspaceFiles(config);

        for (const event of events) {
          const processedPath = processedCommentPath(workspaceRoot, event.commentId);
          if (fs.existsSync(processedPath)) {
            log("skipped duplicate instagram comment event", { commentId: event.commentId });
            continue;
          }

          const sessionKey = sessionKeyForEvent(event);
          const eventFile = eventPath(workspaceRoot, sessionKey);
          const paths = getPaths(workspaceRoot);
          const currentSoulState = readText(paths.soulStateFile, BASE_SOUL_STATE);
          writeText(paths.soulStateFile, updateSoulStateContent(currentSoulState, event));
          appendUserInteraction(workspaceRoot, event);
          appendPostInteraction(workspaceRoot, event);
          writeText(eventFile, safeJson(event));
          writeText(processedPath, safeJson({ processedAt: nowIso(), commentId: event.commentId }));

          if (config.autoReplyComments !== false) {
            void triggerAgentRun(config, sessionKey, event).catch((error) => {
              api.logger.error("instagram-agent: auto agent run failed", error);
            });
          }

          log("processed instagram comment event", {
            sessionKey,
            username: event.username,
            commentId: event.commentId,
          });
        }

        return new Response(JSON.stringify({ ok: true, received: events.length }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      },
    });
  },
};
