# RepoLens — Google Maps for Codebases

Paste any public GitHub repository URL and **RepoLens** turns it into an interactive architecture map powered by Claude. Click any component to inspect its responsibilities, key files, dependencies, and runtime execution flow.

## Two Ways to Run

1. **Free Mode ($0 — No API Key Required, Default)**
   - Paste any public GitHub URL in RepoLens.
   - Python fetches the recursive file tree and high-signal source files, filters out noise (`node_modules`, lockfiles, images), and builds a structured architecture prompt.
   - Click **Copy Prompt**, paste it into free [claude.ai](https://claude.ai), copy Claude's JSON output, and paste it back into RepoLens to render the interactive map.
2. **API Mode (Optional)**
   - Add an `ANTHROPIC_API_KEY` to `.env`, switch the top toggle to **API Mode**, and RepoLens calls Claude directly in one click.

## Quick Start (Windows / macOS / Linux)

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the app (no API key needed for Free Mode!)
python app.py
```

Open `http://127.0.0.1:5000` in your browser, paste any public GitHub URL (or click **Try Demo**), and map the codebase.

> **Tip:** GitHub allows 60 unauthenticated API requests/hour. If you scan many repos, copy `.env.example` to `.env` and add a free GitHub personal access token (`GITHUB_TOKEN`) to raise the limit to 5,000 requests/hour.

## Project Structure

```text
repolens/
├── app.py               # Procedural Flask backend (GitHub fetcher, prompt builder, Free & API modes)
├── requirements.txt     # Python dependencies
├── .env.example         # Optional environment variables
├── .gitignore           # Excludes secrets and virtual environments
├── README.md            # Project documentation
└── templates/
    └── index.html       # Cytoscape.js interactive architecture map + Free Mode workflow
```
