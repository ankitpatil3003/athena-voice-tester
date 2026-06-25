"""server.py — FastAPI server handling outbound Twilio calls + WebSocket Media Streams."""

import os

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse
from loguru import logger
from twilio.rest import Client as TwilioClient
from twilio.twiml.voice_response import Connect, Stream, VoiceResponse

load_dotenv(override=True)

app = FastAPI()


def get_twilio_client() -> TwilioClient:
    return TwilioClient(
        os.getenv("TWILIO_ACCOUNT_SID"),
        os.getenv("TWILIO_AUTH_TOKEN"),
    )


@app.post("/dialout")
async def handle_dialout(request: Request) -> JSONResponse:
    """Initiate an outbound call to the target number for a given scenario."""
    data = await request.json()
    to_number = data["to_number"]
    from_number = data.get("from_number", os.getenv("TWILIO_PHONE_NUMBER"))
    scenario_id = data.get("scenario_id", "vanilla_schedule")

    local_url = os.getenv("LOCAL_SERVER_URL")
    twiml_url = f"{local_url}/twiml?scenario_id={scenario_id}"

    client = get_twilio_client()
    call = client.calls.create(
        to=to_number,
        from_=from_number,
        url=twiml_url,
        method="POST",
        record=True,  # Twilio records the full call
        recording_channels="dual",
    )

    logger.info(f"Call initiated: {call.sid} → {to_number} (scenario: {scenario_id})")
    return JSONResponse({"call_sid": call.sid, "status": "initiated", "scenario_id": scenario_id})


@app.post("/twiml")
async def serve_twiml(request: Request) -> HTMLResponse:
    """Return TwiML that connects the call to our WebSocket with scenario metadata."""
    form_data = await request.form()
    # scenario_id comes from the query string
    scenario_id = request.query_params.get("scenario_id", "vanilla_schedule")

    local_url = os.getenv("LOCAL_SERVER_URL")
    ws_url = local_url.replace("https://", "wss://").replace("http://", "ws://")

    response = VoiceResponse()
    connect = Connect()
    stream = Stream(url=f"{ws_url}/ws")
    stream.parameter(name="scenario_id", value=scenario_id)
    stream.parameter(name="to_number", value=form_data.get("To", ""))
    stream.parameter(name="from_number", value=form_data.get("From", ""))
    connect.append(stream)
    response.append(connect)
    # Keep the call alive while the WebSocket streams
    response.pause(length=180)

    return HTMLResponse(content=str(response), media_type="application/xml")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Handle WebSocket from Twilio Media Streams → run Pipecat bot."""
    from pipecat.runner.types import WebSocketRunnerArguments

    from bot import bot

    await websocket.accept()
    logger.info("WebSocket accepted")

    try:
        runner_args = WebSocketRunnerArguments(websocket=websocket)
        await bot(runner_args)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        await websocket.close()


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "7860"))
    logger.info(f"Starting server on port {port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
