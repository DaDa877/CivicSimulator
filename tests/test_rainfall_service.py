from app.config import Settings
from app.services.realtime_rainfall import RealtimeRainfallService


def test_cwa_provider_requires_authorization_key():
    settings = Settings(
        realtime_rainfall_enabled=True,
        realtime_rainfall_provider="cwa_c0032_001",
        cwa_authorization="",
    )
    service = RealtimeRainfallService(settings)
    snapshot = service.get_snapshot(23.6692, 121.4235)

    assert snapshot["provider"] == "cwa_c0032_001"
    assert snapshot["status"] == "failed"
    assert "missing CWA_AUTHORIZATION" in snapshot["note"]
