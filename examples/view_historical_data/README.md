# View saved spot klines locally

Use the JSON produced by [save_historical_data.py](../save_historical_data.py)
with its default millisecond timestamps. The viewer reads a single symbol and
interval in memory. Start with a small export, such as the ETHBTC example.

Copy `index.html` into a new empty directory outside the repository. In that
directory, use Node.js 22.12+ to start a local development server.

```sh
npm init -y
npm install vite@6 https://github.com/OpenByteInc/dinger-charts/releases/download/v0.1.0/dinger-charts-0.1.0.tgz
npx vite
```

Open the local URL in a WebGL 2 browser and choose the JSON file. The page
reads it directly from disk, without sending it to an exchange or a server.
No Python dependencies or API keys are needed to view an existing export.

Switch the volume selector to compare column 6 (ETH) with column 8 (BTC)
for ETHBTC. Both views use the open time from column 1. Dinger Charts
estimates volume at price from each candle's range. The file contains
totals per candle, so the chart cannot show individual fills.
