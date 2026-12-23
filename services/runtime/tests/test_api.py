"""Basic integration test for the Flask API.
Ensures the default portfolio row is returned with the required NOT NULL values.
"""
import os
import sys

# Ensure the project root and bot directory are on sys.path when pytest imports this module.
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
BOT_ROOT = os.path.abspath(os.path.join(PROJECT_ROOT, 'bot'))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, BOT_ROOT)

# Import the Flask app instance
from bot.app import app as flask_app

def test_portfolio_endpoint():
    client = flask_app.test_client()
    response = client.get('/api/portfolio')
    assert response.status_code == 200, f"Unexpected status {response.status_code}"
    data = response.get_json()
    # Required fields and default values
    expected = {
        "cash": 20000.0,
        "tqqq_shares": 0.0,
        "soxl_shares": 0.0,
        "avg_price_tqqq": 0.0,
        "avg_price_soxl": 0.0,
    }
    for key, val in expected.items():
        assert key in data, f"Missing {key} in response"
        assert data[key] == val, f"{key} expected {val}, got {data[key]}"

def test_transactions_endpoint_returns_list():
    client = flask_app.test_client()
    response = client.get('/api/transactions')
    assert response.status_code == 200
    data = response.get_json()
    assert isinstance(data, list), "Transactions endpoint should return a list"
