#!/usr/bin/env bash
set -euo pipefail
# Preparación del sistema; el código se instala después mediante SSH con un archivo local.
dnf install -y python3.13 python3.13-pip
