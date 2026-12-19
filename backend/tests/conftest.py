import os

# Tests never call a real model: force MockTutor in app.agent.runtime regardless of ../.env.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
# Trigger tests use the real-use reading threshold the eval labels describe (the demo default is 30 s).
os.environ["PROACTIVE_DWELL_S"] = "240"
