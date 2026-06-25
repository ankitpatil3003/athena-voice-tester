"""bot.py — Pipecat pipeline for patient simulator voice bot.

Receives a WebSocket connection from Twilio Media Streams, runs a pipeline of
Deepgram STT → Claude (patient persona) → Cartesia TTS, and logs both sides
of the conversation to a JSONL transcript file.
"""

import os
import sys

from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import parse_telephony_websocket
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.anthropic.llm import AnthropicLLMService
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.workers.runner import WorkerRunner

from scenarios import SCENARIOS
from transcript_logger import AgentTranscriptLogger, PatientTranscriptLogger, TranscriptCollector

load_dotenv(override=True)

logger.remove(0)
logger.add(sys.stderr, level="DEBUG")


async def run_bot(transport, scenario_id: str, call_sid: str, handle_sigint: bool):
    """Build and run the Pipecat pipeline for one call."""
    scenario = SCENARIOS.get(scenario_id, SCENARIOS["vanilla_schedule"])

    llm = AnthropicLLMService(
        api_key=os.getenv("ANTHROPIC_API_KEY"),
        settings=AnthropicLLMService.Settings(
            model="claude-sonnet-4-5-20250514",
            system_instruction=scenario["system_prompt"],
            max_tokens=300,
            temperature=0.9,
        ),
    )

    stt = DeepgramSTTService(
        api_key=os.getenv("DEEPGRAM_API_KEY"),
        settings=DeepgramSTTService.Settings(
            model="nova-3",
            language="en",
        ),
    )

    tts = CartesiaTTSService(
        api_key=os.getenv("CARTESIA_API_KEY"),
        settings=CartesiaTTSService.Settings(
            voice="db6b0ed5-d5d3-463d-ae85-518a07d3c2b4",  # Cartesia's library - Skylar US Voice - Friendly Guide
        ),
    )

    collector = TranscriptCollector(call_id=call_sid, scenario_id=scenario_id)
    agent_logger = AgentTranscriptLogger(collector)
    patient_logger = PatientTranscriptLogger(collector)

    context = LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
        ),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            agent_logger,        # captures what Athena agent says (STT output)
            user_aggregator,
            llm,
            patient_logger,      # captures what our patient bot says (LLM output)
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info(f"Call connected — scenario: {scenario_id}")

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Call ended — scenario: {scenario_id}")
        collector.save()
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=handle_sigint)
    await runner.add_workers(worker)
    await runner.run()


async def bot(runner_args: RunnerArguments):
    """Entry point called by the WebSocket handler in server.py."""
    transport_type, call_data = await parse_telephony_websocket(runner_args.websocket)
    logger.info(f"Transport: {transport_type}")

    body = call_data.get("body", {})
    scenario_id = body.get("scenario_id", "vanilla_schedule")
    call_sid = call_data.get("call_id", "unknown")

    logger.info(f"Starting bot — scenario={scenario_id}, call_sid={call_sid}")

    serializer = TwilioFrameSerializer(
        stream_sid=call_data["stream_id"],
        call_sid=call_sid,
        account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
        auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
    )

    transport = FastAPIWebsocketTransport(
        websocket=runner_args.websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=serializer,
        ),
    )

    await run_bot(transport, scenario_id, call_sid, runner_args.handle_sigint)
