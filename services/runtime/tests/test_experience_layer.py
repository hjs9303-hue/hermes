from services.runtime.experience_layer import estimate_queue, operational_verdict


def test_queue_estimate_includes_retry_and_processing():
    estimate = estimate_queue(
        {"PENDING": 60, "RETRY": 20, "PROCESSING": 10},
        throughput_per_hour=180,
    )
    assert estimate.pending == 90
    assert estimate.minutes == 30


def test_operational_verdict_does_not_call_docs_a_pass():
    assert operational_verdict(
        gateway_ok=True,
        services_ok=True,
        telegram_ok=True,
        queue_delayed=True,
    ) == ("WARNING", "운영 중이지만 확인이 필요한 항목 있음")
