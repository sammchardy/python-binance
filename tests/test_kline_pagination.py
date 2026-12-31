from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from binance.async_client import AsyncClient
from binance.client import Client


def utc_ms(year, month, minute=0):
    instant = datetime(year, month, 1, 0, minute, tzinfo=timezone.utc)
    return int(instant.timestamp() * 1000)


@pytest.mark.parametrize(
    "interval,start,boundary,following",
    [
        ("1M", utc_ms(2023, 2), utc_ms(2023, 3), utc_ms(2023, 4)),
        ("1M", utc_ms(2024, 2), utc_ms(2024, 3), utc_ms(2024, 4)),
        ("1M", utc_ms(2024, 12), utc_ms(2025, 1), utc_ms(2025, 2)),
        ("1m", utc_ms(2024, 2), utc_ms(2024, 2, 1), utc_ms(2024, 2, 2)),
    ],
)
@pytest.mark.parametrize("client_type", [Client, AsyncClient])
@pytest.mark.parametrize("generator", [False, True])
@pytest.mark.parametrize("end_offset", [0, 1])
@pytest.mark.asyncio
async def test_kline_pagination(
    interval, start, boundary, following, client_type, generator, end_offset
):
    first = [start, "1", "1", "1", "1", "0", boundary - 1, "0", 0, "0", "0", "0"]
    second = [boundary, "1", "1", "1", "1", "0", following - 1, "0", 0, "0", "0", "0"]
    client = Mock(spec=client_type)
    client._get_earliest_valid_timestamp.return_value = start
    client._klines.side_effect = [[first], [second]]
    params = {
        "symbol": "EXAMPLE",
        "interval": interval,
        "start_str": start,
        "end_str": boundary + end_offset,
        "limit": 1,
    }

    if generator:
        rows = client_type._historical_klines_generator(client, **params)
        result = (
            [row async for row in rows] if client_type is AsyncClient else list(rows)
        )
    else:
        rows = client_type._historical_klines(client, **params)
        result = await rows if client_type is AsyncClient else rows

    # The generator uses limit as page size, the list limits the total result.
    assert result == ([first, second] if generator and end_offset else [first])
    starts = [call.kwargs["startTime"] for call in client._klines.call_args_list]
    assert starts == ([start, boundary] if end_offset else [start])
