// Upload limit in megabytes, from the `upload_limit_mb` flag (integer).
import { flagsmith } from './flags.js';

export async function uploadLimit() {
  const flags = await flagsmith.getEnvironmentFlags();
  const limitMb = flags.getFeatureValue('upload_limit_mb');
  if (!Number.isInteger(limitMb)) throw new Error(`upload_limit_mb must be an integer, got ${JSON.stringify(limitMb)}`);
  return limitMb;
}
