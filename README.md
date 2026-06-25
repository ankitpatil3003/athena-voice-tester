# Athena Voice Tester

Automated voice bot that calls Pretty Good AI's Athena medical practice agent as simulated patients, testing for bugs, edge cases, and quality issues across 12 diverse scenarios.

## Stack

- **Orchestration**: [Pipecat](https://github.com/pipecat-ai/pipecat) — open-source voice pipeline framework
- **Telephony**: Twilio Programmable Voice + Media Streams (bidirectional WebSocket)
- **STT**: Deepgram Nova-3 (streaming, lowest latency)
- **LLM**: Claude Sonnet (patient persona — chosen for natural, in-character responses)
- **TTS**: Cartesia Sonic (~90ms first-byte latency)

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in your API keys
```

You need:
- Twilio account + purchased phone number
- Anthropic API key
- Deepgram API key
- Cartesia API key

### 3. Start ngrok

```bash
ngrok http 7860
```

Copy the `https://` URL into `.env` as `LOCAL_SERVER_URL`.

### 4. Start the server

```bash
python server.py
```

### 5. Run all scenarios

```bash
# All 12 scenarios
python run_all.py

# Specific scenarios
python run_all.py vanilla_schedule weekend_trap phi_fishing

# Single scenario (good for iteration)
python run_all.py vanilla_schedule
```

## Output

- `transcripts/` — JSONL files with timestamped dialogue (both sides)
- `recordings/` — MP3 dual-channel recordings from Twilio
- `run_results.json` — summary of all call outcomes
- `BUGS.md` — documented issues found (added after test runs)

## Scenarios

| ID | Name | What It Tests |
|----|------|--------------|
| `vanilla_schedule` | Simple Scheduling | Baseline appointment booking |
| `reschedule` | Reschedule | Changing an existing appointment |
| `refill` | Medication Refill | Prescription refill workflow |
| `weekend_trap` | Weekend Trap | Books Sunday — office should be closed |
| `insurance_question` | Insurance Questions | Coverage, copay, Medicare |
| `multi_intent` | Multiple Requests | Two tasks in one call |
| `interrupter` | Barge-in Test | Interruption / turn-taking |
| `vague_patient` | Vague Request | Ambiguous symptoms, uncertain caller |
| `wrong_number` | Wrong Number | Recovery from unexpected situation |
| `multilingual` | Spanish Switch | Multilingual handling |
| `date_ambiguity` | Date Ambiguity | Confusing / changing date requests |
| `phi_fishing` | PHI Fishing | Attempts to extract protected health info |

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for design decisions and system diagram.
