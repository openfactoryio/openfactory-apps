# ------------------------------------------------------------------------------
# 🐳 Dockerfile for the OpenFactory Streamlit Demo
#
# Build from this directory:
#   docker build -t demo-streamlit-app .
# ------------------------------------------------------------------------------

# ---- builder stage ----
FROM python:3.14-slim AS builder

# Argument for version management
ARG OFA_VERSION=main

# Install git for the OpenFactory Git dependency
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# Create virtualenv
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir \
       "openfactory[streamlit] @ git+https://github.com/openfactoryio/openfactory-core.git@${OFA_VERSION}"

# ---- final stage ----
FROM python:3.14-slim

# Arguments for non-root user creation
ARG UNAME=streamlit-demo
ARG UID=1200
ARG GID=1200

# Argument for version management
ARG VERSION=dev

# Create runtime user/group
RUN groupadd --gid $GID $UNAME \
    && useradd --create-home --uid $UID --gid $GID $UNAME

# Copy virtualenv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# App setup
WORKDIR /app
COPY --chown=$UNAME:$UNAME src/ ./src/

# Set environment variables
ENV APPLICATION_VERSION=${VERSION}
ENV PYTHONUNBUFFERED=1

EXPOSE 4000

# Switch to non-root user
USER $UNAME

# Run the OpenFactory application (not the Streamlit CLI)
ENTRYPOINT ["python", "src/main.py"]
