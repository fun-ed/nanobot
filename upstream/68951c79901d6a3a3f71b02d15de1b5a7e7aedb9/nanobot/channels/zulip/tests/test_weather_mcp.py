from datetime import datetime

import httpx
import pytest

from nanobot.channels.zulip import weather_mcp


@pytest.mark.asyncio
async def test_forecast_starts_at_local_hour_and_crosses_midnight(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 5, 23, 45, tzinfo=tz)

    times = ['2026-12-05T22:00', '2026-12-05T23:00', '2026-12-06T00:00', '2026-12-06T01:00']
    requests = []

    def forecast(request):
        requests.append(request)
        return httpx.Response(200, json={
            'timezone': 'Asia/Taipei', 'hourly_units': {'temperature_2m': '°C'},
            'hourly': {'time': times, 'temperature_2m': [21, 20, 19, 18]},
        })

    client = httpx.AsyncClient
    monkeypatch.setattr(weather_mcp, 'datetime', Clock)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: client(transport=httpx.MockTransport(forecast), **kwargs))
    assert 'error' in await weather_mcp.weather_forecast(91, 121.56)
    assert not requests
    result = await weather_mcp.weather_forecast(25.04, 121.56)
    assert requests[0].url.host == 'api.open-meteo.com'
    assert result['hourly'] == {'time': times[1:], 'temperature_2m': [20, 19, 18]}
