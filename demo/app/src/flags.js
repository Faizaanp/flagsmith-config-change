// One Flagsmith client for the whole app. The environment key comes from
// FLAGSMITH_ENVIRONMENT_KEY or from flagsmith.json (written by `flagsmith init`).
import { readFileSync } from 'node:fs';
import { Flagsmith } from 'flagsmith-nodejs';

function environmentKey() {
  if (process.env.FLAGSMITH_ENVIRONMENT_KEY) return process.env.FLAGSMITH_ENVIRONMENT_KEY;
  try {
    return JSON.parse(readFileSync(new URL('../flagsmith.json', import.meta.url), 'utf8')).environment;
  } catch {
    throw new Error('Set FLAGSMITH_ENVIRONMENT_KEY or run `flagsmith init` in demo/app');
  }
}

// Self-hosted Flagsmith: set FLAGSMITH_API_URL (e.g. http://localhost:8000); Cloud needs nothing.
const apiUrl = process.env.FLAGSMITH_API_URL ? process.env.FLAGSMITH_API_URL.replace(/\/$/, '') + '/api/v1/' : undefined;
export const flagsmith = new Flagsmith({ environmentKey: environmentKey(), ...(apiUrl ? { apiUrl } : {}) });
