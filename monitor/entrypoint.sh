#!/bin/sh
if [ -n "$SERIAL_HOST" ]; then
    SERIAL_PORT=${SERIAL_PORT:-8899}
    echo "Network mode: connecting to ${SERIAL_HOST}:${SERIAL_PORT}"
    (while true; do
        socat PTY,link=/dev/ttyUSB0,raw,echo=0,mode=777 TCP:${SERIAL_HOST}:${SERIAL_PORT},keepalive,keepidle=10,keepintvl=5,keepcnt=3
        echo "socat: connection lost, retrying in 5s..."
        sleep 5
    done) &
    echo "Waiting for ${SERIAL_HOST}:${SERIAL_PORT}..."
    until nc -z ${SERIAL_HOST} ${SERIAL_PORT} 2>/dev/null; do sleep 1; done
    echo "Connected to ${SERIAL_HOST}:${SERIAL_PORT}"
    sleep 1
fi
exec crond -f -l 8
