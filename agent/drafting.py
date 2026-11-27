"""Turn a sentence into a draft recipe.

The AI only proposes. Its answer must pass the same strict validation as any saved recipe, may only use
folders the person has already granted, and is returned as a draft that is switched off until the person
reviews and saves it.
"""
import json

from pydantic import ValidationError

from . import activity, permissions, recipes

SPEC = """You design automations for lunitiAI, a careful assistant that runs on the user's Windows computer.
Turn the user's request into ONE JSON object, and reply with nothing else. Shape:
{"name": "...", "description": "one sentence", "recipe": {"trigger": TRIGGER, "steps": [STEP, ...]}}

TRIGGER is one of:
  {"type": "manual"}
  {"type": "schedule", "time": "HH:MM", "days": [0,1,2,3,4,5,6]}      (0 = Monday)
  {"type": "new_file", "folder_id": FOLDER, "pattern": "*.pdf"}

STEP is one of (every step needs a short plain-English "label"):
  {"type": "ai", "label": "...", "prompt": "... {{input}} ...", "save_as": "answer_1"}
  {"type": "check", "label": "...", "target": "answer_1", "checks": [{"type": "contains_any", "value": "a, b"}]}
      check types: not_empty, contains_any, contains_all, not_contains, max_length, min_length
  {"type": "ask", "label": "...", "question": "...?", "show": "answer_1"}
  {"type": "note", "label": "...", "text": "..."}
  {"type": "list_files", "label": "...", "folder_id": FOLDER, "pattern": "*", "save_as": "files"}
  {"type": "read_files", "label": "...", "folder_id": FOLDER, "pattern": "*.txt", "max_files": 10, "save_as": "file_text"}
  {"type": "sort_files", "label": "...", "folder_id": FOLDER, "method": "by_type", "confirm": true, "save_as": "sorted"}
      or "method": "by_ai" with "categories": ["Invoices", "Receipts", "Other"] (2 to 12 simple folder names)
  {"type": "write_file", "label": "...", "folder_id": FOLDER, "filename": "Summary {{date}}.md", "content": "{{answer_1}}"}
  {"type": "web_read", "label": "...", "url": "https://SITE/page", "selector": null, "save_as": "page_text"}
  {"type": "web_changes", "label": "...", "url": "https://SITE/page", "selector": null, "save_as": "changes"}
      (remembers the page and reports what changed since the last run)
  {"type": "web_fill", "label": "...", "url": "https://SITE/form", "fields": [{"label": "Name", "value": "..."}],
   "submit": "Send", "save_as": "form_result"}      (always asks the user before sending; needs level "fill")

Rules:
- {{input}}, {{date}} and {{time}} are always available; any other {{name}} must be a "save_as" of an EARLIER step.
- FOLDER must be one of the folder ids listed below. Never invent paths or ids.
- SITE must be one of the allowed websites listed below (or a subdomain of one). Use full https:// addresses.
- Sorting or saving files needs a folder with level "organise". Filling forms needs a website with level "fill".
- Prefer "confirm": true for sort_files, and add an "ask" step before anything the user would want to check.
- lunitiAI cannot send email, log in to websites, type passwords or payment details, control other apps or
  delete files. If the request needs that, reply instead with
  {"cannot": "one friendly sentence explaining what lunitiAI can't do yet"}.
"""


class DraftFailed(Exception):
    pass


def _folders_text() -> str:
    fs, sites = permissions.list_folders(), permissions.list_sites()
    folders = ("Folders lunitiAI may use:\n" + "\n".join(f'- id "{f["id"]}": {f["label"]} ({f["path"]}), level {f["level"]}' for f in fs)) \
        if fs else "Folders lunitiAI may use: none yet."
    webs = ("Websites lunitiAI may visit:\n" + "\n".join(f'- {s["host"]}, level {s["level"]}' for s in sites)) \
        if sites else "Websites lunitiAI may visit: none yet."
    return f"{folders}\n{webs}"


def _parse(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The answer didn't contain a JSON object.")
    return json.loads(text[start:end + 1])


async def draft(sentence: str) -> dict:
    prompt = f"{_folders_text()}\n\nThe user's request:\n\"\"\"{sentence}\"\"\""
    last_error = None
    call_ids = []
    for attempt in range(2):
        p = prompt if not last_error else f"{prompt}\n\nYour previous answer had a problem: {last_error}\nReply with corrected JSON only."
        call = await activity.run_ai_call(prompt=p, system_prompt=SPEC, model=None, temperature=0.2, source="drafting")
        call_ids.append(call["id"])
        if call["status"] != "success":
            raise DraftFailed(call["plain_error"])
        try:
            data = _parse(call["response"] or "")
            if "cannot" in data:
                raise DraftFailed(str(data["cannot"])[:400])
            body = recipes.AutomationIn(**{**data, "status": "draft"})
            recipe = json.loads(body.recipe.model_dump_json())
            recipes.validate_access(recipe)
            return {"draft": {"name": body.name, "description": body.description or "", "status": "draft", "recipe": recipe},
                    "ai_call_ids": call_ids}
        except DraftFailed:
            raise
        except recipes.InvalidRecipe as e:
            last_error = str(e)
        except (ValueError, ValidationError, TypeError) as e:
            last_error = str(e)[:600]
    raise DraftFailed("The AI couldn't turn that into a working recipe. Try describing it a bit differently, "
                      "or build it step by step yourself.")
