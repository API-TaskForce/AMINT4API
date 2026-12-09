from amint4api.discovery import AGENTS, build_prompt

API = {"slug": "mailersend", "name": "MailerSend", "seed_url": "https://www.mailersend.com/pricing",
       "domains": ["mailersend.com"]}


def test_prompts_are_filled():
    for agent in AGENTS:
        prompt, version = build_prompt(agent, API)
        assert "MailerSend" in prompt and "mailersend.com" in prompt
        assert "{api_name}" not in prompt and "{categories}" not in prompt
        assert len(version) == 12
