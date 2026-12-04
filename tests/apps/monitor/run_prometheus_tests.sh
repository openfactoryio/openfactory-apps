#!/bin/bash
set -euo pipefail

# Run Prometheus recording rule checks from the repository root.
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."

# Validate the OpenFactory Monitor recording rules.
docker run --rm \
    -v "$PWD:/repo:ro" \
    -w /repo \
    --entrypoint /bin/promtool \
    prom/prometheus:latest \
    check rules apps/monitor/monitor_rules.yml

# Execute the OpenFactory Monitor recording rule tests.
docker run --rm \
    -v "$PWD:/repo:ro" \
    -w /repo \
    --entrypoint /bin/promtool \
    prom/prometheus:latest \
    test rules tests/apps/monitor/test_monitor_rules.yml
