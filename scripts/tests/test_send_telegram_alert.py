"""Tests for send_telegram_alert.py — TDD."""
import io
import sys
from pathlib import Path

import pytest
import importlib.util
import runpy

MODULE_PATH = Path('/home/fred9303/.hermes/scripts/send_telegram_alert.py')
_SPEC = importlib.util.spec_from_file_location('send_telegram_alert', MODULE_PATH)
_ORIG_SYS_ARGV = None


def _load_module():
    return importlib.util.module_from_spec(_SPEC)


def test_escape_for_telegram_html_escapes_angle_brackets():
    mod = _load_module()
    _SPEC.loader.exec_module(mod)
    assert mod.escape_for_telegram_html('<unit>') == '&lt;unit&gt;'


def test_escape_for_telegram_html_leaves_normal_text_unchanged():
    mod = _load_module()
    _SPEC.loader.exec_module(mod)
    assert mod.escape_for_telegram_html('normal text') == 'normal text'


def test_build_failure_message_contains_unit_and_state():
    mod = _load_module()
    _SPEC.loader.exec_module(mod)
    msg = mod.build_failure_message('svc1', 'failed', 'log line')
    assert 'svc1' in msg
    assert 'failed' in msg
    assert 'log line' in msg


def test_main_no_args_prints_usage_and_exits_2():
    mod = _load_module()
    _SPEC.loader.exec_module(mod)
    sys.argv = [str(MODULE_PATH)]
    stderr = io.StringIO()
    with pytest.raises(SystemExit) as exc_info:
        mod.main()
    assert exc_info.value.code == 2
