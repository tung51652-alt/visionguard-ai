# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- ONNX model artifacts published as the `models-v1` GitHub release; `make models` downloads and verifies them.
- Demo GIF, dashboard screenshots and first CPU performance measurements in the README.
- CPU-only factory demo with a seeded dashboard login, an automatic restricted
  zone, live alerts, and JPEG and MP4 evidence playback.
- Local API evidence storage with signed links and retention cleanup.
- Multi-stage AI engine image, an optional GPU engine profile, and
  `make demo`, `make demo-down`, and `make build-ai`.

### Changed

- Added per-service memory limits to the base and demo Compose stacks.
- Translated the dashboard and API documentation messages to English.

### [2.0.0]

#### Added

- Environment-backed settings, configurable process logging, and a unified CLI.
- Make targets, Ruff and mypy configuration, pre-commit hooks, and CI for all three services.
- A SHA-256 model manifest, a verified artifact downloader, and model cards.
- English service guides, architecture decision records, and the MIT license.

#### Changed

- Organized the camera engine, API, and web dashboard into independent service directories.
- Split the camera pipeline into ingestion, perception, analytics, delivery, and orchestration modules.
- Moved Triton configuration, research code, and Compose files into dedicated directories.
- Moved versioned ONNX artifacts out of Git and documented how to provision them.

#### Removed

- Removed the experimental OSNet Re-ID path and obsolete prototype code.

## [1.0.0] MVP

### Added

- Camera-local tracking and per-camera fall, PPE, and restricted-zone analytics.
- Live camera previews, operator alerts, and a violation dashboard.
- PostgreSQL persistence and Azure Blob evidence uploads.
