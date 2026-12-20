import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from scripts.news_impact_alerter import check_and_alert, load_alerted_ids, save_alerted_ids

def test_load_and_save_alerted_ids(tmp_path, monkeypatch):
    test_state_file = tmp_path / "state.json"
    monkeypatch.setattr("scripts.news_impact_alerter.STATE_FILE", test_state_file)
    
    assert load_alerted_ids() == set()
    save_alerted_ids({101, 102})
    assert load_alerted_ids() == {101, 102}

def test_check_and_alert_no_new_alerts(monkeypatch):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = []
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    
    monkeypatch.setattr("psycopg2.connect", lambda **kwargs: mock_conn)
    monkeypatch.setattr("scripts.news_impact_alerter.load_alerted_ids", lambda: set())
    monkeypatch.setattr("scripts.news_impact_alerter.save_alerted_ids", lambda s: None)
    
    count = check_and_alert()
    assert count == 0
