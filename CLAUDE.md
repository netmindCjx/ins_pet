# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Agentic-Desktop-Pet is an AI desktop pet application built with:
- **Godot 4.x** (frontend) - Handles the desktop pet UI, animations, transparent window, and user interaction
- **Python FastAPI** (backend) - AI agent with tools, LLM integration, and streaming responses

## Development Commands

### Backend (Python/FastAPI)
```bash
# Start the backend server (required for full functionality)
cd backend && uv run main.py

# Run linting
cd backend && ruff check .
```

### Frontend (Godot)
- Open the `godot/` folder in Godot 4.3+ editor
- Use **Compatibility Mode** (not Forward Plus) - configured in project.godot
- Export via: Editor > Manage Export Templates > Project > Export
- Theme `.pck` files go in `themes/` folder alongside the executable

## Architecture

### Backend Structure (`backend/learn_agent/`)
```
learn_agent/
├── agent/agent.py     # Core Agent class with tool calling loop
├── llm.py             # LLM abstraction (OpenAI-compatible API)
├── memory.py          # Conversation memory/context management
└── tool/              # Toolkit system with plugins
    ├── toolkit.py     # Base Toolkit class
    ├── file_tool.py   # File system operations
    ├── todo_tool.py   # Todo list management
    ├── weather_tool.py
    └── ...
```

**Agent Flow**: User query → Memory → LLM → (Tool calls if needed) → Memory → Response

### Frontend Structure (`godot/`)
```
godot/
├── global/           # Autoloaded singletons
│   ├── Globals.gd    # Global state (is_busy, session_uuid)
│   ├── SignalManager.gd  # Event bus for UI communication
│   ├── PresetManager.gd  # Preset management
│   └── HTTPManager.gd    # SSE client for backend communication
├── scripts/          # Core application logic
│   ├── app.gd        # Main controller, model settings
│   ├── canvas.gd     # Character canvas with animations
│   └── ...
└── themes/           # Loadable character themes (.pck)
```

### Communication Flow
1. User inputs text in Godot UI
2. `SignalManager.user_query` emits the message
3. `HTTPManager` sends POST to `http://127.0.0.1:8000/chat`
4. Backend `Agent.run_stream()` yields SSE events
5. `HTTPManager._parse_sse()` parses events and emits signals
6. `SignalManager.message_received` updates the UI

### Key Files
- `backend/main.py:80` - `/chat` endpoint with SSE streaming
- `godot/global/HTTPManager.gd:73` - SSE parser and event handler
- `godot/global/SignalManager.gd` - Global event bus (signals connect UI to logic)
- `godot/scripts/app.gd:30` - Theme loading via `ProjectSettings.load_resource_pack()`

## Key Conventions

- Backend uses `uv` for Python package management
- Frontend uses GDScript with typed variables (`var name: String = ""`)
- Global singletons in `global/` are autoloaded (see `project.godot` [autoload] section)
- Events flow through `SignalManager` for loose coupling
- Theme `.pck` files are loaded at runtime for mod-like customization

