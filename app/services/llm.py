"""One place for every OpenAI call (chat, structured output, embeddings, Whisper).

Other modules call `get_llm()` and never create OpenAI clients themselves.
Tests replace `get_llm()` with a fake, so no real API calls happen in tests.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

import openai
from openai import AsyncOpenAI, OpenAI
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ExternalServiceError

logger = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)
Message = dict[str, str]

EMBED_BATCH_SIZE = 100


def _translate_error(exc: Exception) -> AppError:
    """Turn OpenAI errors into our API errors with clear messages."""
    if isinstance(exc, openai.RateLimitError):
        return ExternalServiceError(
            "OpenAI rate limit reached. Please try again shortly.",
            "RATE_LIMITED",
            429,
        )

    if isinstance(exc, openai.AuthenticationError):
        return ExternalServiceError(
            "OpenAI rejected the API key. Check OPENAI_API_KEY.",
            "OPENAI_AUTH_ERROR",
            502,
        )

    return ExternalServiceError(
        f"OpenAI request failed: {exc}",
        "OPENAI_ERROR",
        502,
    )


class LLMClient:
    """Thin wrapper around the OpenAI SDK (sync for the worker, async for the API)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._sync: OpenAI | None = None
        self._async: AsyncOpenAI | None = None

    # ---- clients are created on first use so the app starts without a key ---
    def _api_key(self) -> str:
        if not self.settings.openai_api_key:
            raise AppError(
                "OPENAI_API_KEY is not set in .env",
                "CONFIG_ERROR",
                500,
            )

        return self.settings.openai_api_key.get_secret_value()

    @property
    def sync_client(self) -> OpenAI:
        if self._sync is None:
            self._sync = OpenAI(
                api_key=self._api_key(),
                timeout=self.settings.openai_timeout_seconds,
                max_retries=self.settings.openai_max_retries,
            )

        return self._sync

    @property
    def async_client(self) -> AsyncOpenAI:
        if self._async is None:
            self._async = AsyncOpenAI(
                api_key=self._api_key(),
                timeout=self.settings.openai_timeout_seconds,
                max_retries=self.settings.openai_max_retries,
            )

        return self._async

    # ---------------- chat (plain text) ---------------
    def chat(
        self,
        messages: list[Message],
        model: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        try:
            response = self.sync_client.chat.completions.create(
                model=model or self.settings.llm_model,
                messages=messages,
                temperature=temperature,
            )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        return response.choices[0].message.content or ""

    async def achat(
        self,
        messages: list[Message],
        model: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        try:
            response = await self.async_client.chat.completions.create(
                model=model or self.settings.llm_model,
                messages=messages,
                temperature=temperature,
            )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        return response.choices[0].message.content or ""

    # ---------------- chat (structured JSON validated by Pydantic) ---------------
    def structured(
        self,
        messages: list[Message],
        schema: type[SchemaT],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> SchemaT:
        try:
            completion = self.sync_client.beta.chat.completions.parse(
                model=model or self.settings.llm_model,
                messages=messages,
                response_format=schema,
                temperature=temperature,
            )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        parsed = completion.choices[0].message.parsed

        if parsed is None:
            raise ExternalServiceError(
                "The model did not return valid structured output.",
                "BAD_LLM_OUTPUT",
            )

        return parsed

    async def astructured(
        self,
        messages: list[Message],
        schema: type[SchemaT],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> SchemaT:
        try:
            completion = await self.async_client.beta.chat.completions.parse(
                model=model or self.settings.llm_model,
                messages=messages,
                response_format=schema,
                temperature=temperature,
            )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        parsed = completion.choices[0].message.parsed

        if parsed is None:
            raise ExternalServiceError(
                "The model did not return valid structured output.",
                "BAD_LLM_OUTPUT",
            )

        return parsed

    # ---------------- embeddings ---------------
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed many texts, 100 per API call."""
        vectors: list[list[float]] = []

        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start:start + EMBED_BATCH_SIZE]

            try:
                response = self.sync_client.embeddings.create(
                    model=self.settings.embedding_model,
                    input=batch,
                )
            except openai.OpenAIError as exc:
                raise _translate_error(exc) from exc

            vectors.extend(item.embedding for item in response.data)

        return vectors

    async def aembed_query(self, text: str) -> list[float]:
        try:
            response = await self.async_client.embeddings.create(
                model=self.settings.embedding_model,
                input=[text],
            )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        return response.data[0].embedding

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]

    # ---------------- Whisper ---------------
    def transcribe(self, audio_file: Path) -> list[dict]:
        """Return segments [{start, end, text}] for one audio file under 25 MB."""
        try:
            with audio_file.open("rb") as handle:
                result = self.sync_client.audio.transcriptions.create(
                    model=self.settings.transcription_model,
                    file=handle,
                    response_format="verbose_json",
                )
        except openai.OpenAIError as exc:
            raise _translate_error(exc) from exc

        segments = getattr(result, "segments", None) or []

        return [
            {
                "start": float(s.start),
                "end": float(s.end),
                "text": s.text.strip(),
            }
            for s in segments
        ]


@lru_cache
def get_llm() -> LLMClient:
    return LLMClient(get_settings())