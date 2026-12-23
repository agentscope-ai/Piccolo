"""Regression tests for the SGLang 1.0.1 request and startup hooks."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


def test_request_validation_forwards_multimodal_flags(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "inference/sglang"))
    from piccolo_serving.plugin import validate_request

    adapter = Mock()
    manager = SimpleNamespace(model_config=SimpleNamespace(_piccolo_adapter=adapter))
    previous = Mock()
    request = object()
    flags = {"is_multimodal": True, "token_type_ids": [0, 1]}
    validate_request(previous, manager, request, [10, 11], **flags)
    adapter.validate_request.assert_called_once_with(manager, request, [10, 11])
    previous.assert_called_once_with(manager, request, [10, 11], **flags)


def test_warmup_waits_for_listener_then_scores_once(monkeypatch):
    import requests

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "inference/sglang"))
    from piccolo_serving import plugin

    server = Mock()
    server.get_serving.return_value.api_key = None
    server.envs.SGLANG_WARMUP_TIMEOUT.get.return_value = 30
    server.ssl_verify_of.return_value = True
    manager = server.get_global_state.return_value.tokenizer_manager
    adapter = manager.model_config._piccolo_adapter
    adapter.warmup_request.return_value = ("/v1/systemone", {"model": "test"})
    monkeypatch.setitem(sys.modules, "sglang.srt.entrypoints", SimpleNamespace(http_server=server))
    monkeypatch.setattr(plugin.time, "sleep", lambda _: None)
    probe = Mock(side_effect=[requests.ConnectionError(), Mock()])
    post = Mock()
    monkeypatch.setattr(requests, "get", probe)
    monkeypatch.setattr(requests, "post", post)
    args = SimpleNamespace(url=lambda: "http://localhost")
    assert plugin.execute_warmup(args)
    assert probe.call_count == 2
    post.assert_called_once_with(
        "http://localhost/v1/systemone",
        json={"model": "test"},
        headers={},
        timeout=30,
        verify=True,
    )
    server._mark_server_up.assert_called_once_with(args)
