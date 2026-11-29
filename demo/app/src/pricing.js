// Pricing page: tiers come from the `pricing_tiers` remote-config flag (JSON).
import { flagsmith } from './flags.js';

export async function pricing() {
  const flags = await flagsmith.getEnvironmentFlags();
  const tiers = JSON.parse(flags.getFeatureValue('pricing_tiers'));
  return [
    `Free: $${tiers.free.price}/month`,
    `Pro: $${tiers.pro.price}/month, includes ${tiers.pro.features.join(', ')}`,
  ];
}
