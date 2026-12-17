#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared Gemini Engine for Pravaah
- Rotates across multiple GEMINI_API_KEYS (comma/newline separated)
- Uses current Gemini 3.8 / 4.0 / 3.5-Flash-Lite model lineup with auto-discovery
- Supports live Google Search grounding (use_search=True) and clean JSON extraction
"""
import os
import re
import json
import time
from datetime import datetime, timezone
import requests

SCHEME = "https:" + "//"
GEMINI_BASE_URL = SCHEME + "generativelanguage.googleapis.com/v1beta"

DEFAULT_MODELS = [
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-4-hydrogen",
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
    def __init__(self, api_keys=None, models=None, max_attempts=10):
        self.api_keys = api_keys if api_keys is not None else env_list("GEMINI_API_KEYS")
        if not self.api_keys and os.getenv("GEMINI_API_KEY"):
            self.api_keys = [os.getenv("GEMINI_API_KEY").strip()]
        self.models = models if models is not None else env_list("GEMINI_MODELS", DEFAULT_MODELS)
        self.max_attempts = max_attempts
        self.locked_combo = None
        self.failed_combos = set()
        self.dead_models = set()
        self._discovered = False

    def log(self, msg):
        print(redact(msg, self.api_keys), flush=True)

    def discover_models(self):
        if self._discovered or not self.api_keys:
            return
        self._discovered = True
        try:
            available = set()
            token = None
            for _ in range(5):
                params = {"pageSize": 200}
                if token:
                    params["pageToken"] = token
                r = requests.get(
                    f"{GEMINI_BASE_URL}/models",
                    params=params,
                    headers={"x-goog-api-key": self.api_keys[0]},
                    timeout=20,
                )
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                data = r.json()
                for m in data.get("models", []):
                    if "generateContent" in (m.get("supportedGenerationMethods") or []):
                        available.add(str(m.get("name", "")).replace("models/", ""))
                token = data.get("nextPageToken")
                if not token:
                    break
            filtered = [m for m in self.models if m in available]
            if not filtered:
                # Auto-discover newest stable flash / flash-lite models from API
                stable = []
                for name in available:
                    mm = re.match(r"^gemini-(\d+(?:\.\d+)?)-flash(-lite)?$", name)
                    if mm:
                        stable.append((float(mm.group(1)), 1 if mm.group(2) else 0, name))
                stable.sort(key=lambda x: (-x[0], x[1]))
                filtered = [x[2] for x in stable[:4]]
            if filtered:
                self.models = filtered
            self.log(f"[Gemini] Active models: {', '.join(self.models)}")
        except Exception as e:
            self.log(f"[Gemini] Model discovery skipped ({redact(e, self.api_keys)[:90]})")

    def _send(self, model, key, prompt, json_mode=True, use_search=False, temperature=0.7, timeout=140):
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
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

    def generate_json(self, prompt, use_search=False, temperature=0.7, timeout=140):
        if not self.api_keys:
            raise RuntimeError("No GEMINI_API_KEYS configured in environment.")
        self.discover_models()

        keys = rotated(self.api_keys)
        models = [m for m in self.models if m not in self.dead_models]
        if not models:
            raise RuntimeError("No usable Gemini models available.")

        candidates = []
        if self.locked_combo and self.locked_combo not in self.failed_combos and self.locked_combo[0] not in self.dead_models:
            candidates.append(self.locked_combo)
        for m in models:
            for k in keys:
                pair = (m, k)
                if pair not in candidates and pair not in self.failed_combos:
                    candidates.append(pair)

        attempts = 0
        last_err = "no candidates"

        for model, key in candidates:
            if model in self.dead_models or (model, key) in self.failed_combos:
                continue
            if attempts >= self.max_attempts:
                break
            attempts += 1
            key_idx = self.api_keys.index(key) + 1 if key in self.api_keys else 0
            try:
                raw = self._send(
                    model,
                    key,
                    prompt,
                    json_mode=True,
                    use_search=use_search,
                    temperature=temperature,
                    timeout=timeout,
                )
                parsed = self._extract_json(self._extract_text(raw))
                self.locked_combo = (model, key)
                self.log(f"[Gemini] Success via {model} (key#{key_idx})")
                return parsed
            except GeminiHTTPError as e:
                last_err = f"{model} (key#{key_idx}): HTTP {e.status}"
                if e.status == 429:
                    self.failed_combos.add((model, key))
                    self.log(f"[Gemini] 429 rate limit on {model} (key#{key_idx}); failing over...")
                    time.sleep(1.0)
                elif e.status in (401, 403):
                    for m_all in models:
                        self.failed_combos.add((m_all, key))
                    self.log(f"[Gemini] key#{key_idx} unauthorized ({e.status}); skipping key")
                elif e.status == 404 or (e.status == 400 and "not found" in e.body.lower()):
                    self.dead_models.add(model)
                    self.log(f"[Gemini] Model {model} unavailable; skipping model")
                elif e.status == 400 and attempts < self.max_attempts:
                    attempts += 1
                    try:
                        # Fallback without responseMimeType (required if model/tool combo dislikes strict json mode)
                        raw = self._send(
                            model,
                            key,
                            prompt,
                            json_mode=False,
                            use_search=use_search,
                            temperature=temperature,
                            timeout=timeout,
                        )
                        parsed = self._extract_json(self._extract_text(raw))
                        self.locked_combo = (model, key)
                        self.log(f"[Gemini] Success via {model} (key#{key_idx}, plain+search mode)")
                        return parsed
                    except Exception as e2:
                        self.failed_combos.add((model, key))
                        last_err = f"{model} (key#{key_idx}): {e2}"
                else:
                    self.failed_combos.add((model, key))
                    time.sleep(1.0)
            except Exception as e:
                self.failed_combos.add((model, key))
                last_err = f"{model} (key#{key_idx}): {e}"
                self.log(f"[Gemini] {last_err}")

        raise RuntimeError(f"Gemini failed after {attempts} attempt(s): {last_err}")