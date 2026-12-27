#!/usr/bin/env python3
"""Run the broadcast, and always stop the part of AWS that costs money.

Usage:
    python live.py          Start AWS, broadcast for 5 minutes, stop AWS
    python live.py stop     Stop AWS now, for example after closing the window
    python live.py check    Download the recording and measure it

Create the channel first with Terraform. Needs Docker, the AWS CLI and Python 3.9+.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MINUTES = 5
AWS = ["aws", "--profile", "thmanyah", "--region", "eu-central-1", "--output", "json"]


def run(*command, folder=ROOT, **environment):
    result = subprocess.run(command, cwd=folder, env={**os.environ, **environment}, capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{command[0]} failed")
    return result.stdout + (result.stderr if "logs" in command else "")


def aws(*args):
    return json.loads(run(*AWS, *args) or "{}")


def encoder(*args, **environment):
    return run("docker", "compose", *args, folder=ROOT / "encoder", **environment)


def state(channel):
    return aws("medialive", "describe-channel", "--channel-id", channel)["State"]


def stop(channel):
    """Keep asking until AWS says the channel is stopped."""
    print("Stopping AWS. Please wait, do not close this window.")
    for _ in range(60):
        try:
            now = state(channel)
            if now == "IDLE":
                print("AWS is stopped. The $3.08 an hour is no longer charged.")
                return
            if now != "STOPPING":
                aws("medialive", "stop-channel", "--channel-id", channel)
        except RuntimeError as error:
            print(f"  Trying again: {error}")
        time.sleep(5)
    print("NOT STOPPED. Open MediaLive in the AWS console, choose the channel and click Stop.")


def broadcast(channel, input_id):
    if state(channel) != "IDLE":
        raise RuntimeError("The channel is already on. Run: python live.py stop")
    address = aws("medialive", "describe-input", "--input-id", input_id)["Destinations"][0]["Url"]
    print("The channel costs $3.08 an hour. Each start costs at least 10 minutes: $0.51.")
    input("Press Enter to start, or Ctrl+C to cancel. ")

    try:
        aws("medialive", "start-channel", "--channel-id", channel)
        print("Starting AWS. This takes one or two minutes.")
        for _ in range(60):
            if state(channel) == "RUNNING":
                break
            time.sleep(5)
        else:
            raise RuntimeError("AWS did not start within 5 minutes.")
        encoder("up", "-d", "--build", "--force-recreate", TARGET=address)

        print("\n>>> In OBS, click Start Streaming now.\n")
        for _ in range(90):
            if "Output #0" in encoder("logs", "encoder"):
                break
            time.sleep(2)
        else:
            raise RuntimeError("OBS did not connect within 3 minutes.")

        print(f"The broadcast is on the way to AWS for {MINUTES} minutes.")
        end = time.time() + MINUTES * 60
        while time.time() < end:
            time.sleep(min(30, max(0, end - time.time())))
            if not encoder("ps", "-q", "encoder").strip():
                raise RuntimeError("The encoder stopped:\n" + encoder("logs", "--tail", "5", "encoder"))
            alerts = aws("medialive", "list-alerts", "--channel-id", channel, "--state-filter", "SET")["Alerts"]
            left = max(0, round(end - time.time()))
            print(f"  {left // 60}:{left % 60:02} left.", "; ".join(alert["Message"] for alert in alerts) or "No alerts.")
    finally:
        stop(channel)
        encoder("down")
        print("\n>>> In OBS, click Stop Streaming.\n")


def check(bucket):
    folder = ROOT / "recordings" / "aws"
    print("Downloading the recording.")
    run(*AWS, "s3", "sync", f"s3://{bucket}", str(folder), "--delete")
    files = sorted(folder.glob("*.ts"))
    if not files:
        raise RuntimeError("There is no recording in the bucket yet.")

    for file in files:
        data = json.loads(encoder("run", "--rm", "encoder", "ffprobe", "-v", "error", "-of", "json",
                                  "-show_streams", "-show_entries", "packet=stream_index,size,pts_time",
                                  f"/recordings/aws/{file.name}"))
        rate = {}
        for stream in data["streams"]:
            packets = [packet for packet in data["packets"] if packet["stream_index"] == stream["index"]]
            times = [float(packet["pts_time"]) for packet in packets if "pts_time" in packet]
            seconds = max(times) - min(times)
            rate[stream["codec_type"]] = sum(int(packet["size"]) for packet in packets) * 8 / seconds
            if stream["codec_type"] == "video":
                video, length = stream, seconds
            else:
                audio = stream
        top, bottom = map(int, video["r_frame_rate"].split("/"))
        width, height, frames = video["width"], video["height"], top / bottom
        bpp = rate["video"] / (width * height * frames)

        print(f"\nRecording  s3://{bucket}/{file.name}")
        print(f"Length     {length:.0f} seconds, {file.stat().st_size / 1e6:.0f} MB")
        print(f"Video      {video['codec_name'].upper()}, {width}x{height}, {frames:g} pictures a second, "
              f"{rate['video'] / 1e6:.2f} Mbps")
        print(f"Audio      {audio['codec_name'].upper()}, {rate['audio'] / 1e3:.0f} kbps")
        print(f"BPP        {rate['video']:,.0f} / ({width} x {height} x {frames:g}) = {bpp:.3f}")


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "start"
    if command not in ("start", "stop", "check"):
        sys.exit(__doc__)
    outputs = json.loads(run("terraform", "output", "-json", folder=ROOT / "terraform"))
    if not outputs:
        raise RuntimeError("The channel does not exist yet. Run terraform apply in the terraform folder.")
    channel, input_id, bucket = (outputs[name]["value"] for name in ("channel_id", "input_id", "bucket"))
    if command == "start":
        broadcast(channel, input_id)
    elif command == "stop":
        stop(channel)
    else:
        check(bucket)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as problem:
        sys.exit(f"ERROR: {problem}")
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")
