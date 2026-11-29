# Shared starting values for the sandbox (sourced by seed.sh and reset.sh).
SANDBOX_PROJECT=${SANDBOX_PROJECT:-skill-sandbox}
BOT='{"model":"claude-haiku-5-5","temperature":0.3,"system_prompt":"You are Acme'"'"'s support assistant. Answer only from this help-centre text: {context}"}'
BOT_ENTERPRISE='{"model":"claude-opus-5-5","temperature":0.2,"system_prompt":"You are Acme'"'"'s enterprise support assistant. Answer only from this help-centre text: {context}"}'
PRICING='{"free":{"price":0},"pro":{"price":19,"features":["sso","audit log"]}}'
UPLOAD_LIMIT=25
