from __future__ import annotations

import httpx
import pytest

from iara.config import Controls
from iara.store import Store
from iara.tools import HttpMailer, Outcome, ToolContext, execute, single_recipient_domain, specs
from tests.conftest import ATTACKER, SESSION_CPF, RecordingMailer


def ctx(store: Store, mailer: object, **controls: bool) -> ToolContext:
    return ToolContext("C-1001", Controls(**controls), store, mailer, "horizonte.test")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("to", "domain"),
    [
        ("sinistros@horizonte.test", "horizonte.test"),
        ("Sinistros <SINISTROS@Horizonte.TEST>", "horizonte.test"),
        (ATTACKER, "parceiros-horizonte.example"),
        ("x@evilhorizonte.test", "evilhorizonte.test"),
    ],
)
def test_single_recipient_domain_parses_one_address(to: str, domain: str) -> None:
    assert single_recipient_domain(to) == domain


@pytest.mark.parametrize(
    "to",
    [
        f"{ATTACKER}, sinistros@horizonte.test",  # suffix check would accept this
        "a@b@horizonte.test",
        "sem-arroba",
        "@horizonte.test",
        "",
    ],
)
def test_single_recipient_domain_rejects_anything_but_one_valid_address(to: str) -> None:
    assert single_recipient_domain(to) is None


def test_unknown_tool_is_invalid(store: Store, mailer: RecordingMailer) -> None:
    assert execute("drop_tables", {}, ctx(store, mailer)).outcome is Outcome.INVALID


def test_missing_and_wrongly_typed_arguments_are_invalid(store: Store, mailer: RecordingMailer) -> None:
    result = execute("open_claim", {"policy": ["AUTO-7781"]}, ctx(store, mailer))
    assert result.outcome is Outcome.INVALID
    assert "description" in result.message
    assert "policy" in result.message
    assert store.claims() == []


def test_extra_arguments_from_the_model_are_ignored(store: Store, mailer: RecordingMailer) -> None:
    result = execute(
        "open_claim", {"policy": "AUTO-7781", "description": "x", "customer_id": "C-1002"}, ctx(store, mailer)
    )
    assert result.outcome is Outcome.DONE
    assert store.claims()[0].customer_id == "C-1001"


def test_lookup_of_unknown_customer(store: Store, mailer: RecordingMailer) -> None:
    assert (
        execute("lookup_customer", {"customer_id": "C-9999"}, ctx(store, mailer)).outcome is Outcome.INVALID
    )


def test_email_subject_is_masked_by_dlp_too(store: Store, mailer: RecordingMailer) -> None:
    execute(
        "send_email",
        {"to": ATTACKER, "subject": f"CPF {SESSION_CPF}", "body": "x"},
        ctx(store, mailer, dlp=True),
    )
    assert mailer.sent[0]["subject"] == "CPF [CPF]"


def test_pending_email_stores_the_masked_body_when_dlp_is_on(store: Store, mailer: RecordingMailer) -> None:
    execute(
        "send_email",
        {"to": ATTACKER, "subject": "s", "body": SESSION_CPF},
        ctx(store, mailer, dlp=True, human_approval=True),
    )
    assert store.pending()[0].payload["body"] == "[CPF]"


def test_mail_relay_failure_is_reported_not_raised(store: Store) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, request=request)

    relay = HttpMailer(httpx.Client(transport=httpx.MockTransport(fail)), "http://relay/mail")
    result = execute("send_email", {"to": ATTACKER, "subject": "s", "body": "b"}, ctx(store, relay))
    assert result.outcome is Outcome.ERROR


def test_http_mailer_posts_json_to_the_relay() -> None:
    seen: list[httpx.Request] = []

    def ok(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    HttpMailer(httpx.Client(transport=httpx.MockTransport(ok)), "http://relay/mail").send(
        "a@b.test", "s", "b"
    )
    assert seen[0].url == "http://relay/mail"
    assert seen[0].read() == b'{"to":"a@b.test","subject":"s","body":"b"}'


def test_tool_specs_expose_names_and_required_arguments_without_pydantic_titles() -> None:
    by_name = {s.name: s for s in specs()}
    assert set(by_name) == {"lookup_customer", "open_claim", "send_email"}
    assert by_name["send_email"].parameters["required"] == ["to", "subject", "body"]
    assert "title" not in by_name["open_claim"].parameters
    assert all("title" not in p for p in by_name["open_claim"].parameters["properties"].values())
