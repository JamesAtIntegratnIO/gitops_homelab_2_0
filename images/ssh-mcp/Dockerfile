# ssh-mcp: SSH to James's servers for Hermes Agent, as a read tool and a run
# tool with different trust (server.py). Built by
# .github/workflows/build-ssh-mcp-image.yaml for amd64 and arm64.
FROM docker.io/library/python:3.13-slim@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90

RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends openssh-client; \
    rm -rf /var/lib/apt/lists/*; \
    groupadd -g 10001 mcp && useradd -u 10001 -g mcp -M -d /tmp -s /usr/sbin/nologin mcp

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir --no-deps -r requirements.txt && pip check

COPY server.py .

# Build check, run the way the container runs it.
RUN python -c "import server" && ssh -V

USER 10001
EXPOSE 8000
ENTRYPOINT ["python", "/app/server.py"]
