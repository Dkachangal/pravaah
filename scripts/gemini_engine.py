#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared Gemini Engine for Pravaah (video_generator, insight_analyzer, channel_optimizer)
- Uses ONLY the 4 approved models in strict priority order:
    1. gemini-3.6-flash
    2. gemini-3.5-flash-lite
    3. gemini-3.1-flash-lite
    4. gemini-3-flash-preview
- Rotates across multiple GEMINI_API_KEYS (comma/newline separated)
- Retries each failing model at most 2 more times (3 tries max per model), then skips to the next
- Once a model succeeds, fixes/locks that model for the rest of the run
"""
import os
import re
import json
import time
from datetime import datetime, timezone
import requests

SCHEME = "https:" + "//"
GEMINI_BASE_URL = SCHEME + "generativelanguage.googleapis.com/v1beta"

ALLOWED_MODELS = [
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
]


def env_list(name, default=None):
    raw = os.getenv(name, "").replace("\n", ",")
    items = [k.strip().strip('"').strip("'") for k in raw.split(",") if k.strip()]
    return items if items else list(default or [])


def rotated(lst):
    if not lst:
        return []
    seed = int(datetime.now(timezone.utc).strftime("%Y%m%d%H"))
    k = seed % len(lst)
    return list(lst[k:]) + list(lst[:k])


def redact(text, secrets):
    s = str(text)
    for sec in secrets:
        if sec and len(sec) > 6:
            s = s.replace(sec, "***")
    return re.sub(r"(key=)[A-Za-z0-9_\-.]{8,}", r"\1***", s)


class GeminiHTTPError(RuntimeError):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:240]}")
        self.status = status
        self.body = body


class GeminiEngine:
    def __init__(self, api_keys=None, models=None, max_retries_per_model=2):
        self.api_keys = api_keys if api_keys is not None else env_list("GEMINI_API_KEYS")
        if not self.api_keys and os.getenv("GEMINI_API_KEY"):
            self.api_keys = [os.getenv("GEMINI_API_KEY").strip()]
        self.models = list(models) if models is not None else list(ALLOWED_MODELS)
        self.max_retries_per_model = max(0, int(max_retries_per_model))
        self.locked_model = None
        self.dead_models = set()
        self.dead_keys = set()
        self._key_cursor = 0

    def log(self, msg):
        print(redact(msg, self.api_keys), flush=True)

    def _send(self, model, key, prompt, json_mode=True, use_search=False, temperature=0.7, timeout=140, inline_images=None):
        parts = [{"text": prompt}]
        for mime_type, b64_data in (inline_images or []):
            if b64_data:
                parts.append({"inline_data": {"mime_type": mime_type or "image/jpeg", "data": b64_data}})
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": float(temperature)},
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        if use_search:
            payload["tools"] = [{"google_search": {}}]

        res = requests.post(
            f"{GEMINI_BASE_URL}/models/{model}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
            json=payload,
            timeout=timeout,
        )
        if res.status_code != 200:
            raise GeminiHTTPError(res.status_code, redact(res.text, self.api_keys))
        return res.json()

    @staticmethod
    def _extract_text(data):
        cands = data.get("candidates") or []
        if not cands:
            raise ValueError(f"No candidates returned: {str(data.get('promptFeedback'))[:120]}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text:
            raise ValueError(f"Empty model output (finishReason={cands[0].get('finishReason')})")
        return text

    @staticmethod
    def _extract_json(text):
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError:
            a, b = cleaned.find("{"), cleaned.rfind("}")
            if a == -1 or b <= a:
                raise ValueError("Model output did not contain a valid JSON object")
            obj = json.loads(cleaned[a : b + 1])
        if not isinstance(obj, dict):
            raise ValueError("Expected top-level JSON object")
        return obj

    def _run_with_fallback(self, prompt, json_mode=True, use_search=False, temperature=0.7, timeout=140, inline_images=None):
        if not self.api_keys:
            raise RuntimeError("No GEMINI_API_KEYS configured in environment.")

        live_keys = [k for k in rotated(self.api_keys) if k not in self.dead_keys]
        if not live_keys:
            raise RuntimeError("All configured Gemini API keys were rejected (401/403).")

        # Strict priority order; once a model works, keep it fixed first for the rest of the run
        if self.locked_model and self.locked_model not in self.dead_models:
            ordered_models = [self.locked_model] + [m for m in self.models if m != self.locked_model and m not in self.dead_models]
        else:
            ordered_models = [m for m in self.models if m not in self.dead_models]

        if not ordered_models:
            raise RuntimeError("No usable Gemini models remaining in ALLOWED_MODELS.")

        tries_per_model = 1 + self.max_retries_per_model  # 1 initial + 2 retries = 3 tries max
        total_tries = 0
        last_err = "no attempts made"

        for model in ordered_models:
            self.log(f"[Gemini] Trying model: {model} (up to {tries_per_model} tries)")
            for attempt in range(1, tries_per_model + 1):
                live_keys = [k for k in rotated(self.api_keys) if k not in self.dead_keys]
                if not live_keys:
                    raise RuntimeError(f"All Gemini API keys unauthorized; last: {last_err}")

                key = live_keys[self._key_cursor % len(live_keys)]
                self._key_cursor += 1
                key_idx = self.api_keys.index(key) + 1 if key in self.api_keys else 0
                total_tries += 1

                try:
                    raw = self._send(
                        model,
                        key,
                        prompt,
                        json_mode=json_mode,
                        use_search=use_search,
                        temperature=temperature,
                        timeout=timeout,
                        inline_images=inline_images,
                    )
                    text = self._extract_text(raw)
                    result = self._extract_json(text) if json_mode else text
                    self.locked_model = model
                    self.log(f"[Gemini] Success via {model} (locked for run, key#{key_idx}, try {attempt}/{tries_per_model})")
                    return result
                except GeminiHTTPError as e:
                    last_err = f"{model} (key#{key_idx}, try {attempt}/{tries_per_model}): HTTP {e.status}"
                    self.log(f"[Gemini] {last_err}")
                    if e.status in (401, 403):
                        self.dead_keys.add(key)
                        self.log(f"[Gemini] key#{key_idx} unauthorized ({e.status}); skipping key")
                        continue
                    if e.status == 404 or (e.status == 400 and "not found" in e.body.lower()):
                        self.dead_models.add(model)
                        self.log(f"[Gemini] Model {model} unavailable (404); skipping immediately.")
                        break
                    if e.status == 400 and json_mode:
                        # Plain-mode fallback if responseMimeType + search/vision conflicts on a model
                        try:
                            raw = self._send(
                                model,
                                key,
                                prompt,
                                json_mode=False,
                                use_search=use_search,
                                temperature=temperature,
                                timeout=timeout,
                                inline_images=inline_images,
                            )
                            parsed = self._extract_json(self._extract_text(raw))
                            self.locked_model = model
                            self.log(f"[Gemini] Success via {model} (locked for run, plain mode, key#{key_idx})")
                            return parsed
                        except Exception as e2:
                            last_err = f"{model} (key#{key_idx}, plain): {e2}"
                            self.log(f"[Gemini] {last_err}")
                    if attempt < tries_per_model:
                        time.sleep(2.5 if e.status in (429, 503) else 1.5)
                except Exception as e:
                    last_err = f"{model} (key#{key_idx}, try {attempt}/{tries_per_model}): {e}"
                    self.log(f"[Gemini] {last_err}")
                    if attempt < tries_per_model:
                        time.sleep(1.5)

            self.log(f"[Gemini] Model {model} failed after {tries_per_model} tries; moving to next model...")

        raise RuntimeError(f"Gemini failed across all {len(ordered_models)} models ({total_tries} total tries): {last_err}")

    def generate_json(self, prompt, use_search=False, temperature=0.7, timeout=140):
        return self._run_with_fallback(prompt, json_mode=True, use_search=use_search, temperature=temperature, timeout=timeout)

    def generate_text(self, prompt, use_search=False, temperature=0.7, timeout=140):
        return self._run_with_fallback(prompt, json_mode=False, use_search=use_search, temperature=temperature, timeout=timeout)

    def generate_vision_json(self, prompt, inline_images, temperature=0.3, timeout=90):
        return self._run_with_fallback(
            prompt,
            json_mode=True,
            use_search=False,
            temperature=temperature,
            timeout=timeout,
            inline_images=inline_images,
        )
