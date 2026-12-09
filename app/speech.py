"""Indian-language speech for the call console, through Sarvam AI's REST APIs.

Speech-to-text: Saaras (POST /speech-to-text), auto-detecting the language, in
"codemix" mode so English words such as brand names and pack sizes come back in
Latin script and Indic words in their own script. Brand and product names are
sent as key terms to improve recognition.

Text-to-speech: Bulbul (POST /text-to-speech), one consistent female voice
across languages.

Docs: https://docs.sarvam.ai (API reference: speech-to-text/transcribe and
text-to-speech/convert). Limits: 30 s of audio per STT request, 2,500
characters per TTS request.
"""
from __future__ import annotations

import base64
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

API = "https://api.sarvam.ai"

# Our locale codes -> Sarvam's (Sarvam spells Odia "od-IN").
_SARVAM_CODE = {"or-IN": "od-IN"}
TTS_LANGUAGES = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}
STT_LANGUAGES = TTS_LANGUAGES | {"as-IN", "ur-IN", "ne-IN", "kok-IN", "ks-IN", "sd-IN", "sa-IN", "sat-IN", "mni-IN",
                                 "brx-IN", "mai-IN", "doi-IN"}
_FROM_SARVAM = {"od-IN": "or-IN"}
MAX_TTS_CHARS = 2500


class SpeechError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def sarvam_code(locale: str | None) -> str | None:
    if not locale:
        return None
    return _SARVAM_CODE.get(locale, locale)


def tts_supported(locale: str | None) -> bool:
    return sarvam_code(locale) in TTS_LANGUAGES


@dataclass
class SarvamSpeech:
    api_key: str
    stt_model: str = "saaras:v4"
    stt_mode: str = "codemix"
    tts_model: str = "bulbul:v3"
    speaker: str = "priya"
    pace: float = 1.0
    keyterms: list[str] = field(default_factory=list)
    timeout_s: float = 30.0

    def _headers(self) -> dict[str, str]:
        return {"api-subscription-key": self.api_key}

    def _post(self, path: str, **kwargs: Any) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(3):  # retry 429 / 503 with backoff, as the docs advise
            try:
                r = httpx.post(f"{API}{path}", headers=self._headers(), timeout=self.timeout_s, **kwargs)
            except httpx.HTTPError as e:
                last = SpeechError(f"Could not reach Sarvam: {e}", 502)
            else:
                if r.status_code == 200:
                    return r.json()
                msg = _error_message(r)
                if r.status_code == 402:
                    raise SpeechError("Sarvam credits are used up (402). Top up at dashboard.sarvam.ai.", 402)
                if r.status_code in (401, 403):
                    raise SpeechError(f"Sarvam rejected the API key ({r.status_code}): {msg}", 401)
                if r.status_code not in (429, 500, 503):
                    raise SpeechError(f"Sarvam error {r.status_code}: {msg}", 502)
                last = SpeechError(f"Sarvam error {r.status_code}: {msg}", 503)
            time.sleep(0.5 * (2 ** attempt))
        assert last is not None
        raise last

    def transcribe(self, audio: bytes, content_type: str = "audio/webm", language: str | None = None) -> dict[str, Any]:
        """Speech -> text. language None or 'unknown' auto-detects."""
        if not audio:
            raise SpeechError("Empty audio.", 400)
        ext = _extension(content_type)
        code = sarvam_code(language) if language and language != "unknown" else "unknown"
        if code not in STT_LANGUAGES and code != "unknown":
            code = "unknown"
        data: dict[str, Any] = {"model": self.stt_model, "mode": self.stt_mode, "language_code": code}
        if self.keyterms and self.stt_model == "saaras:v4":
            import json
            data["keyterms"] = json.dumps(self.keyterms[:50], ensure_ascii=False)
        body = self._post("/speech-to-text", data=data,
                          files={"file": (f"speech.{ext}", audio, content_type.split(";")[0] or "audio/webm")})
        lang = body.get("language_code")
        return {
            "transcript": (body.get("transcript") or "").strip(),
            "language_code": _FROM_SARVAM.get(lang, lang),
            "language_probability": body.get("language_probability"),
            "request_id": body.get("request_id"),
        }

    def synthesize(self, text: str, locale: str) -> bytes:
        """Text -> WAV bytes. Long text is split at sentence ends and the clips are joined."""
        code = sarvam_code(locale)
        if code not in TTS_LANGUAGES:
            raise SpeechError(f"Sarvam TTS does not support {locale}.", 400)
        chunks = _split(_clean_for_speech(text), MAX_TTS_CHARS)
        clips = []
        for chunk in chunks:
            body = self._post("/text-to-speech", json={
                "text": chunk, "language_code": code, "model": self.tts_model, "speaker": self.speaker,
                "pace": self.pace, "output_audio_codec": "wav",
            })
            audios = body.get("audios") or []
            if not audios:
                raise SpeechError("Sarvam returned no audio.", 502)
            clips.append(base64.b64decode(audios[0]))
        return clips[0] if len(clips) == 1 else _join_wav(clips)


def _error_message(r: httpx.Response) -> str:
    try:
        err = r.json().get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err)
        return str(err or r.text)[:300]
    except ValueError:
        return r.text[:300]


def _extension(content_type: str) -> str:
    ct = content_type.lower()
    for key, ext in (("webm", "webm"), ("ogg", "ogg"), ("wav", "wav"), ("mpeg", "mp3"), ("mp3", "mp3"),
                     ("mp4", "m4a"), ("m4a", "m4a"), ("aac", "aac"), ("flac", "flac")):
        if key in ct:
            return ext
    return "webm"


def _clean_for_speech(text: str) -> str:
    # Bulbul reads "₹5,160" correctly in Hindi and English (checked by a speech round trip);
    # only markdown asterisks and line breaks are removed.
    text = text.replace("*", "")
    return re.sub(r"\s+", " ", text).strip()


def _split(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?।])\s+", text):
        if len(cur) + len(sent) + 1 > limit and cur:
            parts.append(cur)
            cur = ""
        while len(sent) > limit:
            parts.append(sent[:limit])
            sent = sent[limit:]
        cur = f"{cur} {sent}".strip()
    if cur:
        parts.append(cur)
    return parts


def _join_wav(clips: list[bytes]) -> bytes:
    """Concatenate PCM WAV clips that share one format (as Sarvam returns them)."""
    import io
    import wave
    out = io.BytesIO()
    with wave.open(io.BytesIO(clips[0])) as first:
        params = first.getparams()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        for c in clips:
            with wave.open(io.BytesIO(c)) as r:
                w.writeframes(r.readframes(r.getnframes()))
    return out.getvalue()
