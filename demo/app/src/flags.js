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

export const flagsmith = new Flagsmith({ environmentKey: environmentKey() });
