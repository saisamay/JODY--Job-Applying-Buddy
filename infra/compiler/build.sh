#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
docker build -t jody-latex:1 infra/compiler
docker image inspect --format '{{.Id}}' jody-latex:1 | tee .venv/jody-latex-image.tmp
mv .venv/jody-latex-image.tmp .venv/jody-latex-image
