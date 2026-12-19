# Autonomous lead enrichment agent

Give the command a list of public company domains. It visits each site in a headless browser, extracts short text excerpts and returns one JSON record per company. No database or hosted service is required for local inference.

## Quick start on Windows x64

Install 64-bit Python 3.12 with Python on PATH. Extract the ZIP to a writable folder, for example `C:\Projects\lead-agent`. Open the folder and double-click **Run-Windows.cmd**. No API key, administrator access or environment activation is needed.

On first use the launcher creates .venv, installs requirements, uses Edge if installed (otherwise downloads Chromium), and fetches llama.cpp and Qwen into .runtime. Allow about 2 GB free space and time for a 1.1 GB model download. It verifies SHA-256 checksums before use. Interrupted model downloads can resume on the next run. The launcher starts a local server on a free loopback port, waits for it, runs the agent and stops the server. Subsequent runs reuse the downloads.

Open **output.json** for your results. **sample.json** is the included example. To run just one target from PowerShell or check the installation after setup:

```powershell
.\Run-Windows.cmd postman.com --output demo.json
.\.venv\Scripts\python.exe -m unittest -v
```

For a different OS, a small download or a machine where executable downloads are restricted, use the manual setup and Groq option below. Do not disable system security controls.

## Manual setup

Python 3.12, PowerShell, from this directory

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
Copy-Item .env.example .env
```

On macOS or Linux use `source .venv/bin/activate` and `cp .env.example .env`. If Chromium installation is unavailable and Edge is installed, set `BROWSER_CHANNEL=msedge`.

### Choose one model

**Local, no account required.** On Windows x64 download [llama.cpp CPU](https://github.com/ggml-org/llama.cpp/releases/download/b13518/llama-b13518-bin-win-cpu-x64.zip) and extract it to a folder named llama next to the project folder. Run the commands below in the project directory to download [Qwen2.5 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) once (about 1.1 GB) and start the model.

```powershell
curl.exe -fL -C - https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf -o qwen.gguf
..\llama\llama-server.exe -m qwen.gguf --host 127.0.0.1 --port 8080 -c 4096 -np 1 -a qwen -t 4
```

Put `LOCAL_MODEL=qwen` in .env. Keep the server running and open another terminal in the project directory. Activate the same virtual environment. Stop the server with Ctrl+C after use.

**Groq alternative.** Leave LOCAL_MODEL blank and set GROQ_API_KEY in .env using [Groq Console](https://console.groq.com/keys). Set GROQ_MODEL to an available chat model supporting JSON mode. This sends public excerpts to Groq. Use only an account with free access if you want zero charges. Pricing variables default to zero and do not enforce a spending limit.

## Run and test

```powershell
python main.py
python main.py postman.com supabase.com vapi.ai --output results.json
python main.py --cached --no-search --output replay.json
python -m unittest -v
```

The first command runs all three targets and saves output.json after each domain. The second shows custom inputs. The third reuses the last page excerpts for each domain and skips external search. With a running local model this replay works offline. The tests use fixtures and mocks.

The Python CLI returns 0 when all domains succeed, 1 if any domain is partial or failed, and 2 for configuration or argument errors. Check warnings before using the data. Missing model configuration stops before browsing. If a configured model is unreachable, the agent still saves page sources and emails. Use a separate output file for each run you want to keep.

## Sample run

[sample.json](sample.json) uses live Edge page excerpts from Postman, Supabase and Vapi, replayed with local Qwen2.5 1.5B Instruct. To regenerate from scratch, start the model and run `python main.py --output sample.json`. For a quick demo, use `python main.py postman.com`. The sample includes public addresses for different purposes, including privacy and support. They are not necessarily sales contacts.

The model returns separate product and benefit sentences. The program joins these into the overview. A small pattern also recovers explicitly stated CEO or CTO titles when the model misses them. An empty team means no supported match was extracted from the pages visited.

## How it works

1. **browser.py** reads the JavaScript-rendered DOM with Playwright. A small decision loop ranks discovered links after each page. It prefers leadership pages, then contact pages when email is missing, then pricing. It stops after five attempts or enough evidence. Only use trusted public domains.
2. BeautifulSoup removes scripts, navigation and repeated text. Regex collects same-domain emails. The agent sends at most 4,800 characters of page evidence to the model.
3. **extract.py** requests JSON. **main.py** validates the result with Pydantic, checks names and roles against excerpts and merges observed contact data. Missing fields stay empty. If a leader lacks a profile, DuckDuckGo HTML search looks for a matching name and company in a LinkedIn result title. Search matches need manual verification. Search can be blocked or return no matches.
4. The completeness score gives 0.4 for validated summary and audience, 0.1 for multiple pages, 0.2 each for email and leadership, and 0.1 for a profile. It measures coverage, not factual certainty. Usage comes from the model response. Estimated API cost is input and output token counts times their respective rates per million, divided by one million.
5. Browser timeouts and server failures get one retry. The agent records challenges, rate limits and missing pages as warnings. A failed extraction preserves contact evidence with partial status. A failed crawl does not stop later domains.

## Limitations

Only common paths on the main host and www are followed. Site changes, slow rendering and short excerpts can hide people or contact details. The LLM can misinterpret marketing text or associate the wrong title with a person. Review the sources before using results. Avoid publishing .env, caches or model files.
