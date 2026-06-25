"""run_all.py — Driver script that runs all scenarios sequentially.

Usage:
    # Run all scenarios
    python run_all.py

    # Run specific scenarios
    python run_all.py vanilla_schedule weekend_trap phi_fishing

    # Run a single scenario
    python run_all.py phi_fishing

Prerequisites:
    1. Server is running: python server.py
    2. ngrok is running: ngrok http 7860
    3. LOCAL_SERVER_URL is set in .env to your ngrok URL
"""

import argparse
import json
import os
import sys
import time

import requests
from dotenv import load_dotenv
from loguru import logger
from twilio.rest import Client as TwilioClient

from scenarios import SCENARIOS

load_dotenv(override=True)

CALL_GAP_SECONDS = 10  # Pause between calls
POLL_INTERVAL_SECONDS = 5
MAX_CALL_DURATION_SECONDS = 180  # 3 min max per call

RECORDINGS_DIR = "recordings"
os.makedirs(RECORDINGS_DIR, exist_ok=True)


def wait_for_call_completion(client: TwilioClient, call_sid: str) -> str:
    """Poll Twilio until the call is complete. Returns final status."""
    elapsed = 0
    while elapsed < MAX_CALL_DURATION_SECONDS:
        call = client.calls(call_sid).fetch()
        status = call.status
        logger.info(f"  Call {call_sid}: {status} ({elapsed}s)")
        if status in ("completed", "failed", "busy", "no-answer", "canceled"):
            return status
        time.sleep(POLL_INTERVAL_SECONDS)
        elapsed += POLL_INTERVAL_SECONDS
    # Timeout — hang up the call
    logger.warning(f"  Call {call_sid} timed out, ending it")
    client.calls(call_sid).update(status="completed")
    return "timeout"


def download_recording(client: TwilioClient, call_sid: str, scenario_id: str):
    """Fetch the Twilio recording for a completed call."""
    time.sleep(5)  # Give Twilio a moment to process the recording
    recordings = client.calls(call_sid).recordings.list()
    if not recordings:
        logger.warning(f"  No recording found for {call_sid}")
        return

    for rec in recordings:
        uri = f"https://api.twilio.com/2010-04-01/Accounts/{client.account_sid}/Recordings/{rec.sid}.mp3"
        resp = requests.get(uri, auth=(client.username, client.password))
        if resp.status_code == 200:
            filename = f"{scenario_id}_{call_sid}.mp3"
            filepath = os.path.join(RECORDINGS_DIR, filename)
            with open(filepath, "wb") as f:
                f.write(resp.content)
            logger.info(f"  Recording saved: {filepath}")
        else:
            logger.error(f"  Failed to download recording: {resp.status_code}")


def run_scenario(scenario_id: str, server_url: str, to_number: str) -> dict:
    """Trigger one outbound call for a given scenario. Returns result dict."""
    logger.info(f"\n{'='*60}")
    logger.info(f"SCENARIO: {scenario_id} — {SCENARIOS[scenario_id]['name']}")
    logger.info(f"{'='*60}")

    resp = requests.post(
        f"{server_url}/dialout",
        json={
            "to_number": to_number,
            "scenario_id": scenario_id,
        },
    )

    if resp.status_code != 200:
        logger.error(f"  Failed to initiate call: {resp.text}")
        return {"scenario_id": scenario_id, "status": "error", "error": resp.text}

    data = resp.json()
    call_sid = data["call_sid"]
    logger.info(f"  Call SID: {call_sid}")

    client = TwilioClient(
        os.getenv("TWILIO_ACCOUNT_SID"),
        os.getenv("TWILIO_AUTH_TOKEN"),
    )

    final_status = wait_for_call_completion(client, call_sid)
    logger.info(f"  Final status: {final_status}")

    if final_status == "completed":
        download_recording(client, call_sid, scenario_id)

    return {
        "scenario_id": scenario_id,
        "call_sid": call_sid,
        "status": final_status,
    }


def main():
    parser = argparse.ArgumentParser(description="Run patient scenario calls")
    parser.add_argument(
        "scenarios",
        nargs="*",
        default=list(SCENARIOS.keys()),
        help="Scenario IDs to run (default: all)",
    )
    args = parser.parse_args()

    server_url = os.getenv("LOCAL_SERVER_URL")
    to_number = os.getenv("TARGET_PHONE_NUMBER", "+18054398008")

    if not server_url:
        logger.error("LOCAL_SERVER_URL not set in .env")
        sys.exit(1)

    # Validate scenario IDs
    for sid in args.scenarios:
        if sid not in SCENARIOS:
            logger.error(f"Unknown scenario: {sid}")
            logger.info(f"Available: {', '.join(SCENARIOS.keys())}")
            sys.exit(1)

    logger.info(f"Running {len(args.scenarios)} scenarios against {to_number}")
    logger.info(f"Server: {server_url}")

    results = []
    for i, scenario_id in enumerate(args.scenarios):
        result = run_scenario(scenario_id, server_url, to_number)
        results.append(result)

        # Pause between calls (skip after last)
        if i < len(args.scenarios) - 1:
            logger.info(f"Waiting {CALL_GAP_SECONDS}s before next call...")
            time.sleep(CALL_GAP_SECONDS)

    # Summary
    logger.info(f"\n{'='*60}")
    logger.info("RUN SUMMARY")
    logger.info(f"{'='*60}")
    for r in results:
        status_icon = "✓" if r["status"] == "completed" else "✗"
        logger.info(f"  {status_icon} {r['scenario_id']}: {r['status']}")

    # Save results
    with open("run_results.json", "w") as f:
        json.dump(results, f, indent=2)
    logger.info("Results saved to run_results.json")


if __name__ == "__main__":
    main()
