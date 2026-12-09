import base64
import json
import os
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

app = Flask(__name__)

# Folders and file extensions to skip so we don't waste tokens on noise
IGNORED_DIRS = {
    "node_modules", ".git", ".github", "__pycache__", ".venv", "venv",
    "dist", "build", ".next", "coverage", "vendor", "assets", "images"
}
IGNORED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp",
    ".pdf", ".zip", ".tar", ".gz", ".lock", ".min.js", ".min.css",
    ".map", ".woff", ".woff2", ".ttf", ".mp4", ".mp3"
}

# Files that reveal the most about a repository's architecture
PRIORITY_FILENAMES = {
    "readme.md", "package.json", "requirements.txt", "pyproject.toml",
    "dockerfile", "docker-compose.yml", "main.py", "app.py", "server.py",
    "index.js", "index.ts", "server.js", "server.ts", "app.js", "app.tsx",
    "main.go", "cargo.toml", "pom.xml"
}


def get_github_headers():
    """Builds headers for GitHub API requests."""
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def parse_github_url(repo_url):
    """Extracts (owner, repo) from a GitHub URL."""
    cleaned_url = repo_url.strip().rstrip("/")
    if cleaned_url.endswith(".git"):
        cleaned_url = cleaned_url[:-4]

    parsed = urlparse(cleaned_url)
    if "github.com" not in parsed.netloc.lower():
        raise ValueError("Please enter a valid github.com repository URL.")

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise ValueError("URL must look like https://github.com/owner/repo")

    return parts[0], parts[1]


def is_ignored_path(file_path):
    """Returns True if a path is inside an ignored folder or has a binary/noisy extension."""
    parts = file_path.split("/")
    for folder in parts[:-1]:
        if folder.lower() in IGNORED_DIRS:
            return True

    filename = parts[-1].lower()
    for ext in IGNORED_EXTENSIONS:
        if filename.endswith(ext):
            return True

    return False


def fetch_repo_tree(owner, repo):
    """Fetches repository metadata and the filtered list of file paths."""
    headers = get_github_headers()

    meta_url = f"https://api.github.com/repos/{owner}/{repo}"
    meta_resp = requests.get(meta_url, headers=headers, timeout=15)
    if meta_resp.status_code == 404:
        raise ValueError("Repository not found. Make sure it is a public GitHub repo.")
    if meta_resp.status_code == 403:
        raise ValueError("GitHub API rate limit hit. Add a free GITHUB_TOKEN to your .env file.")
    meta_resp.raise_for_status()

    meta_data = meta_resp.json()
    default_branch = meta_data.get("default_branch", "main")
    description = meta_data.get("description") or "No description provided."

    tree_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1"
    tree_resp = requests.get(tree_url, headers=headers, timeout=15)
    tree_resp.raise_for_status()

    raw_tree = tree_resp.json().get("tree", [])
    clean_files = []
    for item in raw_tree:
        if item.get("type") == "blob":
            path = item.get("path", "")
            if not is_ignored_path(path):
                clean_files.append(path)

    return {
        "owner": owner,
        "repo": repo,
        "default_branch": default_branch,
        "description": description,
        "files": clean_files[:250],
    }


def select_key_files(file_paths, max_files=10):
    """Picks high-signal files first, then shallow source files."""
    priority_list = []
    regular_list = []

    for path in file_paths:
        filename = path.split("/")[-1].lower()
        if filename in PRIORITY_FILENAMES:
            priority_list.append(path)
        elif path.count("/") <= 2:
            regular_list.append(path)

    combined = priority_list + regular_list
    return combined[:max_files]


def fetch_file_contents(owner, repo, branch, selected_paths, max_chars_per_file=3500):
    """Downloads and decodes text content for the selected key files."""
    headers = get_github_headers()
    file_snippets = {}

    for path in selected_paths:
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={branch}"
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code != 200:
            continue

        data = resp.json()
        if data.get("encoding") == "base64" and data.get("content"):
            try:
                decoded = base64.b64decode(data["content"]).decode("utf-8", errors="ignore")
                file_snippets[path] = decoded[:max_chars_per_file]
            except Exception:
                continue

    return file_snippets


def build_claude_prompt(repo_info, file_snippets):
    """Builds the structured architecture-mapping prompt used in both Free Mode and API Mode."""
    tree_text = "\n".join(repo_info["files"])
    snippets_text = ""
    for path, content in file_snippets.items():
        snippets_text += f"\n--- FILE: {path} ---\n{content}\n"

    return f"""You are a senior software architect. Analyze this GitHub repository and build a clear, accurate interactive architecture map.

Repository: {repo_info['owner']}/{repo_info['repo']}
Description: {repo_info['description']}

File Tree:
{tree_text}

Key File Contents:
{snippets_text}

Return ONLY valid JSON (no markdown, no extra commentary) matching this exact schema:
{{
  "repo_name": "{repo_info['owner']}/{repo_info['repo']}",
  "summary": "2-sentence plain-English explanation of what this project does.",
  "tech_stack": ["Python", "Flask"],
  "nodes": [
    {{
      "id": "unique_snake_case_id",
      "label": "Short Component Name",
      "layer": "frontend | backend | core | data | config | external",
      "files": ["path/to/file1.py", "path/to/file2.py"],
      "responsibility": "Clear 2-3 sentence explanation of what this component does.",
      "dependencies": ["What it calls or relies on"],
      "execution_notes": "How data enters, gets processed, and exits this component."
    }}
  ],
  "edges": [
    {{
      "source": "source_node_id",
      "target": "target_node_id",
      "label": "short action verb (e.g. sends HTTP request, queries, imports)"
    }}
  ],
  "execution_flow": [
    {{
      "step": 1,
      "node_id": "matching_node_id",
      "title": "Short step title",
      "description": "What happens at this step in the runtime flow."
    }}
  ]
}}

Rules:
- Create between 5 and 10 meaningful architectural components (do not make a node for every single file).
- Every edge's source and target MUST match a valid node id.
- Every execution_flow step's node_id MUST match a valid node id.
- Base everything strictly on the files provided.
"""


def extract_json_text(raw_text):
    """Strips markdown fences or leading/trailing prose around a JSON object."""
    text = raw_text.strip()
    if "```" in text:
        lines = text.splitlines()
        cleaned = []
        in_block = False
        for line in lines:
            if line.strip().startswith("```"):
                in_block = not in_block
                continue
            if in_block:
                cleaned.append(line)
        if cleaned:
            text = "\n".join(cleaned).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def analyze_with_claude_api(prompt):
    """Optional API Mode: sends the prompt directly to Claude via Anthropic SDK."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is missing in .env. Switch to Free Mode to use claude.ai for $0.")

    try:
        import anthropic
    except ImportError:
        raise ValueError("The 'anthropic' package is not installed. Run pip install anthropic or use Free Mode.")

    client = anthropic.Anthropic(api_key=api_key)
    model_id = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip()

    message = client.messages.create(
        model=model_id,
        max_tokens=4000,
        messages=[{"role": "user", "content": prompt}],
    )

    raw_response = message.content[0].text
    clean_json = extract_json_text(raw_response)
    return json.loads(clean_json)


def collect_repo_context(repo_url):
    """Runs the shared GitHub fetching + filtering pipeline."""
    owner, repo = parse_github_url(repo_url)
    repo_info = fetch_repo_tree(owner, repo)
    selected_paths = select_key_files(repo_info["files"])
    file_snippets = fetch_file_contents(
        owner, repo, repo_info["default_branch"], selected_paths
    )
    prompt = build_claude_prompt(repo_info, file_snippets)
    return repo_info, file_snippets, prompt


@app.route("/")
def index():
    has_api_key = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    return render_template("index.html", has_api_key=has_api_key)


@app.route("/api/prepare-prompt", methods=["POST"])
def prepare_prompt():
    """Free Mode endpoint: fetches repo files and returns a copy-ready prompt for claude.ai."""
    payload = request.get_json(silent=True) or {}
    repo_url = payload.get("url", "").strip()

    if not repo_url:
        return jsonify({"error": "Please paste a GitHub repository URL."}), 400

    try:
        repo_info, file_snippets, prompt = collect_repo_context(repo_url)
        return jsonify({
            "repo_name": f"{repo_info['owner']}/{repo_info['repo']}",
            "files_scanned": len(repo_info["files"]),
            "files_read": list(file_snippets.keys()),
            "prompt": prompt,
        })
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except Exception as err:
        return jsonify({"error": f"Unexpected error: {str(err)}"}), 500


@app.route("/api/parse-response", methods=["POST"])
def parse_response():
    """Free Mode endpoint: cleans and validates JSON pasted back from claude.ai."""
    payload = request.get_json(silent=True) or {}
    raw_text = payload.get("raw_text", "").strip()
    files_scanned = payload.get("files_scanned", 0)
    files_read = payload.get("files_read", [])

    if not raw_text:
        return jsonify({"error": "Please paste Claude's JSON response first."}), 400

    try:
        clean_json = extract_json_text(raw_text)
        architecture = json.loads(clean_json)

        if "nodes" not in architecture or not isinstance(architecture["nodes"], list):
            raise ValueError("JSON is missing a valid 'nodes' list.")

        architecture["files_scanned"] = files_scanned
        architecture["files_read"] = files_read
        return jsonify(architecture)
    except json.JSONDecodeError:
        return jsonify({"error": "Could not parse JSON. Make sure you copied Claude's full response."}), 400
    except ValueError as err:
        return jsonify({"error": str(err)}), 400


@app.route("/api/analyze", methods=["POST"])
def analyze_repo():
    """API Mode endpoint: end-to-end automated mapping using ANTHROPIC_API_KEY."""
    payload = request.get_json(silent=True) or {}
    repo_url = payload.get("url", "").strip()

    if not repo_url:
        return jsonify({"error": "Please paste a GitHub repository URL."}), 400

    try:
        repo_info, file_snippets, prompt = collect_repo_context(repo_url)
        architecture = analyze_with_claude_api(prompt)
        architecture["files_scanned"] = len(repo_info["files"])
        architecture["files_read"] = list(file_snippets.keys())
        return jsonify(architecture)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except json.JSONDecodeError:
        return jsonify({"error": "Claude returned malformed JSON. Please try again."}), 500
    except Exception as err:
        return jsonify({"error": f"Unexpected error: {str(err)}"}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
