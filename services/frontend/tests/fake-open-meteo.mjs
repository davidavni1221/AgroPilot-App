// Stands in for Open-Meteo in the UI test, so the page renders a plan with no network.
// Every request gets the same 7-day forecast, starting today (UTC), in Open-Meteo's shape.
import { createServer } from "node:http";

const port = Number(process.argv[2] ?? 18010);

createServer((request, response) => {
  const start = new Date();
  const time = Array.from({ length: 7 }, (_, i) =>
    new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate() + i)).toISOString().slice(0, 10),
  );
  const body = {
    utc_offset_seconds: 0,
    daily_units: { time: "iso8601", et0_fao_evapotranspiration: "mm", precipitation_sum: "mm" },
    daily: { time, et0_fao_evapotranspiration: time.map(() => 5.0), precipitation_sum: time.map(() => 0.0) },
  };
  response.writeHead(200, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}).listen(port, "127.0.0.1");
