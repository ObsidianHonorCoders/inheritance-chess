# Inheritance Chess

<img src="https://raw.githubusercontent.com/Calileus/inheritance-chess/a161e37a0641c0c9bf320bb5716651b8efa9d9cf/.github/inheritance-chess-icon.png" alt="inheritance-chess-icon" width="150" height="105">

## Documentation

See **[docs/README.md](docs/README.md)** for current architecture, build, and testing documentation.
Historical notes are kept only in **[CHANGELOG.md](CHANGELOG.md)**.

## Overview

Inheritance Chess is a modular C++ chess engine organized into focused components for shared board state, piece logic, rule enforcement, notation translation, event dispatch, orchestration, and engine search.

## Technical Specifications

- **Language**: C++20
- **Build System**: CMake (root project uses 3.20+, scripts use 3.28+)
- **Documentation**: Doxygen
- **Platform Support**: Windows, Linux, macOS
- **License**: Apache License 2.0

## Component Architecture

- `domain/core/chess_common_interface` (CCI): shared types, `Grid`, `Move`, `Position`, apply/undo state
- `domain/core/chess_pieces_logic` (CPL): raw piece move generation and attack detection
- `domain/core/chess_board_manager` (CBM): legality filtering, check/mate/stalemate, draw checks
- `domain/core/chess_translation_unit` (CTU): FEN/SAN/PGN/protocol translation
- `domain/core/chess_event_system` (CES): event subscription and emission
- `domain/core/chess_game_handler` (CGH): orchestration facade and game lifecycle control
- `domain/core/chess_engine_interface` (CEI): search and evaluation engine

## Backend Adapter

The provider-neutral C++ HTTP adapter is in `backend/`. Its routes follow [the OpenAPI contract](backend/openapi.yaml), and its production authentication and game-application dependencies are deliberately injected. A loopback-only, in-memory development server is available for local frontend play; it is not suitable for LAN or Cloudflare Tunnel exposure. See [the backend README](backend/README.md).

### Deployment readiness

The repository includes a Docker Compose path for a restricted private preview. See the [deployment runbook](backend/DEPLOYMENT.md) for setup, smoke and authenticated checks, and backup/restore drills. The deployment path has passed local container and CI-style tests, but the actual Cloudflare Tunnel, public hostname and origin isolation, target Linux storage, and representative load still need verification on the intended host before inviting users. Account recovery is not available until a trusted recovery channel is selected.

## Executable Entry Points

- `domain/core/chess_game_handler/src/ichess_runner.cpp`: interactive runner executable (`ichess_runner`)
- `domain/core/chess_game_handler/src/2p_game.cpp`: two-player console executable (`ichess_2p`)

## Build and Run

Primary scripts are under `cmake/`.

### Decoupled flow

```bash
cmake -P cmake/configure_and_build.cmake
cmake -P cmake/run_tests.cmake
cmake -P cmake/run_main_runner.cmake
cmake -P cmake/run_2p_game.cmake
```

### Legacy wrapper flow (compatibility)

```bash
cmake -P cmake/build_and_run_project.cmake
cmake -P cmake/build_2p_game_and_run.cmake
```

## Repository Structure

```
inheritance-chess/
├── .github/workflows/       CI workflows
├── backend/
│   ├── deployment/          Backend service deployment files
│   ├── include/             Backend public headers
│   ├── src/                 HTTP service and application sources
│   └── tests/               Backend tests
├── cmake/                   Build, test, and runner scripts
├── deployment/              Docker Compose, gateway, and deployment checks
├── docs/                    Architecture, build, and testing documentation
├── domain/core/             Chess domain libraries
│   ├── chess_board_manager/
│   ├── chess_common_interface/
│   ├── chess_engine_interface/
│   ├── chess_event_system/
│   ├── chess_game_handler/
│   ├── chess_pieces_logic/
│   └── chess_translation_unit/
├── frontend/
│   ├── public/
│   └── src/                 Web client
├── tests/                   Top-level CMake tests
├── CMakeLists.txt
├── CMakePresets.json
├── Doxyfile
├── README.md
└── CHANGELOG.md
```

## Project Management

This project uses an engineering-focused Kanban workflow documented in `docs/kanban.md`.
