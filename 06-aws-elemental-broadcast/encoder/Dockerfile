# A small Linux computer with FFmpeg, which includes the HEVC encoder x265.
FROM alpine:3.25
RUN apk add --no-cache ffmpeg
COPY start.sh /start.sh
# Windows ends lines differently from Linux. This removes the difference.
RUN sed -i 's/\r$//' /start.sh
CMD ["sh", "/start.sh"]