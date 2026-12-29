"""Lo scrittore remoto: catena dei modelli, riposi, errori. Nessuna richiesta esce davvero."""
import json
import logging

import pytest
import requests

from ai_router.core.errors import WriterError
from ai_router.providers.groq import GroqWriter, display_name, read_duration

MODELS = ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b")
MESSAGES = [{"role": "system", "content": "istruzioni"}, {"role": "user", "content": "richiesta"}]
KEY = "chiave-di-prova"


class Reply:
    def __init__(self, status=200, content=None, headers=None, finish="stop"):
        self.status_code = status
        self.headers = requests.structures.CaseInsensitiveDict(headers or {})
        self._body = {"choices": [{"finish_reason": finish, "message": {"content": content}}], "usage": {"total_tokens": 900}}

    def json(self):
        return self._body


def written(prompt="Scrivi un'email a Giulia.", corrected="Scrivi a Giulia"):
    return Reply(content=json.dumps({"corrected": corrected, "prompt": prompt}))


class Service:
    """Risponde per ogni modello con ciò che dice il test, e ricorda che cosa ha ricevuto."""

    def __init__(self, **replies):
        self.replies = replies
        self.calls = []
        self.now = 1_000.0

    def post(self, url, **options):
        self.calls.append({"url": url, **options})
        name = options["json"]["model"]
        family = "qwen" if "qwen" in name else "big" if "120b" in name else "small"
        reply = self.replies.get(family, self.replies.get("all"))
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    @property
    def asked(self):
        return [call["json"]["model"] for call in self.calls]

    def writer(self, key=KEY, models=MODELS):
        return GroqWriter(key, "https://api.example.test/v1", models, 10, post=self.post, clock=lambda: self.now)


def write(writer, accept=lambda draft: draft):
    return writer.write(MESSAGES, accept)


def test_the_request_is_complete_and_the_key_stays_in_the_header():
    service = Service(all=written())
    draft = write(service.writer())
    assert (draft.prompt, draft.author) == ("Scrivi un'email a Giulia.", "Qwen 3.8 27B")
    call = service.calls[0]
    assert call["url"] == "https://api.example.test/v1/chat/completions"
    assert call["headers"] == {"Authorization": f"Bearer {KEY}"} and KEY not in json.dumps(call["json"])
    assert call["allow_redirects"] is False and call["timeout"][1] == 10
    body = call["json"]
    assert body["messages"] == MESSAGES and body["reasoning_effort"] == "none"
    schema = body["response_format"]["json_schema"]
    assert schema["strict"] is True and schema["schema"]["additionalProperties"] is False


def test_each_family_has_its_own_settings():
    service = Service(qwen=Reply(503), big=written())
    write(service.writer())
    body = service.calls[1]["json"]
    assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False


def test_when_a_model_runs_out_the_next_one_writes_until_it_is_back():
    service = Service(qwen=[Reply(429, headers={"Retry-After": "120"}), written()], big=written())
    writer = service.writer()
    assert write(writer).author == "GPT-OSS 120B"
    assert write(writer).author == "GPT-OSS 120B"
    assert service.asked == [MODELS[0], MODELS[1], MODELS[1]]  # chi riposa non viene disturbato
    service.now += 121
    assert write(writer).author == "Qwen 3.8 27B"


def test_when_every_model_runs_out_nothing_leaves_until_the_first_is_back():
    service = Service(
        qwen=Reply(429, headers={"retry-after": "7200"}), big=Reply(429, headers={"retry-after": "600"}),
        small=Reply(429, headers={"retry-after": "3m20s"}),
    )
    writer = service.writer()
    for _ in range(3):
        with pytest.raises(WriterError) as problem:
            write(writer)
        assert (problem.value.code, problem.value.retry_at) == ("rate_limited", 1_200.0)
    assert len(service.calls) == 3
    assert writer.status()["state"] == "rate_limited" and writer.status()["retry_at"] == 1_200.0
    service.now += 201
    assert writer.status()["state"] == "ready"


def test_a_wrong_key_stops_everything_for_a_while():
    service = Service(all=Reply(401))
    writer = service.writer()
    for _ in range(2):
        with pytest.raises(WriterError) as problem:
            write(writer)
        assert problem.value.code == "refused"
    assert len(service.calls) == 1


def test_without_network_the_other_models_are_not_tried():
    service = Service(all=requests.ConnectionError())
    with pytest.raises(WriterError) as problem:
        write(service.writer())
    assert problem.value.code == "unreachable" and len(service.calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        requests.Timeout(), Reply(500), Reply(404), Reply(400), Reply(content="non JSON"), Reply(content=None),
        Reply(content='{"corrected": "x"}'), Reply(content='{"corrected": 1, "prompt": 2}'),
        Reply(content='{"corrected": "x", "prompt": "y"}', finish="length"),
    ],
    ids=["lento", "guasto", "ritirato", "rifiuto", "testo", "vuoto", "incompleto", "tipi", "interrotto"],
)
def test_an_unusable_answer_passes_the_turn(failure):
    service = Service(qwen=failure, big=written())
    assert write(service.writer()).author == "GPT-OSS 120B"


def only_long(draft):
    if len(draft.prompt) < 20:
        raise ValueError("troppo corto")
    return draft


def test_a_draft_that_is_not_accepted_passes_the_turn():
    service = Service(qwen=written("Sì."), big=written())
    writer = service.writer()
    assert write(writer, only_long).author == "GPT-OSS 120B"
    service.replies["qwen"] = written()
    another = [*MESSAGES[:-1], {"role": "user", "content": "un'altra richiesta"}]
    assert writer.write(another, only_long).author == "Qwen 3.8 27B"  # il riposo vale solo per quella richiesta


@pytest.mark.parametrize("answer", [written("Sì."), Reply(400), Reply(content="non JSON")], ids=["scartata", "rifiuto", "testo"])
def test_a_request_nobody_can_write_is_not_asked_again_at_once(answer):
    """Premere di nuovo il pulsante consumerebbe altre tre delle poche richieste gratuite del giorno."""
    service = Service(all=answer)
    writer = service.writer()
    for _ in range(3):
        with pytest.raises(WriterError) as problem:
            write(writer, only_long)
        assert (problem.value.code, problem.value.retry_at) == ("unusable", 1_600.0)
    assert service.asked == list(MODELS) and writer.status()["state"] == "ready"
    service.now += 601
    service.replies["all"] = written()
    assert write(writer, only_long).author == "Qwen 3.8 27B"


def test_a_model_that_is_back_can_still_try_a_refused_request():
    limit = Reply(429, headers={"retry-after": "60"})
    service = Service(qwen=[limit, written()], big=written("No."), small=written("No."))
    writer = service.writer()
    with pytest.raises(WriterError) as problem:
        write(writer, only_long)
    assert (problem.value.code, problem.value.retry_at) == ("unusable", 1_060.0)
    service.now += 61
    assert write(writer, only_long).author == "Qwen 3.8 27B" and service.asked.count(MODELS[1]) == 1


def test_a_withdrawn_model_is_left_alone_for_an_hour():
    service = Service(qwen=Reply(404), big=written())
    writer = service.writer()
    write(writer)
    service.now += 3_500
    write(writer)
    assert service.asked.count(MODELS[0]) == 1


def test_the_whole_chain_has_a_time_limit():
    service = Service()

    def slow(url, **options):
        service.calls.append({"json": options["json"], "timeout": options["timeout"]})
        service.now += options["timeout"][1]
        raise requests.Timeout()

    writer = GroqWriter(KEY, "https://api.example.test/v1", MODELS, 10, post=slow, clock=lambda: service.now)
    with pytest.raises(WriterError):
        write(writer)
    assert service.now - 1_000 <= 18 and len(service.calls) == 2


def test_without_a_key_nothing_leaves():
    service = Service(all=written())
    writer = service.writer(key="")
    with pytest.raises(WriterError) as problem:
        write(writer)
    assert problem.value.code == "off" and writer.status()["state"] == "off" and not service.calls


def test_logs_have_no_key_and_no_text(caplog):
    caplog.set_level(logging.DEBUG)
    refusal = Reply(400)
    refusal._body = {"error": {"code": "json_validate_failed", "message": "Testo riservato", "failed_generation": "riservato"}}
    service = Service(qwen=refusal, big=written("Testo riservato da non registrare."))
    write(service.writer())
    text = " ".join(f"{record.getMessage()} {getattr(record, 'fields', '')}" for record in caplog.records)
    assert "120b" in text and "HTTP 400 json_validate_failed" in text and "riservato" not in text and KEY not in text


@pytest.mark.parametrize(
    "text, seconds",
    [("2", 2), ("7.66", 7.66), ("7.66s", 7.66), ("2m59.56s", 179.56), ("120ms", 0.12), ("1h2m", 3720), ("", None), ("domani", None), (None, None)],
)
def test_durations(text, seconds):
    assert read_duration(text) == (None if seconds is None else pytest.approx(seconds))


def test_model_names_are_readable():
    assert [display_name(model) for model in MODELS] == ["Qwen 3.8 27B", "GPT-OSS 120B", "GPT-OSS 20B"]
    assert display_name("meta-llama/llama-4-scout-17b") == "Llama 4 Scout 17B"
    assert display_name("moonshotai/kimi-k2") == "Kimi K2"
