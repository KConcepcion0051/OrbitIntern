# OrbitIntern coworker test guide

Download the project from GitHub (**Code → Download ZIP**) and extract it to a writable folder. On Windows, double-click `Start-OrbitIntern.cmd`. If Python 3.11 or newer is missing, the launcher offers to install it. If Windows SmartScreen appears, choose **More info → Run anyway**. Python 3.13 was used to verify this package. The launcher installs app dependencies on the first run, so you’ll need internet access and access to the Python package index. Keep the terminal window open; the app opens in your browser at http://127.0.0.1:8000 once startup completes. Press Ctrl+C in that window to stop the app.

If the default port is busy, run these commands in PowerShell from the extracted folder.

```powershell
$env:ORBITINTERN_PORT = '8001'
.\Start-OrbitIntern.cmd
```

On macOS or Linux, use the same Python version range and run these commands from the extracted folder. The Windows launcher is the tested setup path.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.runtime.txt
.venv/bin/python -m uvicorn src.main:app --host 127.0.0.1 --port 8000
```

1. Before reading the remaining steps, try running a sample scan on your own. Note anything that made it hard to find or start. If you get stuck, click **Try a sample scan** with the form empty. Expect four fictional listings, a sample digest, and zero live feeds queried. This works offline after setup and requires no account or API key.
2. Switch between **Force topology** and **Sonar radar**. Try the **Remote** filter, then reset it. Open **How the score adds up** on the Python listing, and find the **Brush up on** skills on the Frontend listing. Download the Excel export and check that it is easy to read, then try CSV or JSON (JSON includes the `is_sample` field).
3. Run a live scan using **Computer Science / Cybersecurity** and the skills `Python, SQL, React, Git` and your state, or use a fictional profile closer to your field. Find up to three roles you’d consider applying for. For each, note what made it relevant and whether the match score and its fit notes agreed with your judgment. Flag any low-scoring role you’d still apply to, especially if the card says the feed only supplied a title. Select `.gov` to check available federal results. **Discovery activity** shows source counts and any failures.
4. Optionally, use a mock PDF or DOCX with the text `Computer Science. Python, SQL, React, Git. Hartford, CT.` and click **Try a sample scan**. Confirm that the skill tags appear. Try an unsupported file to check the validation message.
5. Start a live scan and click **Stop scan**, then start another scan. Click **Clear this session** and confirm the form and results reset.

For feedback, share the step number, OS and browser, what you expected, and what happened. For a live scan issue, include the affected source’s message from **Discovery activity**. Use fictional resume details and omit credentials from screenshots and reports.

The app processes resumes in memory. The ZIP has no database, private `.env`, or installed environment. Sample export files are saved only when you choose to download them.
