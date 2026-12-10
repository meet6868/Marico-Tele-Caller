"""The voice AgentProcessor inside a real Pipecat pipeline, fed the frames the user aggregator would send.

No audio and no API keys: a ScriptedLLM stands in for the model, and the test checks what reaches TTS.
"""
import asyncio
import copy

import pytest

pipecat = pytest.importorskip("pipecat")

from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, LLMContextFrame,  # noqa: E402
                                   TTSSpeakFrame)

from pipecat.processors.aggregators.llm_context import LLMContext  # noqa: E402
from pipecat.tests.utils import SleepFrame, run_test  # noqa: E402

from agent.call import Call  # noqa: E402
from agent.llm import ScriptedLLM  # noqa: E402
from data import loader  # noqa: E402
from output.writer import Writer  # noqa: E402
from voice.pipeline import AgentProcessor  # noqa: E402


def ctx(*user_lines):
    c = LLMContext()
    for t in user_lines:
        c.add_message({"role": "user", "content": t})
    return c


def test_turns_reach_tts_and_readback_version(tmp_path):
    turns = [
        {"user": "Haan ji.", "calls": [["verify_identity", {"confirmed_shop": True, "role": "owner"}]]},
        {"user": "Parachute 500 ml 10.", "calls": [["set_item", {"product_text": "Parachute 500 ml", "qty_text": "10"}]]},
        {"user": "Nihar ka rate?", "text": "Nihar 500 ml 148 रुपये का है। Nihar 200 ml 76 रुपये का है।"},
    ]
    call = Call(copy.deepcopy(loader.get()), "R003", ScriptedLLM(turns), writer=Writer(tmp_path), auto_spoken=False)
    call.start()
    agent = AgentProcessor(call)
    frames = [LLMContextFrame(context=ctx("Haan ji.")), SleepFrame(0.2), BotStartedSpeakingFrame(), BotStoppedSpeakingFrame(),
              LLMContextFrame(context=ctx("Haan ji.", "Parachute 500 ml 10.")), SleepFrame(0.2),
              LLMContextFrame(context=ctx("Haan ji.", "Parachute 500 ml 10.", "Nihar ka rate?")), SleepFrame(0.2)]
    down, _ = asyncio.run(run_test(agent, frames_to_send=frames, expected_down_frames=None))
    spoken = [f.text for f in down if isinstance(f, TTSSpeakFrame)]
    assert spoken[0] == "धन्यवाद! Parachute 500 ml कितने बचे हैं? पिछली बार आपने 6 लिए थे।"
    assert spoken[1].startswith("हो गया: Parachute 500 ml, 10 पीस।")
    assert spoken[2:] == ["Nihar 500 ml 148 रुपये का है।", "Nihar 200 ml 76 रुपये का है।"]   # streamed sentence by sentence
    assert not any(isinstance(f, LLMContextFrame) for f in down)                          # consumed, no LLM downstream
    assert call.s.cart["P001"].qty == 10


def test_guard_applies_to_streamed_sentences(tmp_path):
    turns = [{"user": "Discount?", "text": "Aapko 10% off milega. Aur kuch?"}]
    call = Call(copy.deepcopy(loader.get()), "R003", ScriptedLLM(turns), writer=Writer(tmp_path), auto_spoken=False)
    call.start()
    down, _ = asyncio.run(run_test(AgentProcessor(call), frames_to_send=[LLMContextFrame(context=ctx("Discount?")), SleepFrame(0.2)],
                                   expected_down_frames=None))
    spoken = [f.text for f in down if isinstance(f, TTSSpeakFrame)]
    assert spoken[0] == "मैं डिस्काउंट नहीं दे सकती, रेट billing price ही रहेगा।"
    assert "10%" not in " ".join(spoken)
