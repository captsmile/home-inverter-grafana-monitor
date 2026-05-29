FROM alpine:3.22.2

RUN apk add --update --no-cache python3 py3-pip gcc python3-dev musl-dev socat netcat-openbsd

RUN pip3 install --no-cache --upgrade pip setuptools minimalmodbus influxdb influxdb-client[ciso] --break-system-packages

RUN mkdir /monitor
WORKDIR /monitor
COPY monitor.py /monitor
COPY ups /monitor/ups
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

RUN echo "* * * * * python3 /monitor/monitor.py" >> /etc/crontabs/root && crontab -l
ENTRYPOINT ["/entrypoint.sh"]
