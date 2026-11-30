FROM python:3.12.10-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git=1:2.* ca-certificates less \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir flit-core==3.12.0 pytest==9.2.0 hypothesis==6.170.26 \
    && pip download --no-deps --no-binary=:all: click==8.5.1 -d /tmp \
    && tar -xzf /tmp/click-8.5.1.tar.gz --strip-components=1 -C /app \
    && rm -f /tmp/click-8.5.1.tar.gz \
    && git init -q \
    && git config user.email "taskforge@local" \
    && git config user.name "TaskForge AI" \
    && git add -A \
    && git commit -q -m "Baseline pallets/click 8.5.1 (cf19179e8e2fd54c601378cec9e0d21bb12b6fb1)" \
    && pip install --no-cache-dir --no-build-isolation --no-deps -e .

COPY . /tests/
RUN chmod +x /tests/test.sh /tests/run_verifier.py
