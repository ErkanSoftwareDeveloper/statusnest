# Security Policy

## Reporting a Vulnerability

Report suspected vulnerabilities privately to the repository owner. Do not publish secrets,
credentials, personal data, or exploit details in a public issue.

## Security Practices

- Keep JWT and database secrets in environment variables.
- Never commit `.env` files or real credentials.
- Restrict MySQL and API ports to approved environments.
- Keep dependencies, container images, and Python packages updated.
