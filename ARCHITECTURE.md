# Architecture

## System Overview

The system is a patient simulator that makes outbound phone calls to Pretty Good AI's Athena voice agent. Each call follows a specific test scenario — from routine appointment scheduling to adversarial privacy probes — while recording both sides of the conversation for analysis.

## How It Works

```
run_all.py (driver)
   │  POST /dialout with scenario_id
   ▼
server.py (FastAPI)
   │  1. Creates Twilio outbound call via REST API
   │  2. Twilio calls target, fetches TwiML from /twiml
   │  3. TwiML tells Twilio to open WebSocket to /ws
   ▼
bot.py (Pipecat pipeline per call)
   │
   └─ Pipeline:
        TwilioTransport (μ-law 8kHz audio in/out)
            → Deepgram STT (streaming transcription)
            → TranscriptLogger (captures both sides to JSONL)
            → LLM Context Aggregator
            → Claude Sonnet (patient persona, scenario-specific prompt)
            → Cartesia TTS (~90ms first-byte)
            → TwilioTransport (audio back to call)

   Side-channels:
   - Twilio dual-channel recording → fetched as MP3 post-call
   - TranscriptLogger → timestamped JSONL per call
```

## Key Design Decisions

**Pipecat over raw WebSockets**: Pipecat handles VAD (voice activity detection), turn-taking, and interruption out of the box. Reimplementing these would cost days and the evaluation rubric weights "natural turn-taking" heavily. It's also pure Python and open-source, which avoids the "black box managed service" signal the evaluators flag.

**Claude Sonnet for the patient persona**: Sonnet stays in character better than alternatives and produces the natural conversational messiness (hesitation, fillers, partial answers) that makes a simulated patient sound real rather than scripted. Temperature is set to 0.9 with max_tokens at 300 to keep responses short and natural-sounding.

**Scenario-as-system-prompt**: Each scenario is a system prompt overlay on a shared base prompt. The base prompt encodes speech rules (short sentences, fillers, don't dump info). The overlay adds the patient identity, intent, and specific test behaviors. This means adding a new scenario is just adding a dictionary entry — no code changes.

**Transcript logger as a pipeline processor**: Rather than post-processing recordings, the TranscriptLogger sits in the Pipecat pipeline and captures frames in real time. TranscriptionFrames (STT output = what the agent said) and TextFrames (LLM output = what our bot will say) are logged with timestamps. This gives immediate, structured transcripts without depending on recording quality.

**Twilio dual-channel recording**: `record=True` with `recording_channels=dual` on the outbound call gives us a clean MP3 with each speaker on a separate channel. This is the deliverable recording — the JSONL transcript is the structured supplement.
