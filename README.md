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
