"""Browser voice demo: FastAPI + Pipecat SmallWebRTC. Open http://localhost:7860, pick a retailer, talk.

The page shows the live transcript, state and cart by polling /api/state. Synthetic contacts only: the
"call" is the browser microphone, never a phone number.
"""
from __future__ import annotations

import asyncio
import base64
import os
import secrets
from pathlib import Path

import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from loguru import logger
from pipecat.pipeline.runner import PipelineRunner
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest, SmallWebRTCRequestHandler
from pipecat.transports.smallwebrtc.connection import IceServer
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

import config
from agent.call import Call
from agent.llm import make
from data import loader
from engine import planner
from output.writer import StockBook, Writer
from voice.pipeline import build

STATIC = Path(__file__).parent / "static"


def ice_servers() -> list[dict]:
    """STUN always; TURN when TURN_URLS is set. A cloud host such as Render accepts no inbound UDP, so audio
    must go through a TURN relay there."""
    servers = [{"urls": ["stun:stun.l.google.com:19302"]}]
    urls = [u.strip() for u in os.getenv("TURN_URLS", "").split(",") if u.strip()]
    if urls:
        servers.append({"urls": urls, "username": os.getenv("TURN_USERNAME", ""),
                        "credential": os.getenv("TURN_CREDENTIAL", "")})
    return servers


def create_app(llm_option: str) -> FastAPI:
    app = FastAPI()
    data = loader.get()
    writer, stock = Writer(), StockBook(data)
    ice = ice_servers()
    handler = SmallWebRTCRequestHandler(ice_servers=[IceServer(**i) for i in ice])
    password = os.getenv("DEMO_PASSWORD")

    @app.middleware("http")
    async def basic_auth(request: Request, call_next):
        """A public URL spends the Sarvam key, so DEMO_PASSWORD (any user name) guards every page but /healthz."""
        if not password or request.url.path == "/healthz":
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.startswith("Basic "):
            try:
                given = base64.b64decode(auth[6:]).decode().split(":", 1)[-1]
            except ValueError:
                given = ""
            if secrets.compare_digest(given.encode(), password.encode()):
                return await call_next(request)
        return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Marico demo"'})

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/api/ice")
    async def ice_config():
        return ice
    calls: dict[str, Call] = {}

    def llms():
        llm = make(llm_option)
        other = next((o for o in config.LLM_OPTIONS if o != llm_option), None)
        try:
            return llm, make(other) if other else None
        except RuntimeError:
            return llm, None

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/plan")
    async def plan():
        rows = planner.plan(data, config.DEMO_LANGUAGES)
        dnc = [{"rid": r, "name": x.name, "language": x.language} for r, x in data.retailers.items() if x.dnc]
        return {"rows": [r.__dict__ for r in rows], "dnc": dnc, "llm": llm_option}

    @app.post("/api/offer")
    async def offer(request: Request, background: BackgroundTasks, rid: str = "R003"):
        body = await request.json()
        if rid not in data.retailers:
            raise HTTPException(404, "unknown retailer")
        if not planner.can_dial(data, rid):
            raise HTTPException(403, f"{rid} is on the do-not-call list: never dialled")
        req = SmallWebRTCRequest(sdp=body["sdp"], type=body["type"], pc_id=body.get("pc_id"),
                                 restart_pc=body.get("restart_pc"))

        async def on_connection(conn):
            llm, fallback = llms()
            call = Call(data, rid, llm, writer=writer, stock=stock, fallback_llm=fallback, auto_spoken=False)
            calls[conn.pc_id] = call
            transport = SmallWebRTCTransport(webrtc_connection=conn, params=TransportParams(
                audio_in_enabled=True, audio_out_enabled=True, audio_in_sample_rate=16000))
            task, agent = build(call, transport)

            @transport.event_handler("on_client_connected")
            async def on_connected(_t, _c):
                await agent.speak(call.start())

            @transport.event_handler("on_client_disconnected")
            async def on_disconnected(_t, _c):
                if not call.s.ended:
                    call.hangup()
                await task.cancel()

            background.add_task(PipelineRunner(handle_sigint=False).run, task)

        answer = await handler.handle_web_request(req, on_connection)
        return answer

    @app.get("/api/state")
    async def state(pc_id: str):
        call = calls.get(pc_id)
        if call is None:
            return {"ready": False}
        s = call.s
        return {"ready": True, "call_id": s.call_id, "state": s.state, "ended": s.ended, "outcome": s.outcome,
                "language": s.reply_language,
                "cart": [{"sku": l.sku, "item": data.products[l.sku].label, "qty": l.qty,
                          "value": l.qty * data.products[l.sku].price} for l in s.cart.values()],
                "pending": s.pending_offer.kind if s.pending_offer else None,
                "transcript": s.transcript[-40:], "order": s.order}

    return app


def serve(llm_option: str, port: int = 7860, host: str = "127.0.0.1") -> None:
    from dotenv import load_dotenv
    load_dotenv(config.ROOT / ".env")
    make(llm_option)                                  # fail early if the key is missing
    if not os.getenv("SARVAM_API_KEY"):
        raise SystemExit("Set SARVAM_API_KEY in .env for speech-to-text and text-to-speech")
    logger.info(f"Open http://localhost:{port}")
    uvicorn.run(create_app(llm_option), host=host, port=port)
