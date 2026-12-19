import os

# Tests never call a real model: force MockTutor in app.agent.runtime regardless of ../.env.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
