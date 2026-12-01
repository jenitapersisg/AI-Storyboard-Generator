# AI Storyboard Generator

A modern, beginner-friendly web application that generates structured 8-part project storyboards using **Python (Flask)**, **SQLite**, **HTML/CSS/JavaScript**, and a **locally running Ollama LLM (`llama3.2`)**.

## Features

- **Structured 8-Section Storyboard Generation**:
  1. Project Overview
  2. Objective
  3. Features
  4. Target Users
  5. Functional Requirements
  6. Modules
  7. Workflow
  8. Expected Outcome
- **100% Local AI**: Connects directly to Ollama's local REST API (`http://localhost:11434`) using the `llama3.2` model—no external AI API keys required.
- **Inline Editing & Per-Section Regeneration**: Edit any generated section directly in the browser or regenerate an individual section with optional refinement instructions.
- **SQLite Persistence**: Save, search, retrieve, update, and delete previous storyboards from the sidebar.
- **One-Click Download**: Export any storyboard as **Markdown (`.md`)**, **Plain Text (`.txt`)**, or **JSON (`.json`)**.
- **Graceful Error Handling**: Live Ollama connection indicator and helpful error messages if Ollama is offline or `llama3.2` is not yet pulled.

## Technology Stack

- **Backend**: Python, Flask
- **AI Engine**: Ollama (local API) + `llama3.2`
- **Database**: SQLite (`sqlite3`)
- **Frontend**: HTML5, CSS3, Vanilla JavaScript

## Project Structure

```text
AI_Storyboard_Generator/
├── app.py                      # Main Flask server and REST API endpoints
├── requirements.txt            # Python package dependencies
├── .gitignore                  # Files excluded from Git (venv, *.db, __pycache__)
├── README.md                   # Documentation and setup instructions
├── database/
│   ├── __init__.py             # Marks database/ as a Python package
│   └── database.py             # SQLite connection, table setup, and CRUD helpers
├── services/
│   ├── __init__.py             # Marks services/ as a Python package
│   └── ollama_service.py       # Local Ollama REST API client and prompt builders
├── templates/
│   └── index.html              # Responsive AI dashboard HTML page
├── static/
│   ├── style.css               # Dashboard layout, card styling, and animations
│   └── script.js               # Frontend state, API calls, editing, and downloads
└── tests/
    └── test_app.py             # Automated unit and API integration tests
```

## Prerequisites

1. **Python 3.10+** installed.
2. **Ollama** installed locally from [ollama.com](https://ollama.com).
3. Pull the **Llama 3.2** model:
   ```bash
   ollama pull llama3.2
   ```

## Running the Application in VS Code Terminal

1. Open the `AI_Storyboard_Generator` folder in VS Code and open the integrated terminal (`Ctrl + `` `).
2. Activate the virtual environment:
   - **Windows (PowerShell)**:
     ```powershell
     .\venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux**:
     ```bash
     source venv/bin/activate
     ```
3. Install dependencies (if not already installed):
   ```bash
   pip install -r requirements.txt
   ```
4. Ensure Ollama is running in the background (or run in a separate terminal):
   ```bash
   ollama serve
   ```
5. Start the Flask application:
   ```bash
   python app.py
   ```
6. Open your browser and visit:
   ```text
   http://127.0.0.1:5000
   ```

## Running Automated Tests

Run the unit and Flask API tests from the VS Code terminal:

```bash
python -m unittest discover -s tests -v
```

## Troubleshooting

- **"Could not connect to local Ollama at http://localhost:11434"**  
  Start Ollama using `ollama serve` (or launch the Ollama desktop app) and click the refresh button in the sidebar status box.
- **"Model 'llama3.2' was not found in Ollama"**  
  Download the model locally by running `ollama pull llama3.2`.
