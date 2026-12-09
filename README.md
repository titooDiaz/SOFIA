# SOFIA

SOFIA is a modular Gemini-powered desktop agent for Ubuntu.

## Setup

```bash
python3 -m venv env
env/bin/pip install -r requirements-agent.txt
cp .env.example .env
```

Set `GEMINI_API_KEY` in `.env`, then run:

```bash
env/bin/python main.py
```

Open `http://127.0.0.1:3000`.

The **Ajustes** menu lets you set how long to hold Space to activate SOFIA,
the automatic silence interval, and the number of recovery attempts per failed
action. While listening, a configured silence period sends the transcription
automatically. Press Space again to finalize the current capture immediately;
press it again later to begin a new capture. Pressing Stop cancels a running
task. SOFIA gives a short spoken result instead of narrating individual steps.

SOFIA verifies desktop actions using a combined capture of all monitors. The
`screen_capture` permission must be authorized; the temporary capture is sent
to the configured Gemini model for verification and deleted afterwards.
Settings are stored in `~/.local/state/sofia/settings.json`.

Install the Ubuntu speech engine if it is not already present:

```bash
sudo apt install espeak-ng
```

## Security

- Never commit `.env`, API keys, audio, screenshots, or personal data.
- Gemini is configured only through `GEMINI_API_KEY`.
- Desktop actions pass through the persistent permission manager.
- `never` and `ask` policies are enforced for sensitive categories.
- Terminal execution does not use a shell and blocks destructive commands.
- The repository excludes virtual environments, audio, screenshots, databases,
  private keys, certificates, and command catalogs.
