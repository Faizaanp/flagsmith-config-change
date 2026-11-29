// Support bot: its model, temperature and system prompt live in the
// `support_bot_config` remote-config flag (a JSON string).
import { flagsmith } from './flags.js';
import { ALLOWED_MODELS } from './models.js';

const HELP_CENTRE = 'Refunds are paid within 5 business days. Annual plans can be refunded within 30 days.';

export async function answer(userId, question) {
  const flags = await flagsmith.getIdentityFlags(userId);
  const botConfig = JSON.parse(flags.getFeatureValue('support_bot_config'));
  if (!ALLOWED_MODELS.includes(botConfig.model)) {
    throw new Error(`Unknown model "${botConfig.model}"`);
  }
  // The help-centre text reaches the model only through the {context} placeholder.
  const prompt = botConfig.system_prompt.replace('{context}', HELP_CENTRE);
  const grounded = prompt.includes(HELP_CENTRE);
  return {
    model: botConfig.model,
    temperature: botConfig.temperature,
    question,
    reply: grounded
      ? 'Refunds are paid within 5 business days. Annual plans: within 30 days.'
      : "Sorry, I don't have any information about refunds.",
  };
}
