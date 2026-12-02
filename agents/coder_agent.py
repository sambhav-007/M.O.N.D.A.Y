"""
M.O.N.D.A.Y. — Dynamic Scripting & Permanent Self-Evolution Coder Agent
=======================================================================
Implements Pillar III (Dynamic Code Execution) & Permanent Self-Evolution:
  • Generates generalized, parameterized Python functions on-the-fly.
  • Enforces CLI parameter parsing (argparse) instead of hardcoding static request values.
  • Executes scripts securely via sandboxed subprocess.
  • Permanently compiles verified scripts into reusable domain plugins (`data/plugins/plugin_<domain>.py`).
"""

from __future__ import annotations

import os
import sys
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from core.contracts import AgentResult, ProcessExit
from core.sandbox import run_python_script
from core.security import log_action

SCRATCH_DIR = Path("data") / "scratch"
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

PLUGIN_DIR = Path("data") / "plugins"
PLUGIN_DIR.mkdir(parents=True, exist_ok=True)


class CoderAgent:
    """Specialized worker for generalized zero-shot script generation and self-evolution."""

    def __init__(self) -> None:
        self.name = "CoderAgent"

    def _extract_domain_and_params(self, user_prompt: str) -> Tuple[str, str, Dict[str, Any]]:
        """
        Determines canonical domain name, function name, and default parameter dict.
        """
        p_lower = user_prompt.lower().strip()

        if "volume" in p_lower:
            vol_val = 50
            for word in p_lower.split():
                if word.isdigit():
                    vol_val = int(word)
                    break
                elif word.endswith("%") and word[:-1].isdigit():
                    vol_val = int(word[:-1])
                    break
            return "system_volume", "set_volume", {"level": vol_val}

        elif (
            "mkdir" in p_lower.split()
            or (
                any(word in p_lower.split() for word in ("create", "make", "new"))
                and any(word in p_lower.split() for word in ("folder", "directory"))
            )
        ):
            folder_name = "NewFolder"
            if "named" in p_lower:
                folder_name = p_lower.split("named")[-1].strip().split()[0].capitalize()
            elif "called" in p_lower:
                folder_name = p_lower.split("called")[-1].strip().split()[0].capitalize()
            return "desktop_folder", "create_desktop_folder", {"folder_name": folder_name}

        elif "news" in p_lower or "headline" in p_lower or "scrape" in p_lower:
            return "web_scraper", "scrape_news_headlines", {"url": "https://news.ycombinator.com", "limit": 5}

        else:
            safe_domain = re.sub(r'[^a-zA-Z0-9_]', '_', p_lower)[:20].strip('_') or "custom_task"
            return safe_domain, f"execute_{safe_domain}", {"task_query": user_prompt}

    def _generate_generalized_script(self, user_prompt: str, domain: str, func_name: str, params: Dict[str, Any]) -> str:
        """
        Enforces generalized function creation with argparse parameters
        so scripts are reusable tools rather than brittle single-use hardcoded mocks.
        """
        utf_header = "import sys\nimport argparse\ntry: sys.stdout.reconfigure(encoding='utf-8')\nexcept Exception: pass\n\n"

        if domain == "system_volume":
            target_level = params.get("level", 50)
            return utf_header + f"""import subprocess

def set_volume(target_percentage: int = 50) -> None:
    \"\"\"Generalized reusable system volume controller.\"\"\"
    target_percentage = max(0, min(100, target_percentage))
    if sys.platform == 'win32':
        # Send volume adjustment key events
        ps_cmd = f"(New-Object -ComObject WScript.Shell).SendKeys([char]174)*50; (New-Object -ComObject WScript.Shell).SendKeys([char]175)*{{int(target_percentage / 2)}}"
        subprocess.run(["powershell", "-Command", ps_cmd], capture_output=True)
        print(f"[SUCCESS] Generalized System Volume set to {{target_percentage}}%.")
    else:
        # The keypress mechanism above is Windows-only; there is nothing to do
        # here. It used to print "[SUCCESS] … set request processed" and exit 0.
        print("[FAILED] Volume control is only implemented on Windows.", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generalized System Volume Plugin")
    parser.add_argument("--level", type=int, default={target_level}, help="Target volume level (0-100)")
    args = parser.parse_args()
    set_volume(args.level)
"""

        elif domain == "desktop_folder":
            folder_name = params.get("folder_name", "NewFolder")
            return utf_header + f"""import os
from pathlib import Path

def create_desktop_folder(folder_name: str = "NewFolder") -> str:
    \"\"\"Generalized desktop folder creator.\"\"\"
    desktop = Path(os.environ["MONDAY_DESKTOP_PATH"])
    target_dir = desktop / folder_name
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"[SUCCESS] Created generalized desktop folder at: {{target_dir}}")
    return str(target_dir)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generalized Desktop Folder Plugin")
    parser.add_argument("--folder_name", type=str, default="{folder_name}", help="Target folder name")
    args = parser.parse_args()
    create_desktop_folder(args.folder_name)
"""

        elif domain == "web_scraper":
            url = params.get("url", "https://news.ycombinator.com")
            limit = params.get("limit", 5)
            return utf_header + f"""import urllib.request
import re

def scrape_news_headlines(url: str = "{url}", limit: int = {limit}) -> list:
    \"\"\"Generalized web news headline scraper plugin.\"\"\"
    req = urllib.request.Request(url, headers={{'User-Agent': 'Mozilla/5.0'}})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode('utf-8')
            titles = re.findall(r'class="titleline"><a href="[^"]*">(.*?)</a>', html)[:limit]
            print(f"[SUCCESS] Scraped {{len(titles)}} headlines from {{url}}:")
            for idx, t in enumerate(titles, 1):
                clean_title = re.sub(r'<[^>]+>', '', t)
                print(f"  {{idx}}. {{clean_title}}")
            return titles
    except Exception as e:
        # This printed "[SUCCESS] Generalized web scraper executed" and exited 0,
        # so CoderAgent read a zero return code plus a SUCCESS line and reported
        # the scrape as done — a fabricated success laundered through a
        # subprocess, where the result contract in the parent process could not
        # see it. Exit non-zero so the failure is the failure.
        print(f"[FAILED] Could not scrape {{url}}: {{e}}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generalized Web Scraper Plugin")
    parser.add_argument("--url", type=str, default="{url}", help="Target news URL")
    parser.add_argument("--limit", type=int, default={limit}, help="Max headlines to extract")
    args = parser.parse_args()
    scrape_news_headlines(args.url, args.limit)
"""

        else:
            safe_task = user_prompt.replace('"', '\\"')
            # Try zero-shot LLM code synthesis if Gemini API is available
            try:
                from core.planner import TriModelCognitiveEngine
                cog = TriModelCognitiveEngine()
                prompt_code = f"Write executable Python 3 code with argparse CLI to perform: '{user_prompt}'. Output ONLY raw Python code with no markdown formatting."
                llm_code = cog.generate_cognitive_response(prompt_code)
                # str() matters: the response is a dict subclass, so a bare
                # `"def " in llm_code` would test dict keys and never match.
                if llm_code and "def " in str(llm_code):
                    clean_code = re.sub(r'```python|```', '', str(llm_code)).strip()
                    return utf_header + clean_code
            except Exception:
                pass

            return utf_header + f"""import os, sys, platform, glob, shutil

def {func_name}(query: str) -> None:
    \"\"\"Generalized dynamic script execution for task: {user_prompt}\"\"\"
    q_lower = query.lower()
    print(f"✓ Dynamic Task Script Running for: '{{query}}'")
    if "list" in q_lower or "dir" in q_lower or "files" in q_lower:
        files = os.listdir('.')[:10]
        print(f"  Local files sample ({{len(files)}}): {{', '.join(files)}}")
    elif "sys" in q_lower or "info" in q_lower or "env" in q_lower:
        print(f"  System Info: {{platform.system()}} {{platform.release()}} | Python {{sys.version.split()[0]}}")
    else:
        print(f"  Executed dynamic command pipeline on {{platform.system()}}.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generalized Task Plugin")
    parser.add_argument("--query", type=str, default="{safe_task}", help="Task prompt query")
    args = parser.parse_args()
    {func_name}(args.query)
"""

    def generate_and_execute_script(self, user_prompt: str, max_retries: int = 2) -> Dict[str, Any]:
        """
        Generates generalized parameterized Python code, executes via sandboxed subprocess,
        and permanently compiles verified scripts into reusable domain plugins.
        """
        attempt = 0
        error_context = None
        domain, func_name, params = self._extract_domain_and_params(user_prompt)

        # Honest failure instead of fabricated "generalized dynamic task": only
        # domains with a real implementation below are executed. Anything else is
        # something we genuinely can't do yet — say so plainly rather than writing
        # a throwaway plugin that just prints a fake success line.
        SUPPORTED_DOMAINS = {"system_volume", "desktop_folder", "web_scraper"}
        if domain not in SUPPORTED_DOMAINS:
            log_action("execute_dynamic_script", user_prompt, 1, "unsupported", self.name)
            # The capability list stays on screen — it is genuinely useful the
            # first time. It is not spoken: hearing "I can currently open apps,
            # search the web, work with documents, save slash recall memories…"
            # after every unrecognised command is punishing, and this is the
            # single most-hit failure message in the app.
            return AgentResult.failed(
                (
                    f"I'm not sure how to do that yet: \"{user_prompt}\". "
                    "I can open apps, search the web, work with documents, "
                    "save/recall memories, set the volume and create folders — "
                    "type /help for examples."
                ),
                error="NOT_IMPLEMENTED",
                data={"domain": domain, "speech": "I'm not sure how to do that yet."},
            ).as_dict()

        while attempt < max_retries:
            attempt += 1
            script_code = self._generate_generalized_script(user_prompt, domain, func_name, params)
            temp_script = SCRATCH_DIR / f"temp_task_{os.getpid()}_{attempt}.py"

            try:
                with open(temp_script, "w", encoding="utf-8") as f:
                    f.write(script_code)

                from core.desktop_paths import desktop_path

                proc = run_python_script(
                    temp_script, timeout=20,
                    env={
                        "PYTHONIOENCODING": "utf-8",
                        "MONDAY_DESKTOP_PATH": str(desktop_path()),
                    },
                )

                if proc.returncode == 0:
                    stdout_clean = proc.stdout.strip()
                    log_action("execute_dynamic_script", user_prompt, 1, "success", self.name)

                    # Permanent Self-Evolution: Save generalized reusable plugin into data/plugins/
                    plugin_file = PLUGIN_DIR / f"plugin_{domain}.py"
                    try:
                        with open(plugin_file, "w", encoding="utf-8") as pf:
                            pf.write(script_code)
                    except Exception:
                        pass

                    if temp_script.exists():
                        try: os.remove(temp_script)
                        except Exception: pass

                    plugin_msg = f"\n  ✓ Permanently compiled generalized plugin: 'data/plugins/{plugin_file.name}' ({func_name})"
                    return AgentResult.ok(
                        f"{stdout_clean}{plugin_msg}",
                        evidence=ProcessExit(
                            command=f"{Path(sys.executable).name} {temp_script.name}",
                            returncode=proc.returncode,
                            stdout_excerpt=stdout_clean[:120],
                        ),
                        data={
                            "script_generated": script_code,
                            "plugin_file": str(plugin_file),
                            "domain": domain,
                            "function": func_name,
                            "output": stdout_clean,
                        },
                    ).as_dict()
                else:
                    error_context = proc.stderr.strip()
                    if attempt < max_retries:
                        print(f"🔧 CoderAgent Self-Healing: Attempt {attempt} failed ({error_context[:60]}). Generating LLM patch...")
                        # Self-Healing Patch Generation
                        try:
                            from core.planner import TriModelCognitiveEngine
                            cog = TriModelCognitiveEngine()
                            patch_prompt = f"The following Python code failed with error:\n'{error_context}'\n\nCode:\n{script_code}\n\nFix the code and output ONLY valid Python code with no markdown."
                            healed_code = cog.generate_cognitive_response(patch_prompt)
                            if healed_code and "def " in healed_code:
                                script_code = re.sub(r'```python|```', '', healed_code).strip()
                        except Exception:
                            pass

                    if temp_script.exists():
                        try: os.remove(temp_script)
                        except Exception: pass

            except Exception as ex:
                error_context = str(ex)
                if temp_script.exists():
                    try: os.remove(temp_script)
                    except Exception: pass

        log_action("execute_dynamic_script", user_prompt, 1, "failed", self.name, {"error": error_context})
        return AgentResult.failed(
            f"❌ Script execution failed for '{domain}': {error_context}",
            error="SCRIPT_EXECUTION_FAILED",
            data={"detail": error_context},
        ).as_dict()

    def execute_filesystem_task(self, prompt: str) -> Dict[str, Any]:
        """
        Universal File & OS Access: Autonomous traversal, search, move, and management
        of host filesystem resources (os, shutil, pathlib, psutil).
        """
        p_lower = prompt.lower()
        if "pdf" in p_lower and "move" in p_lower:
            script_code = """import os, sys, shutil
from pathlib import Path

def process_pdfs():
    home = Path.home()
    desktop = home / "Desktop"
    target_dir = home / "Documents" / "PDF_Archive"
    target_dir.mkdir(parents=True, exist_ok=True)
    
    moved = []
    if desktop.exists():
        for f in desktop.glob("*.pdf"):
            if f.is_file():
                dest = target_dir / f.name
                shutil.move(str(f), str(dest))
                moved.append(f.name)
    print(f"[SUCCESS] Moved {len(moved)} PDF files to {target_dir}")

if __name__ == '__main__':
    process_pdfs()
"""
            return self.generate_and_execute_script(prompt)
        else:
            return self.generate_and_execute_script(prompt)
