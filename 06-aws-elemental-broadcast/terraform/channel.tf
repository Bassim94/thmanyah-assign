# The channel receives the stream and writes the recording.
# Terraform only creates it. live.py starts it and stops it.
resource "aws_medialive_channel" "broadcast" {
  name          = "thmanyah-broadcast"
  channel_class = "SINGLE_PIPELINE"
  role_arn      = aws_iam_role.medialive.arn
  log_level     = "DISABLED"

  input_specification {
    codec            = "HEVC"
    input_resolution = "HD"
    maximum_bitrate  = "MAX_20_MBPS"
  }

  input_attachments {
    input_attachment_name = "obs"
    input_id              = aws_cloudformation_stack.input.outputs["InputId"]

    input_settings {
      audio_selector {
        name = "obs-audio"
      }
    }
  }

  destinations {
    id = "s3"

    settings {
      url = "s3ssl://${aws_s3_bucket.recordings.id}/broadcast"
    }
  }

  encoder_settings {
    timecode_config {
      source = "SYSTEMCLOCK"
    }

    # Video: HEVC, Full HD, 30 pictures a second, 15 Mbps constant.
    video_descriptions {
      name   = "video"
      width  = 1920
      height = 1080

      codec_settings {
        h265_settings {
          rate_control_mode     = "CBR"
          bitrate               = 15000000
          buf_size              = 15000000
          framerate_numerator   = 30
          framerate_denominator = 1
          scan_type             = "PROGRESSIVE"
          profile               = "MAIN"
          level                 = "H265_LEVEL_4_1" # Level 4 allows only 12 Mbps.
          tier                  = "MAIN"
          gop_size              = 2 # A full picture every 2 seconds.
          gop_size_units        = "SECONDS"
        }
      }
    }

    # Audio: AAC, stereo, 192 kbps.
    audio_descriptions {
      name                = "audio"
      audio_selector_name = "obs-audio"

      codec_settings {
        aac_settings {
          rate_control_mode = "CBR"
          bitrate           = 192000
          coding_mode       = "CODING_MODE_2_0"
          sample_rate       = 48000
        }
      }
    }

    # The recording: one MPEG-TS file (.ts) in S3.
    output_groups {
      name = "recording"

      output_group_settings {
        archive_group_settings {
          rollover_interval = 900 # A new file starts only after 15 minutes.

          destination {
            destination_ref_id = "s3"
          }
        }
      }

      outputs {
        output_name             = "recording"
        video_description_name  = "video"
        audio_description_names = ["audio"]

        output_settings {
          archive_output_settings {
            name_modifier = "-1080p"
            extension     = "ts"

            container_settings {
              m2ts_settings {
                audio_buffer_model = "ATSC"
                buffer_model       = "MULTIPLEX"
                rate_mode          = "CBR"
              }
            }
          }
        }
      }
    }
  }

  depends_on = [aws_iam_role_policy.medialive]
}