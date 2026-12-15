# Built on GitHub Actions runners (7 GB RAM) — never on the 2GB VM itself,
# per the plan's cost/RAM constraints (see CLAUDE.md).

FROM python:3.12-slim AS builder

# build-essential covers source builds for any dependency without a prebuilt
# wheel for the target platform (e.g. pandas/numpy on an uncommon arch) —
# stays out of the final runtime image below.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY pyproject.toml ./
RUN python -m venv /venv \
    && /venv/bin/pip install --no-cache-dir --upgrade pip \
    && /venv/bin/pip install --no-cache-dir .

FROM python:3.12-slim

RUN groupadd --system app && useradd --system --gid app --no-create-home app
COPY --from=builder /venv /venv
WORKDIR /app
COPY app ./app
COPY sql ./sql
COPY docker/entrypoint.sh ./docker/entrypoint.sh
RUN chmod +x docker/entrypoint.sh && chown -R app:app /app

USER app
ENV PATH="/venv/bin:$PATH"
EXPOSE 8000

ENTRYPOINT ["./docker/entrypoint.sh"]
