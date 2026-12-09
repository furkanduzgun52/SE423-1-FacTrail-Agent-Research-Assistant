# Security Policy

FacTrail is currently a local-first prototype. Do not expose the Streamlit server directly to the public internet.

## Reporting a vulnerability

Do not publish API keys, private research data, or exploit details in a public issue. Until a dedicated security contact is configured, report issues privately to the repository owner through an available private channel.

## Current safeguards and limitations

- Secrets are read from `.env`; `.env` must never be committed.
- The fetcher restricts protocols to HTTP/HTTPS, checks DNS/IP destinations, revalidates redirects, restricts ports/content types and caps downloads.
- These controls are defense-in-depth, not a guarantee against every DNS rebinding or network-layer attack. Public deployment requires outbound network controls and a hardened fetch service.
- The app stores research runs locally. Protect the computer and `data/runs/` directory accordingly.
