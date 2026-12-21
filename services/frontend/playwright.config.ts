import { defineConfig, devices } from "@playwright/test";

// The UI test runs the real stack on its own ports, so it never meets services already running on 8000-8002 or 3000.
// Only Open-Meteo is faked. Registry uses SQLite (registry.db, seeded when missing) and no AWS: the pages do not use photos.
const PORT = { frontend: 13000, registry: 18000, weather: 18001, planner: 18002, openMeteo: 18010 };
const url = (port: number) => `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./tests",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: url(PORT.frontend), trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `node tests/fake-open-meteo.mjs ${PORT.openMeteo}`,
      url: url(PORT.openMeteo),
    },
    {
      command: `test -f registry.db || bash seed_registry.sh; uv run uvicorn main:app --host 127.0.0.1 --port ${PORT.registry}`,
      cwd: "../registry-service",
      url: `${url(PORT.registry)}/health`,
      env: { DATABASE_URL: "" },
    },
    {
      command: `uv run uvicorn main:app --host 127.0.0.1 --port ${PORT.weather}`,
      cwd: "../weather-service",
      url: `${url(PORT.weather)}/health`,
      env: {
        PROVIDER_BASE_URL: `${url(PORT.openMeteo)}/v1/forecast`,
        PROVIDER_API_KEY: "",
        PROVIDER_TIMEOUT_SECONDS: "5",
        PROVIDER_RETRIES: "0",
        FORECAST_FRESH_SECONDS: "10800",
        FORECAST_MAX_STALE_SECONDS: "86400",
        RETRY_AFTER_SECONDS: "60",
      },
    },
    {
      command: `uv run uvicorn main:app --host 127.0.0.1 --port ${PORT.planner}`,
      cwd: "../planner-service",
      url: `${url(PORT.planner)}/health`,
      env: {
        REGISTRY_URL: url(PORT.registry),
        WEATHER_URL: url(PORT.weather),
        REGISTRY_TIMEOUT_SECONDS: "5",
        WEATHER_TIMEOUT_SECONDS: "5",
      },
    },
    {
      // A production build, as on the instance. The first run builds for about a minute.
      command: `npm run build && npm run start -- --hostname 127.0.0.1 --port ${PORT.frontend}`,
      url: url(PORT.frontend),
      timeout: 300_000,
      env: { REGISTRY_URL: url(PORT.registry), WEATHER_URL: url(PORT.weather), PLANNER_URL: url(PORT.planner) },
    },
  ],
});
