// http://localhost:3000/bot?user=alice  /pricing  /upload
import { createServer } from 'node:http';
import { answer } from './bot.js';
import { pricing } from './pricing.js';
import { uploadLimit } from './upload.js';

const page = (title, body, ok = true) =>
  `<!doctype html><meta charset="utf-8"><title>${title}</title>
<body style="font:20px system-ui;margin:40px;background:${ok ? '#f6fff6' : '#fff2f2'}">
<h1>${title}</h1>${body}</body>`;

createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  try {
    let html;
    if (url.pathname === '/bot') {
      const user = url.searchParams.get('user') || 'anonymous';
      const r = await answer(user, 'How long do refunds take?');
      html = page(`Support bot for ${user}`,
        `<p>model <b>${r.model}</b>, temperature ${r.temperature}</p><p>Q: ${r.question}</p><p>A: ${r.reply}</p>` +
        '<p style="font-size:14px;color:#666">Demo: the reply is simulated from the flag config; no model is called.</p>',
        !r.reply.startsWith('Sorry'));
    } else if (url.pathname === '/pricing') {
      html = page('Pricing', (await pricing()).map((l) => `<p>${l}</p>`).join(''));
    } else if (url.pathname === '/upload') {
      html = page('Uploads', `<p>Max upload: <b>${await uploadLimit()} MB</b></p>`);
    } else {
      html = page('Acme demo', '<p><a href="/bot?user=alice">/bot?user=alice</a> · <a href="/bot?user=qa-lead">/bot?user=qa-lead</a> · <a href="/pricing">/pricing</a> · <a href="/upload">/upload</a></p>');
    }
    res.writeHead(200, { 'content-type': 'text/html' }).end(html);
  } catch (e) {
    res.writeHead(500, { 'content-type': 'text/html' }).end(page('500: the app broke', `<pre>${e.message}</pre>`, false));
  }
}).listen(3000, () => console.log('demo app on http://localhost:3000'));
