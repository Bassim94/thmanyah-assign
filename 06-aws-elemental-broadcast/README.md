# Task 06: AWS Elemental Broadcast Pipeline

Send a live feed from OBS or vMix to AWS Elemental and record it to S3.

## Requirements

- [x] Configure OBS or vMix as the contribution encoder
- [x] Deliver the feed to AWS Elemental
- [x] Output Full HD 1080p video
- [x] Set video bitrate to at least 12 Mbps
- [x] Set audio bitrate to 192 kbps
- [x] Encode video with HEVC (H.265)
- [x] Calculate bits per pixel (BPP) for the selected settings
- [x] Record the output to S3 as .mxf or .ts

## Implementation

```mermaid
flowchart LR
    subgraph pc[This PC]
        obs[OBS<br>1080p30] -->|H.264, 25 Mbps<br>RTMP, inside the PC| enc[FFmpeg in Docker<br>makes HEVC]
    end
    subgraph aws[AWS, Frankfurt]
        in[MediaLive input<br>SRT, port 5050] --> ch[MediaLive channel<br>HEVC 1080p30]
        ch -->|.ts file| s3[(S3 bucket)]
    end
    enc -->|HEVC 15 Mbps, AAC 192 kbps<br>encrypted SRT over the internet| in
```

| Setting | Asked for | Used |
|---|---|---|
| Picture | At least Full HD | 1920 × 1080, 30 frames per second |
| Video bitrate | At least 12 Mbps | 15 Mbps, constant |
| Audio | 192 kbps | AAC, stereo, 192 kbps |
| Video format | HEVC | HEVC, Main profile |
| Recording | `.mxf` or `.ts` in S3 | `.ts` |

| Path | Contents |
|---|---|
| `encoder/` | The container that receives OBS, makes HEVC and sends it to AWS |
| `terraform/` | The MediaLive input and channel, the S3 bucket, the password and the permissions |
| `live.py` | Starts AWS, runs the broadcast, always stops AWS, and measures the recording |

### Bitrate and bits per pixel (BPP)

BPP is the number of bits available for each pixel of each frame. It allows different sizes and frame rates to be compared.

```text
BPP = video bitrate / (width × height × frames per second)
    = 15,000,000 / (1920 × 1080 × 30)
    = 0.241
```

| Bitrate | Frames per second | BPP | |
|---|---|---|---|
| 12 Mbps | 30 | 0.193 | The minimum of the task |
| **15 Mbps** | **30** | **0.241** | **Chosen** |
| 15 Mbps | 60 | 0.121 | Half the bits for each frame |

Why 15 Mbps and not 12:

- **Always above the minimum.** A setting of exactly 12 can measure slightly below 12.
- **The live encoder needs it.** A fast encoder compresses less efficiently, so it needs more bits for the same quality.
- **The video is encoded again in AWS.** A better source loses less in the second step.
- **The price is the same.** AWS charges one price for inputs between 10 and 20 Mbps.

30 frames per second matches the film. It also gives every frame twice the bits of 60, and costs less in AWS.

### Why these parts

- **FFmpeg after OBS:** OBS can make HEVC only with the graphics chip, and Dell has switched HEVC off on this laptop. OBS therefore sends high-quality H.264 inside the PC, and FFmpeg makes the HEVC with x265. The internet carries only HEVC.
- **SRT over the internet:** it repairs lost packets within a fixed delay and encrypts the stream with AES-256. RTMP is not encrypted, and on a bad line it falls further and further behind, so it is used only inside the PC.
- **MediaLive:** the only Elemental service that receives a live stream, encodes it and writes a recording to S3 by itself.
- **`.ts` and not `.mxf`:** MediaLive records only transport streams. MediaConvert can write MXF, but not with HEVC inside.

### Security

- The input accepts only the internet address of this PC, and only with the right password.
- The password is generated into `secrets/`, which Git ignores. AWS keeps it in Secrets Manager. It is not in the Terraform state.
- In this account, MediaLive may use only this bucket and this password.
- The microphone and the desktop sound are switched off in OBS.

## All the steps

Requires Docker, Terraform 1.11 or later, the AWS CLI with a signed-in profile named `thmanyah`, and Python 3.9 or later. The commands are for PowerShell.

### 1. Install OBS

The portable version of OBS 33.0.3 needs no administrator rights. The test video is the open film [Big Buck Bunny](https://peach.blender.org/), 1080p at 30 frames per second.

```powershell
mkdir $HOME\OBS
cd $HOME\OBS
curl.exe -L -o obs.zip https://github.com/obsproject/obs-studio/releases/download/33.0.3/OBS-Studio-33.0.3-Windows-x64.zip
curl.exe -L -o film.zip https://download.blender.org/demo/movies/BBB/bbb_sunflower_1080p_30fps_normal.mp4.zip
tar -xf obs.zip
tar -xf film.zip
New-Item portable_mode.txt
cd bin\64bit
.\obs64.exe
```

### 2. Configure OBS

| Page in Settings | Setting | Value |
|---|---|---|
| Stream | Service | Custom |
| Stream | Server | `rtmp://127.0.0.1:1935/live` |
| Stream | Stream key | `obs` |
| Output, Streaming tab | Mode, encoder | Advanced, QuickSync H.264 |
| Output, Streaming tab | Rate control, bitrate | CBR, 25000 Kbps |
| Output, Streaming tab | Keyframe interval | 1 second |
| Output, Audio tab | Track 1 | 192 Kbps |
| Audio | Desktop audio and microphones | Disabled |
| Video | Base and output resolution | 1920x1080 |
| Video | Frames per second | 30 |

Then add the film: **Sources**, **+**, **Media Source**, choose the file and tick **Loop**.

### 3. Start the encoder and test it without AWS

```powershell
cd 06-aws-elemental-broadcast
mkdir recordings, secrets
cd encoder
docker compose up -d --build
```

The first start creates the password. In OBS, click **Start Streaming**, wait a minute, and click **Stop Streaming**. Without an address in AWS, the result is saved on the PC:

```powershell
docker compose run --rm encoder ffprobe -hide_banner /recordings/test.ts
```

It must show `hevc (Main)`, `1920x1080`, `30 fps` and `aac`.

### 4. Create the AWS part

```powershell
cd ..\terraform
terraform init
terraform apply
```

This creates 8 items: the S3 bucket, the password and its value, a role with its permissions, the list of allowed addresses, the SRT input and the channel. The channel is created switched off.

Terraform cannot create an SRT input yet, so `input.tf` starts a small CloudFormation template for it.

### 5. Go live

```powershell
cd ..
python live.py
```

1. The script turns the channel on, which takes one or two minutes, and starts the encoder with the address of AWS.
2. It asks for **Start Streaming** in OBS. Before this moment OBS cannot connect.
3. It counts down five minutes and shows any alert from AWS.
4. It stops the channel, also after an error or Ctrl+C, and waits until AWS confirms it.
5. It asks for **Stop Streaming** in OBS.

If the window is closed by mistake, `python live.py stop` stops the channel.

### 6. Check the recording

```powershell
python live.py check
```

This downloads the recording from S3 and measures its format, size, bitrates and BPP.

### 7. Delete everything

```powershell
cd terraform
terraform destroy
```

This also deletes the recording in S3. The copy in `recordings/` stays on the PC.

### Cost

| Item | Price in Frankfurt |
|---|---|
| Channel while it is on | $3.08 per hour, at least 10 minutes for each start ($0.51) |
| Channel and input while they are off | $0.02 per hour together |
| Password and storage | A few cents |

The two broadcasts cost about $1 in total.

## Validation

Measured on 27 December 2026 from the file that MediaLive wrote to S3:

| Requirement | Result |
|---|---|
| Full HD | 1920 × 1080, 30 frames per second |
| Video at least 12 Mbps | 15.00 Mbps |
| Audio 192 kbps | 192 kbps, AAC |
| HEVC | HEVC, Main profile |
| BPP | 15,003,207 / (1920 × 1080 × 30) = 0.241 |
| Recording in S3 | `broadcast-1080p.000000.ts`, 213 seconds, 449 MB |

Quality of the broadcast:

| Check | First broadcast | Final broadcast |
|---|---|---|
| Frames dropped by OBS | 306 when checked (7.2 %) | **0** |
| Packets lost on the internet line, each minute | 4 to 15 % | 1 to 4 % |
| Packets that could not be repaired | About 3,200 | **0** |
| Gaps that AWS had to fill | About 13 seconds | **0** |

The first broadcast already met every setting, but it was jumpy. OBS was sending 50 Mbps, too much for the encoder, and one second was too short to repair the line. The final one uses 25 Mbps from OBS, a lighter x265 preset and 4 seconds for repair. The recording has no more repeated frames than the film itself.

### Evidence

| Image | Shows |
|---|---|
| [MediaLive](../report/screenshots/06-aws-live.png) | The channel running without alerts, with a preview of the live picture |
| [OBS](../report/screenshots/06-obs-live.png) | OBS during the broadcast, with 0 dropped frames |
| [Recording](../report/screenshots/06-recording.png) | The file in S3 and its measurements, rendered as an image |
| [Stream](../report/screenshots/06-obs-stream.png), [output](../report/screenshots/06-obs-output.png), [video](../report/screenshots/06-obs-video.png) and [audio](../report/screenshots/06-obs-audio.png) settings | The configuration of OBS |

Limits: one PC, one internet line and a single-pipeline channel, so a failure of any of them stops the broadcast. A real event would use two encoders on two lines and a standard channel, which runs two pipelines in different zones. The 4 seconds of repair time also add 4 seconds of delay.

The images show frames from Big Buck Bunny, © Blender Foundation, licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
