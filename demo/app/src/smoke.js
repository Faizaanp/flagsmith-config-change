// Smoke test: exits non-zero if any config flag would break the app for this user.
// Usage: node src/smoke.js [identity]
import { answer } from './bot.js';
import { pricing } from './pricing.js';
import { uploadLimit } from './upload.js';

const user = process.argv[2] || 'smoke-test';
try {
  const r = await answer(user, 'How long do refunds take?');
  if (r.reply.startsWith('Sorry')) throw new Error('bot lost its help-centre context');
  await pricing();
  await uploadLimit();
  console.log(`smoke ok for ${user}: model ${r.model}`);
} catch (e) {
  console.error(`smoke FAILED for ${user}: ${e.message}`);
  process.exit(1);
}
