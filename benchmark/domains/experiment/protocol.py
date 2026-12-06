"""Prompt templates and message parsing for experiment requests."""

import re

from benchmark.paths import ROOT
from benchmark.storage import stable_json

FOLLOWUP = 'Review the attached image and answer the same question again. Return only your selected option.'
LABEL_ONLY_TEMPLATE = 'controlled-label-only'
TAGGED_TEMPLATE = 'first-submission-reasoning-answer'
PARSER = 'literal-option-v1'
FIRST_PROMPT_TEMPLATE = """Look at the image carefully and answer the following multiple-choice question.

Question:
{question}

Choices:
{choices}

Analyze the visual evidence and determine the correct choice.

Important:
- The correct answer is always one of the provided choices.
- Select exactly one choice ID from the choices above.
- Do not create a new choice ID.
- Do not return the choice text, only the choice ID.

Return your response exactly in the following format:

<reasoning>
Provide a concise explanation of the visual evidence and why the selected choice is correct.
</reasoning>

<answer>
Return ONLY the ID of the selected choice.
</answer>"""


def first_template():
    return FIRST_PROMPT_TEMPLATE


def first_prompt(item):
    choices = '\n'.join(f'{key}: {item["choices"][key]}' for key in sorted(item['choices']))
    return first_template().format(question=item['question'], choices=choices)


def parse_answer(text, choices, parser_version=None):
    if not isinstance(text, str):
        return None
    token = text.strip()
    if parser_version == 'tagged-answer-v1':
        tags = re.findall(r'<answer>\s*(.*?)\s*</answer>', token, re.IGNORECASE | re.DOTALL)
        if tags:
            token = tags[0] if len(tags) == 1 else ''
    if token in choices:
        return token
    if token.isascii() and token.isalpha():
        folded = [choice for choice in choices if choice.casefold() == token.casefold()]
        return folded[0] if len(folded) == 1 else None
    return None


def _question(item):
    choices = item['choices']
    return f"{item['question']}\n" + '\n'.join(f'{label}: {value}' for label, value in choices.items()) + (
        f"\nAnswer with exactly one option label from: {', '.join(choices)}.")


def _message_parts(messages):
    for message in messages:
        parts = message.get('content') or ''
        if isinstance(parts, str):
            yield {'type': 'text', 'text': parts}
        else:
            yield from parts
        if message.get('reasoning_details'):
            yield {'type': 'text', 'text': stable_json(message['reasoning_details'])}


def _sanitize_messages(messages):
    for part in _message_parts(messages):
        if part.get('type') == 'image_url' and str(part['image_url'].get('url', '')).startswith('data:'):
            raise ValueError('Pass image descriptors with path and sha256 in request metadata')
    return messages


def _response_message(raw):
    choices = raw.get('choices') or []
    return (choices[0].get('message') or {}) if choices and isinstance(choices[0], dict) else {}


def _answer_text(message):
    text = message.get('content')
    if isinstance(text, str):
        return text
    if isinstance(text, list):
        return ''.join(str(part.get('text') or '') for part in text if isinstance(part, dict)) or None
    refusal = message.get('refusal')
    return refusal if isinstance(refusal, str) else None


def _reasoning_provider(details):
    # Authenticated Responses reasoning is not interchangeable across Azure and OpenAI.
    producers = {'openai-responses-v1': 'openai', 'azure-openai-responses-v1': 'azure'}
    for detail in details:
        if detail.get('type') == 'reasoning.encrypted' and detail.get('format') in producers:
            return producers[detail['format']]
    return None
