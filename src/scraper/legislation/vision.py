"""Transcription of a PDF by a vision model.

`VisionTranscriber` is a `model.legislation.pdf.transcript.Transcriber`: it takes the bytes of a
PDF and returns the transcript of each page, in the form `TRANSCRIPTION_PROMPT` asks for. It
renders the pages to images and sends each one to a model deployment on Azure AI Foundry, through
the Responses API.

A page is one request, whatever the length of the document. That keeps a request small and lets a
failed page be retried alone, and a long document costs time and not memory: pages are rendered
as they are wanted, and a document has no more than `2 * workers` pages rendered and waiting at
once. There is no limit to the number of pages. If a page fails after its retries, the whole
transcription fails and the other pages stop, because a transcript with a page missing would put
the next page's text into the wrong provision. A `PageCache` keeps the pages that were done, so
that a second attempt pays only for the rest.

A model's response can be cut short: by the deployment's content filter, which reads the text the
model writes and not the page, or by the limit on its output. It can also break off into characters
of an East Asian script. A page that way is sent again to a
second model (`VisionSettings.fallback_model`) on the same resource, through the Anthropic API,
with the same prompt. Its pages are kept in the cache under the second model's own key, and a
transcript says which pages it made (`VisionTranscriber.describe`).

A page that both models refuse can be transcribed by hand and given in `supplied_pages.toml`, by the
hash of its PDF and its number. A supplied page is used in place of the models, for that PDF only,
and the transcript names it as supplied.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import io
import logging
import os
import re
import random
import threading
import time
import tomllib
from collections import deque
from pathlib import Path
from urllib.parse import urlparse
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Literal, Protocol, Self

import anthropic
import httpx
import pypdfium2 as pdfium
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from model.legislation.pdf.transcript import TRANSCRIPTION_PROMPT
from utils.blobs import RawStore

logger = logging.getLogger(__name__)

# pdfium keeps global state, so two threads that use it at once can crash the process, even on
# different documents. Every use of pdfium in the scraper holds this lock, and only for the call:
# opening a document, reading its length, rendering a page and closing it.
PDFIUM_LOCK = threading.Lock()

_RETRY_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})
_MAX_RETRY_AFTER = 60.0  # seconds; a longer `Retry-After` is clamped to this
_JITTER = 0.25  # the retry delay grows by up to this fraction, at random
_POINTS_PER_INCH = 72
# Characters of East Asian scripts, punctuation and full-width forms, which a UK page never prints,
# but which the model can append to a page it loses track of (`】【。`). The ditto mark `〃` is
# left out of the class, as tables print it.
_GARBLED = re.compile(r"[\u3000-\u3002\u3004-\u303f\u3040-\u9fff\uac00-\ud7af\uff00-\uffef]")
# The model's account of the request, which it can write into a page in place of the page's text
# (`The user asked for an exact transcription of the page ...`).
_DESCRIBED = re.compile(
    r"The user (?:asked|requests?|wants)\b[^.\n]{0,60}\btranscri|\bAssistant response already provided"
    r"|(?m:^The image shows\b)"
)
_SUPPLIED_PAGES = Path(__file__).with_name("supplied_pages.toml")


class TranscriptionError(Exception):
    """A PDF that could not be transcribed.

    The PDF cannot be read or rendered, or a page failed after its retries.
    """


class _Stopped(TranscriptionError):
    """A page that gave up because another page of the document had failed."""


class _CutShort(TranscriptionError):
    """A page whose response the model did not finish.

    The content filter or the output limit stopped it, or it holds characters of a script that the
    page does not print (`_GARBLED`), which the model writes when it loses track of a page.
    """


class PageCache(Protocol):
    """A place to keep the transcript of a page, so that a repeat attempt does not pay for it.

    The key is made from the page image and the identity of the model, the effort and the
    prompt, so a hit is always the transcript that a new request would give, to within the
    model's variation, and a change to any of them is a miss. An implementation must be safe to
    use from several threads.
    """

    def get(self, key: str) -> str | None:
        """Returns the text kept under the key, or None if there is none."""
        ...

    def put(self, key: str, text: str) -> None:
        """Keeps the text under the key."""
        ...


class StorePageCache:
    """A page cache in a raw store, which can be a directory or a blob container.

    Pages are never deleted by the scraper. In a blob container, a lifecycle rule on the cache's
    prefix expires them.

    Args:
        store: The store. Pages are kept under their keys with `RawStore.put_named`, so a store of
            their own (a namespace of a shared one) keeps them apart from content-addressed files.
    """

    def __init__(self, store: RawStore) -> None:
        self._store = store

    def get(self, key: str) -> str | None:
        """Returns the text kept under the key, or None if there is none."""
        try:
            return self._store.get(key).decode("utf-8")
        except KeyError:
            return None

    def put(self, key: str, text: str) -> None:
        """Keeps the text under the key."""
        self._store.put_named(key, text.encode("utf-8"))


class VisionSettings(BaseModel):
    """Settings of the vision model that transcribes PDFs."""

    model_config = ConfigDict(frozen=True)

    endpoint: str  # the resource's base URL, `https://<resource>.cognitiveservices.azure.com`
    api_key: SecretStr
    deployment: str = "gpt-6-luna"  # the name of the deployment, which is what the API takes
    api_version: str = "2025-04-01-preview"
    effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "low"  # reasoning effort
    dpi: int = Field(default=200, ge=72)  # the resolution that a page is rendered at...
    max_edge_pixels: int = Field(default=2400, ge=500)  # ...unless that makes a side longer
    workers: int = Field(default=8, ge=1)  # requests in flight at once, across all documents
    max_output_tokens: int = Field(default=16000, ge=1000)  # reasoning and transcript together
    # The model that a page is sent to when the first model's response is cut short, a deployment on
    # the same resource that takes Anthropic Messages requests. An empty name sends no page again.
    fallback_model: str = "claude-haiku-5-5"
    max_attempts: int = Field(default=5, ge=1)  # requests for a page, counting the first
    backoff_seconds: float = 2.0  # the first retry delay; later ones double it
    timeout_seconds: float = 300.0

    @classmethod
    def from_env(cls) -> VisionSettings:
        """Reads the settings from environment variables.

        The endpoint and key are those of the embeddings, `AZURE_OPENAI_ENDPOINT` and
        `AZURE_OPENAI_API_KEY`, when the deployment is on the same resource. If the model is on
        another, `AZURE_OPENAI_PDF_ENDPOINT` and `AZURE_OPENAI_PDF_API_KEY` take their place. Any
        other field can be set with `LEX_VISION_` and its name in capitals, such as
        `LEX_VISION_EFFORT`.

        Returns:
            The settings, with defaults for the variables that are not set.

        Raises:
            ValueError: If the endpoint or the key is missing, or a value is invalid.
        """
        fields: dict[str, str] = {
            name: os.environ[f"LEX_VISION_{name.upper()}"]
            for name in cls.model_fields
            if f"LEX_VISION_{name.upper()}" in os.environ
        }
        for name, variables in (
            ("endpoint", ("AZURE_OPENAI_PDF_ENDPOINT", "AZURE_OPENAI_ENDPOINT")),
            ("api_key", ("AZURE_OPENAI_PDF_API_KEY", "AZURE_OPENAI_API_KEY")),
        ):
            variable = next((v for v in variables if v in os.environ), None)
            if variable is None:
                raise ValueError(f"missing environment variable: {variables[-1]}")
            fields[name] = os.environ[variable]
        return cls.model_validate(fields)


class VisionTranscriber:
    """Transcribes the pages of a PDF with a vision model. Safe to share between threads.

    `Settings.workers` bounds the requests in flight across every call on one instance, so
    threads that transcribe different documents share the model's rate limit.

    It can be used as a context manager, which closes its connections.

    Args:
        settings: The endpoint, model and limits.
        cache: Where to keep the transcript of each page. Without one, nothing is kept.
        client: An HTTP client to use instead of making one, for tests.
    """

    def __init__(
        self,
        settings: VisionSettings,
        *,
        cache: PageCache | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._client = client or httpx.Client(
            timeout=settings.timeout_seconds,
            limits=httpx.Limits(max_connections=settings.workers),
        )
        self._url = f"{settings.endpoint.rstrip('/')}/openai/responses"
        self._fallback = (
            anthropic.AnthropicFoundry(
                api_key=settings.api_key.get_secret_value(),
                resource=(urlparse(settings.endpoint).hostname or "").split(".")[0],
                max_retries=settings.max_attempts - 1,
                timeout=settings.timeout_seconds,
            )
            if settings.fallback_model
            else None
        )
        # Bounds the requests in flight across every document that this instance is transcribing.
        self._slots = threading.BoundedSemaphore(settings.workers)

    @functools.cached_property
    def identity(self) -> str:
        """Names the model, the effort and the prompt, for `Source.transcriber`.

        The prompt is identified by a hash, so that a change to it makes a different identity
        and cannot be forgotten.
        """
        prompt = hashlib.sha256(TRANSCRIPTION_PROMPT.encode()).hexdigest()[:8]
        return f"{self._settings.deployment}/effort={self._settings.effort}/prompt={prompt}"

    def __enter__(self) -> Self:
        """Returns the transcriber, to be closed on leaving the `with` block."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Closes the transcriber."""
        self.close()

    @functools.cached_property
    def fallback_identity(self) -> str | None:
        """Names the fallback model and the prompt, or None if there is no fallback model."""
        if not self._settings.fallback_model:
            return None
        prompt = hashlib.sha256(TRANSCRIPTION_PROMPT.encode()).hexdigest()[:8]
        return f"{self._settings.fallback_model}/prompt={prompt}"

    def describe(self, fallback_pages: list[int], supplied_pages: list[int]) -> str:
        """Names what made a transcript, for `Source.transcriber`.

        Args:
            fallback_pages: The pages (from 1) that the fallback model made.
            supplied_pages: The pages (from 1) that were transcribed by hand.

        Returns:
            `identity`, followed by the pages that the fallback model made and the model, and by
            the pages that were supplied, if there are any of either.
        """
        out = self.identity
        if fallback_pages:
            out += f"; pages {', '.join(map(str, fallback_pages))}: {self.fallback_identity}"
        if supplied_pages:
            out += f"; pages {', '.join(map(str, supplied_pages))}: supplied"
        return out

    def close(self) -> None:
        """Closes the connections."""
        self._client.close()
        if self._fallback is not None:
            self._fallback.close()

    def __call__(self, pdf: bytes) -> list[str]:
        """Transcribes every page of a PDF; see `transcribe`."""
        return self.transcribe(pdf)[0]

    def transcribe(self, pdf: bytes) -> tuple[list[str], str]:
        """Transcribes every page of a PDF.

        Args:
            pdf: The bytes of the PDF.

        Returns:
            The transcript of each page, in order, and what made it (`describe`). A page with no
            text, such as a blank one, gives an empty string.

        Raises:
            TranscriptionError: If the PDF cannot be read or rendered, or a page failed after its
                retries.
        """
        try:
            with PDFIUM_LOCK:
                document = pdfium.PdfDocument(pdf)
                count = len(document)
        except pdfium.PdfiumError as error:
            raise TranscriptionError(f"cannot read the PDF: {error}") from error
        try:
            started = time.monotonic()
            run = _Run(_supplied_pages().get(hashlib.sha256(pdf).hexdigest(), {}))
            pages = self._transcribe(document, count, run)
            logger.info(
                "transcribed %d pages in %.0fs (%d input and %d output tokens, %d pages cached)",
                count,
                time.monotonic() - started,
                run.input_tokens,
                run.output_tokens,
                run.cached,
            )
            if run.fallback_pages:
                logger.info(
                    "fallback model %s: %d pages (%d input and %d output tokens)",
                    self._settings.fallback_model,
                    len(run.fallback_pages),
                    run.fallback_input_tokens,
                    run.fallback_output_tokens,
                )
            if run.supplied_pages:
                logger.info("supplied pages: %s", ", ".join(map(str, sorted(run.supplied_pages))))
            return pages, self.describe(sorted(run.fallback_pages), sorted(run.supplied_pages))
        finally:
            with PDFIUM_LOCK:
                document.close()

    def _transcribe(self, document: pdfium.PdfDocument, count: int, run: _Run) -> list[str]:
        """Sends the pages through a bounded window of requests, and returns the transcripts."""
        window = 2 * self._settings.workers
        pending: deque[Future[str]] = deque()
        out: list[str] = []
        with ThreadPoolExecutor(self._settings.workers) as pool:
            try:
                for number, image in enumerate(self._render(document, count), 1):
                    pending.append(pool.submit(self._transcribe_page, image, number, run))
                    if len(pending) >= window:
                        out.append(pending.popleft().result())
                        self._progress(len(out), count)
                while pending:
                    out.append(pending.popleft().result())
                    self._progress(len(out), count)
            except BaseException as error:
                run.stop.set()  # pages already running give up at their next attempt
                for future in pending:
                    future.cancel()
                if run.error is not None and error is not run.error:
                    raise run.error from error  # the page that failed, not one that was stopped
                raise
        return out

    @staticmethod
    def _progress(done: int, count: int) -> None:
        """Logs how far a long document has got, every 100 pages."""
        if done % 100 == 0 and done < count:
            logger.info("%d of %d pages transcribed", done, count)

    def _render(self, document: pdfium.PdfDocument, count: int) -> Iterator[bytes]:
        """Renders the pages one at a time, as greyscale PNG images.

        Each page is rendered with `PDFIUM_LOCK` held; encoding the image is not.
        """
        settings = self._settings
        for index in range(count):
            with PDFIUM_LOCK:
                page = document[index]
                try:
                    width, height = page.get_size()
                    scale = min(
                        settings.dpi / _POINTS_PER_INCH,
                        settings.max_edge_pixels / max(width, height),
                    )
                    image = page.render(scale=scale).to_pil().convert("L")
                except pdfium.PdfiumError as error:
                    raise TranscriptionError(f"cannot render page {index + 1}: {error}") from error
                finally:
                    page.close()
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            yield buffer.getvalue()

    def _transcribe_page(self, png: bytes, number: int, run: _Run) -> str:
        """Gets the transcript of one page image, as supplied, or from the cache or the model.

        A failure stops the other pages of the document.
        """
        supplied = run.supplied.get(number)
        if supplied is not None:
            run.add_supplied(number)
            return supplied
        key = hashlib.sha256(self.identity.encode() + b"\0" + png).hexdigest()
        cached = self._cached(key)
        if cached is not None:
            run.add({}, cached=True)
            return cached
        fallback_key = None
        if self.fallback_identity is not None:
            fallback_key = hashlib.sha256(self.fallback_identity.encode() + b"\0" + png).hexdigest()
            cached = self._cached(fallback_key)
            if cached is not None:
                run.add({}, cached=True)
                run.add_fallback(number, {})
                return cached
        try:
            try:
                text = self._ask(png, number, run)
            except _CutShort as cut:
                if fallback_key is None:
                    raise
                text = self._ask_fallback(png, number, run, cut)
                self._keep(fallback_key, text)
                return text
        except _Stopped:
            raise
        except TranscriptionError as error:
            run.fail(error)
            raise
        self._keep(key, text)
        return text

    def _cached(self, key: str) -> str | None:
        """Reads a page from the cache. A cache that fails is a miss, not an error."""
        if self._cache is None:
            return None
        try:
            text = self._cache.get(key)
        except Exception as error:  # a cache is only a saving, whatever its backend raises
            logger.warning("page cache read failed (%s)", error)
            return None
        return None if text is not None and _DESCRIBED.search(text) else text

    def _keep(self, key: str, text: str) -> None:
        """Writes a page to the cache. A cache that fails loses only the saving."""
        if self._cache is None:
            return
        try:
            self._cache.put(key, text)
        except Exception as error:
            logger.warning("page cache write failed (%s)", error)

    def _ask(self, png: bytes, number: int, run: _Run) -> str:
        """Sends one page image to the model and reads the transcript from the response."""
        settings = self._settings
        data_url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        body = {
            "model": settings.deployment,
            "reasoning": {"effort": settings.effort},
            "max_output_tokens": settings.max_output_tokens,
            "store": False,
            "input": [
                {
                    "role": "user",
                    "content": [
                        # The prompt comes first, so that the same prefix is cached across pages.
                        {"type": "input_text", "text": TRANSCRIPTION_PROMPT},
                        {"type": "input_image", "image_url": data_url, "detail": "high"},
                    ],
                }
            ],
        }
        payload = self._post(body, number, run)
        run.add(payload.get("usage") or {})
        if payload.get("status") == "incomplete":
            reason = (payload.get("incomplete_details") or {}).get("reason", "unknown")
            raise _CutShort(f"page {number}: the response was cut short ({reason})")
        text = _output_text(payload).strip()
        if _GARBLED.search(text):
            raise _CutShort(f"page {number}: the response holds characters of another script")
        if _DESCRIBED.search(text):
            raise _CutShort(f"page {number}: the response describes the request")
        return text

    def _ask_fallback(self, png: bytes, number: int, run: _Run, cut: _CutShort) -> str:
        """Sends a page to the fallback model, after the first model's response was cut short."""
        settings = self._settings
        assert self._fallback is not None
        if run.stop.is_set():
            raise _Stopped(f"page {number}: stopped, as another page failed")
        try:
            with self._slots:
                response = self._fallback.messages.create(
                    model=settings.fallback_model,
                    max_tokens=settings.max_output_tokens,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": TRANSCRIPTION_PROMPT},
                                {
                                    "type": "image",
                                    "source": {
                                        "type": "base64",
                                        "media_type": "image/png",
                                        "data": base64.b64encode(png).decode("ascii"),
                                    },
                                },
                            ],
                        }
                    ],
                )
        except anthropic.APIError as error:
            raise TranscriptionError(
                f"{cut}; the fallback model failed too: {type(error).__name__}: {error}"
            ) from error
        run.add_fallback(
            number,
            {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
        )
        if response.stop_reason != "end_turn":
            raise TranscriptionError(
                f"{cut}; the fallback model's response was cut short too ({response.stop_reason})"
            )
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if _DESCRIBED.search(text):
            raise TranscriptionError(f"{cut}; the fallback model described the request too")
        return text

    def _post(self, body: dict[str, Any], number: int, run: _Run) -> dict[str, Any]:
        """Posts a request, retrying rate limits, server errors and network errors."""
        settings = self._settings
        headers = {"api-key": settings.api_key.get_secret_value()}
        params = {"api-version": settings.api_version}
        for attempt in range(1, settings.max_attempts + 1):
            if run.stop.is_set():
                raise _Stopped(f"page {number}: stopped, as another page failed")
            retry_after: float | None = None
            try:
                with self._slots:
                    response = self._client.post(
                        self._url, params=params, headers=headers, json=body
                    )
            except httpx.TransportError as error:
                problem = f"{type(error).__name__}: {error}"
            else:
                if response.status_code == httpx.codes.OK:
                    result: dict[str, Any] = response.json()
                    return result
                problem = f"HTTP {response.status_code}: {response.text[:300]}"
                if response.status_code not in _RETRY_STATUSES:
                    raise TranscriptionError(f"page {number}: {problem}")
                retry_after = _retry_after(response)
            if attempt == settings.max_attempts:
                raise TranscriptionError(f"page {number}: {problem} (after {attempt} attempts)")
            delay = (
                retry_after
                if retry_after is not None
                else settings.backoff_seconds * 2 ** (attempt - 1)
            )
            delay *= 1 + random.random() * _JITTER
            logger.warning(
                "page %d attempt %d failed (%s); retrying in %.1fs", number, attempt, problem, delay
            )
            run.stop.wait(delay)  # ends early if another page fails
        raise AssertionError("unreachable")  # the loop returns or raises on its last attempt


class _Run:
    """The state shared by the page requests of one document.

    It sums the tokens used across threads, and holds the flag that stops the other pages once
    one has failed, with the first failure.

    Args:
        supplied: The pages of the document that were transcribed by hand, by number (from 1).
    """

    def __init__(self, supplied: dict[int, str]) -> None:
        self.supplied = supplied
        self.supplied_pages: list[int] = []  # pages that were taken from `supplied`
        self.stop = threading.Event()
        self.error: TranscriptionError | None = None
        self._lock = threading.Lock()
        self.input_tokens = 0
        self.output_tokens = 0
        self.cached = 0  # pages that came from the cache
        self.fallback_pages: list[int] = []  # pages that the fallback model made
        self.fallback_input_tokens = 0
        self.fallback_output_tokens = 0

    def fail(self, error: TranscriptionError) -> None:
        """Records the first failure and stops the other pages."""
        with self._lock:
            if self.error is None:
                self.error = error
        self.stop.set()

    def add(self, usage: dict[str, Any], *, cached: bool = False) -> None:
        """Adds the `usage` of one response, or counts a page that came from the cache."""
        with self._lock:
            self.cached += cached
            self.input_tokens += usage.get("input_tokens", 0)
            self.output_tokens += usage.get("output_tokens", 0)

    def add_fallback(self, number: int, usage: dict[str, Any]) -> None:
        """Records that the fallback model made page `number`, and the `usage` it took."""
        with self._lock:
            self.fallback_pages.append(number)
            self.fallback_input_tokens += usage.get("input_tokens", 0)
            self.fallback_output_tokens += usage.get("output_tokens", 0)

    def add_supplied(self, number: int) -> None:
        """Records that page `number` was taken from the supplied pages."""
        with self._lock:
            self.supplied_pages.append(number)


@functools.cache
def _supplied_pages() -> dict[str, dict[int, str]]:
    """Reads `supplied_pages.toml`: the text of each page given there, by PDF hash and page number."""
    with _SUPPLIED_PAGES.open("rb") as file:
        entries = tomllib.load(file).get("page", [])
    out: dict[str, dict[int, str]] = {}
    for entry in entries:
        out.setdefault(entry["pdf"], {})[entry["page"]] = entry["text"].strip()
    return out


def _retry_after(response: httpx.Response) -> float | None:
    """Reads a `Retry-After` header in seconds, clamped; None if absent or not a number."""
    try:
        return min(float(response.headers["Retry-After"]), _MAX_RETRY_AFTER)
    except (KeyError, ValueError):
        return None


def _output_text(payload: dict[str, Any]) -> str:
    """Joins the text of the message items in a Responses API result, skipping reasoning."""
    return "".join(
        part.get("text", "")
        for item in payload.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    )
