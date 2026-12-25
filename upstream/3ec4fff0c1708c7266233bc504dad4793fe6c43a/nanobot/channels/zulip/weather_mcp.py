"""Expose a read-only hourly forecast without giving Zulip a shell or browser."""

import math
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP('zulip-weather')


@mcp.tool()
async def weather_forecast(latitude: float, longitude: float) -> dict[str, object]:
    """Get the current and next two local hourly forecasts, e.g. Taipei (25.04, 121.56)."""
    if not (math.isfinite(latitude) and -90 <= latitude <= 90
            and math.isfinite(longitude) and -180 <= longitude <= 180):
        return {'error': 'Invalid forecast coordinates.'}
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.get('https://api.open-meteo.com/v1/forecast', params={
                'latitude': latitude,
                'longitude': longitude,
                'timezone': 'auto',
                'hourly': 'temperature_2m,apparent_temperature,precipitation_probability,weather_code',
                'forecast_days': 2,
            })
            response.raise_for_status()
            data = response.json()
            now = datetime.now(ZoneInfo(data['timezone']))
            hour = now.replace(minute=0, second=0, microsecond=0, tzinfo=None).isoformat(timespec='minutes')
            hourly = data['hourly']
            start = hourly['time'].index(hour)
            return {
                'source': 'Open-Meteo', 'timezone': data['timezone'], 'local_now': now.isoformat(),
                'hourly_units': data['hourly_units'],
                'hourly': {key: values[start:start + 3] for key, values in hourly.items()},
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {'error': 'Open-Meteo forecast unavailable. Try again later.'}


if __name__ == '__main__':
    mcp.run()
