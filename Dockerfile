FROM oraclelinux:8

RUN dnf -y install oracle-instantclient-release-el8 && \
    dnf -y install oracle-instantclient-basic python3.11 python3.11-pip && \
    dnf clean all

WORKDIR /app

COPY requirements.txt .
RUN python3.11 -m pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN mkdir -p /app/logs

ENV PYTHONUNBUFFERED=1 \
    TZ=America/Maceio

EXPOSE 8766
CMD ["python3.11", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8766", "--root-path", "/api-rmlabore"]
