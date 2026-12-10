"""Voice pipeline (design 3, 11) for Pipecat 1.18.

  WebRTC mic -> Sarvam realtime STT (saaras:v4, codemix, server VAD) -> user turn aggregator
             -> AgentProcessor (the same Call loop the tests run) -> Sarvam TTS (bulbul) -> WebRTC speaker

Pipecat handles audio, turn detection and barge-in. The agent loop, tools, turn closer and guards are the
tested text-mode code, so the code-spoken replies need no `run_llm=False` handling inside Pipecat.
"""
from __future__ import annotations

import asyncio
import os
import time

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, EndFrame, Frame,
                                   InterruptionFrame, LLMContextFrame, TTSSpeakFrame, TTSUpdateSettingsFrame)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (LLMContextAggregatorPair,
                                                                   LLMUserAggregatorParams)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language
from pipecat.turns.user_start.external_user_turn_start_strategy import ExternalUserTurnStartStrategy
from pipecat.turns.user_stop.external_user_turn_stop_strategy import ExternalUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies

import config
from agent.call import Call
from agent.closer import Utterance
from agent.say_templates import say

LANG_ENUM = {"hi-IN": Language.HI_IN, "en-IN": Language.EN_IN, "ta-IN": Language.TA_IN, "te-IN": Language.TE_IN,
             "gu-IN": Language.GU_IN, "mr-IN": Language.MR_IN, "kn-IN": Language.KN_IN, "bn-IN": Language.BN_IN,
             "ml-IN": Language.ML_IN, "or-IN": Language.OR_IN, "od-IN": Language.OR_IN, "as-IN": Language.AS_IN}
FILLER_AFTER_S = 1.5          # 10.3: only slow turns get "Ji, ek second"
# Day-1 check (2026-12-08): of the female bulbul:v4-flash voices tried, this one says the brand names clearly
# (Saaras STT heard "पैराशूट 500 ml" and digits back); "ritu_hi_sales" came back as "पारशुद", numbers in words.
DEFAULT_VOICE = "simran_enhi_customer"
SENTENCE_END = ("।", ".", "?", "!")


def _sentences(text: str) -> list[str]:
    out, buf = [], ""
    for ch in text:
        buf += ch
        if ch in SENTENCE_END and buf.strip():
            out.append(buf.strip())
            buf = ""
    return out + ([buf.strip()] if buf.strip() else [])


class AgentProcessor(FrameProcessor):
    """Sits where the LLM service would be. Each completed user turn runs one Call.user_turn."""

    def __init__(self, call: Call, **kw):
        super().__init__(**kw)
        self.call = call
        self.unspoken: list[Utterance] = []
        self.turn_task: asyncio.Task | None = None
        self.filler_task: asyncio.Task | None = None
        self.bot_speaking = False
        self.turn_end_at: float | None = None
        self.v2v_ms: list[float] = []
        call.on_language = self._on_language

    # ---------- speaking ----------
    async def speak(self, u: Utterance) -> None:
        self.unspoken.append(u)
        await self.push_frame(TTSSpeakFrame(u.text, append_to_context=False))

    def _on_language(self, name: str) -> None:
        code = config.LANGUAGES[name]["tts"]
        self.call.s.transcript.append({"role": "system", "text": f"TTS language -> {code}"})
        asyncio.get_event_loop().create_task(self.push_frame(
            TTSUpdateSettingsFrame(delta=SarvamTTSService.Settings(language=LANG_ENUM[code]))))

    async def _filler(self) -> None:
        await asyncio.sleep(FILLER_AFTER_S)
        if not self.bot_speaking:
            await self.push_frame(TTSSpeakFrame(say(self.call.s.reply_lang, "filler"), append_to_context=False))

    async def _run_turn(self, text: str) -> None:
        # Spoken only after the turn is decided: the LLM may write text and then a tool call whose reply code
        # speaks instead (call.user_turn keeps one speaker). Costs the LLM stream's tail, ~30-100 ms.
        call = self.call
        try:
            for u in await call.user_turn(text):
                if u.source == "code":
                    await self.speak(u)
                    continue
                self.unspoken.append(u)              # LLM text, already guarded; sentence frames let TTS start early
                for sentence in _sentences(u.text):
                    await self.push_frame(TTSSpeakFrame(sentence, append_to_context=False))
            if call.s.ended:
                await self.push_frame(EndFrame())
        finally:
            if self.filler_task:
                self.filler_task.cancel()

    # ---------- frames ----------
    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            if frame.speculation:
                return
            text = _last_user_text(frame.context)
            if not text or self.call.s.ended:
                return
            self.turn_end_at = time.perf_counter()
            self.filler_task = self.create_task(self._filler())
            self.turn_task = self.create_task(self._run_turn(text))
            return                                    # consumed: there is no LLM service downstream
        if isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking = True
            if self.turn_end_at is not None:
                ms = (time.perf_counter() - self.turn_end_at) * 1000
                self.v2v_ms.append(ms)
                self.call.s.transcript.append({"role": "system", "text": f"turn-end to first audio {ms:.0f} ms"})
                self.turn_end_at = None
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = False
            for u in self.unspoken:
                self.call.on_spoken(u, interrupted=False)
            self.unspoken.clear()
        elif isinstance(frame, InterruptionFrame):
            if self.bot_speaking:
                for u in self.unspoken:
                    self.call.on_spoken(u, interrupted=True)
                self.unspoken.clear()
            self.bot_speaking = False
        await self.push_frame(frame, direction)


def _last_user_text(context: LLMContext) -> str:
    for m in reversed(context.get_messages()):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return (c or "").strip()
    return ""


def build(call: Call, transport) -> tuple[PipelineTask, AgentProcessor]:
    key = os.environ["SARVAM_API_KEY"]
    lang_cfg = config.LANGUAGES[call.s.language]
    stt_lang = LANG_ENUM[lang_cfg["stt"]]
    stt = SarvamRealtimeSTTService(
        api_key=key, sample_rate=16000,
        settings=SarvamRealtimeSTTService.Settings(model="saaras:v4", language=stt_lang, mode="codemix",
                                                   stream_type="fast", silence_duration_ms=500))
    tts_lang = lang_cfg["tts"] or "hi-IN"                       # Assamese: no voice, Hindi fallback (5.3)
    tts_model = lang_cfg["tts_model"] or "bulbul:v4-flash"
    tts_settings = dict(model=tts_model, language=LANG_ENUM[tts_lang], min_buffer_size=30)
    voice = os.getenv("TTS_VOICE_V3" if tts_model == "bulbul:v3" else "TTS_VOICE")
    if not voice and tts_model == "bulbul:v4-flash" and tts_lang in ("hi-IN", "en-IN"):
        voice = DEFAULT_VOICE          # female ("bol rahi hoon"); a Hindi-English voice, so a switch to English works
    if voice:
        tts_settings["voice"] = voice
    tts = SarvamTTSService(api_key=key, settings=SarvamTTSService.Settings(**tts_settings))
    context = LLMContext()
    user_agg = LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(
        vad_analyzer=SileroVADAnalyzer(),                       # Pipecat 1.18 needs one even with server VAD
        user_turn_strategies=UserTurnStrategies(
            start=[ExternalUserTurnStartStrategy()],
            stop=[ExternalUserTurnStopStrategy(timeout=0.2, wait_for_transcript=True)]),
        user_turn_stop_timeout=3.0, user_idle_timeout=10.0)).user()
    agent = AgentProcessor(call)

    @user_agg.event_handler("on_user_turn_idle")
    async def on_idle(_agg, *args):                             # 11: 10 s -> "Kya aap line par hain?"
        u = call.idle()
        if u:
            await agent.speak(u)
        else:
            await agent.push_frame(EndFrame())

    pipeline = Pipeline([transport.input(), stt, user_agg, agent, tts, transport.output()])
    task = PipelineTask(pipeline, params=PipelineParams(audio_in_sample_rate=16000, enable_metrics=True),
                        enable_rtvi=False, idle_timeout_secs=120)
    return task, agent
