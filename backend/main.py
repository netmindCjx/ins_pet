import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from learn_agent.agent.agent import Agent
from learn_agent.llm import OpenAILLM
from learn_agent.memory import Memory
from learn_agent.tool.weather_tool import WeatherTool
from learn_agent.tool.file_tool import FileTool
from learn_agent.tool.todo_tool import TodoTool
from soul import SoulManager
from memory_manager import MemoryManager
from pathlib import Path
from gateway import GatewayConfig, InstagramGatewayService
import uvicorn

logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

agent_instance: Agent | None = None
soul_manager: SoulManager | None = None
memory_manager: MemoryManager | None = None
gateway_service: InstagramGatewayService | None = None
polling_task: asyncio.Task | None = None
dm_polling_task: asyncio.Task | None = None


async def comment_polling_loop(service: InstagramGatewayService):
    while True:
        await asyncio.sleep(service.config.comment_poll_interval_seconds)
        try:
            result = await asyncio.to_thread(service.poll_recent_comments)
            logger.info(
                "Instagram comment poll completed received=%s accepted=%s processed=%s",
                result.get("received"),
                result.get("accepted"),
                result.get("processed"),
            )
        except Exception:
            logger.exception("Instagram comment poll failed")


async def dm_polling_loop(service: InstagramGatewayService):
    while True:
        await asyncio.sleep(service.config.dm_poll_interval_seconds)
        try:
            result = await asyncio.to_thread(service.poll_recent_dms)
            logger.info(
                "Instagram DM poll completed received=%s accepted=%s",
                result.get("received"),
                result.get("accepted"),
            )
        except Exception:
            logger.exception("Instagram DM poll failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global agent_instance, soul_manager, memory_manager, gateway_service, polling_task, dm_polling_task

    llm = OpenAILLM(model="gpt-4o")
    soul_manager = SoulManager(llm=llm)
    memory_manager = MemoryManager(llm=llm, soul_manager=soul_manager)
    gateway_service = InstagramGatewayService(GatewayConfig.from_env())

    agent_instance = Agent(
        session_id="web-session",
        name="lobster",
        system_prompt=soul_manager.build_system_prompt(input_type="neutral"),
        llm=llm,
        tools=[
            WeatherTool(),
            FileTool(work_dir=Path.cwd() / "work_dir"),
            TodoTool(),
        ],
        memory=Memory(),
    )
    logger.info("Starting Agentic-Desktop-Pet")
    if gateway_service.config.enable_comment_polling:
        polling_task = asyncio.create_task(comment_polling_loop(gateway_service))
    if gateway_service.config.enable_dm_polling:
        dm_polling_task = asyncio.create_task(dm_polling_loop(gateway_service))
    yield
    for task in (polling_task, dm_polling_task):
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    polling_task = None
    dm_polling_task = None
    logger.info("Stopping Agentic-Desktop-Pet")


app = FastAPI(
    title="Agentic-Desktop-Pet",
    description="Lobster soul-driven chat backend",
    version="0.2.0",
    lifespan=lifespan,
)
generated_assets_dir = Path(
    os.getenv("INSTAGRAM_GENERATED_ASSETS_DIR", str(Path(__file__).resolve().parent / "data" / "generated"))
)
generated_assets_dir.mkdir(parents=True, exist_ok=True)
app.mount("/generated", StaticFiles(directory=generated_assets_dir), name="generated")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "Online"}


@app.get("/gateway/health")
async def gateway_health_check():
    if gateway_service is None:
        return {"status": "offline"}
    return {
        "status": "online",
        "state_dir": str(gateway_service.config.state_dir),
        "openclaw_base_url": gateway_service.config.openclaw_base_url,
    }


@app.get("/soul")
async def get_soul():
    if soul_manager is None:
        return {"error": "Soul not initialized"}
    return {
        "base": soul_manager.load_base_soul(),
        "runtime": soul_manager.load_runtime_soul(),
    }


@app.get("/memory")
async def get_memory():
    if memory_manager is None:
        return {"error": "Memory not initialized"}
    return {"memory": memory_manager.load()}


def format_sse_event(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_generator(user_input: str) -> AsyncGenerator[str, None]:
    if agent_instance is None or soul_manager is None or memory_manager is None:
        yield format_sse_event({"type": "error", "message": "Agent 未初始化"})
        return

    try:
        # 1. Soul pipeline: classify → update state.md → get system prompt
        soul_result = soul_manager.process(user_input)
        input_type = soul_result["input_type"]

        # 2. Build system prompt = soul context + recent memory
        system_prompt = soul_result["system_prompt"]
        memory_context = memory_manager.get_context()
        if memory_context:
            system_prompt += f"\n\n---\n\n## Recent Conversation Memory\n{memory_context}"

        # 3. Inject into agent memory
        messages = agent_instance.memory.messages
        if messages and messages[0]["role"] == "system":
            messages[0]["content"] = system_prompt
        else:
            messages.insert(0, {"role": "system", "content": system_prompt})

        # 4. Emit soul_state event
        yield format_sse_event({
            "type": "soul_state",
            "input_type": input_type,
            "runtime_soul": soul_result["runtime_soul"],
        })

        # 5. Stream reply, capture final response for memory
        final_response = ""
        for event in agent_instance.run_stream(user_input):
            yield format_sse_event(event)
            if event.get("type") == "done":
                final_response = event.get("final", "")

        # 6. Append exchange to memory.md (may trigger condense + soul nudge)
        if final_response:
            memory_manager.append(input_type, user_input, final_response)

    except Exception as exc:
        yield format_sse_event({"type": "error", "message": str(exc)})


@app.post("/chat")
async def chat(request: Request):
    """
    流式对话接口

    请求体: {"message": "用户输入"}

    SSE 事件:
        soul_state  — {"type": "soul_state", "input_type": "...", "runtime_soul": "..."}
        assistant   — {"type": "assistant", "content": "...", "response": "..."}
        done        — {"type": "done", "final": "...", "response": "..."}
        error       — {"type": "error", "message": "..."}
    """
    body = await request.json()
    user_input = body.get("message", "")

    if not user_input:
        return StreamingResponse(
            iter([format_sse_event({"type": "error", "message": "消息不能为空"})]),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    return StreamingResponse(
        stream_generator(user_input),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get("/webhook/instagram")
async def verify_instagram_webhook(request: Request):
    if gateway_service is None:
        raise HTTPException(status_code=503, detail="Gateway not initialized")
    params = request.query_params
    if (
        params.get("hub.mode") == "subscribe"
        and params.get("hub.verify_token") == gateway_service.config.verify_token
    ):
        return Response(content=params.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(status_code=403, detail="Verify token mismatch")


@app.post("/webhook/instagram")
async def receive_instagram_webhook(request: Request):
    if gateway_service is None:
        raise HTTPException(status_code=503, detail="Gateway not initialized")

    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not gateway_service.verify_signature(body, signature):
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    try:
        return gateway_service.handle_payload(payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/gateway/poll/dms")
async def poll_instagram_dms():
    if gateway_service is None:
        raise HTTPException(status_code=503, detail="Gateway not initialized")
    try:
        return await asyncio.to_thread(gateway_service.poll_recent_dms)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/gateway/poll/comments")
async def poll_instagram_comments():
    if gateway_service is None:
        raise HTTPException(status_code=503, detail="Gateway not initialized")
    try:
        return await asyncio.to_thread(gateway_service.poll_recent_comments)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
