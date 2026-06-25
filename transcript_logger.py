"""transcript_logger.py — Captures both sides of the conversation from the Pipecat pipeline.

Uses two processors placed at different points in the pipeline:
- AgentTranscriptLogger: after STT, captures what Athena's agent says
- PatientTranscriptLogger: after LLM, captures what our patient bot says

Both write to a shared TranscriptCollector that saves to JSONL.
"""

import json
import os
import time
from datetime import datetime, timezone

from loguru import logger
from pipecat.frames.frames import (
    Frame,
    TranscriptionFrame,
    TextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

TRANSCRIPTS_DIR = "transcripts"


class TranscriptCollector:
    """Shared state that collects transcript entries from both pipeline positions."""

    def __init__(self, call_id: str, scenario_id: str):
        self.call_id = call_id
        self.scenario_id = scenario_id
        self.entries: list[dict] = []
        self._start_time = time.time()
        os.makedirs(TRANSCRIPTS_DIR, exist_ok=True)

    def add(self, role: str, text: str):
        self.entries.append(
            {
                "role": role,
                "text": text,
                "timestamp": round(time.time() - self._start_time, 2),
                "ts_utc": datetime.now(timezone.utc).isoformat(),
            }
        )

    def save(self):
        filename = f"{self.scenario_id}_{self.call_id}.jsonl"
        filepath = os.path.join(TRANSCRIPTS_DIR, filename)
        with open(filepath, "w") as f:
            for entry in self.entries:
                f.write(json.dumps(entry) + "\n")
        logger.info(f"Transcript saved: {filepath} ({len(self.entries)} entries)")


class AgentTranscriptLogger(FrameProcessor):
    """Placed after STT — captures TranscriptionFrames (what the Athena agent says)."""

    def __init__(self, collector: TranscriptCollector):
        super().__init__()
        self._collector = collector

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        if isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self._collector.add("agent", frame.text)
            logger.debug(f"[AGENT] {frame.text}")
        await self.push_frame(frame, direction)


class PatientTranscriptLogger(FrameProcessor):
    """Placed after LLM — captures TextFrames (what our patient bot says)."""

    def __init__(self, collector: TranscriptCollector):
        super().__init__()
        self._collector = collector
        self._buffer = ""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        if isinstance(frame, TextFrame) and frame.text.strip():
            # LLM streams tokens — accumulate into sentences for cleaner logs
            self._buffer += frame.text
            # Flush on sentence-ending punctuation
            if any(self._buffer.rstrip().endswith(p) for p in (".", "!", "?", "...", ",")):
                self._collector.add("patient", self._buffer.strip())
                logger.debug(f"[PATIENT] {self._buffer.strip()}")
                self._buffer = ""
        await self.push_frame(frame, direction)
