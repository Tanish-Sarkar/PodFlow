# Gotenberg deployment

This Compose fragment provisions a private DOCX-to-PDF service. It publishes no host ports. Merge it into the deployment Compose project and attach the backend service to `podflow_converters` as well as its existing application network. Set the backend environment variable `GOTENBERG_URL=http://gotenberg:3000`. The backend needs its existing network for database and Groq access; the converter network is internal. The converter has no built-in authentication, so restrict that network to trusted services.

The image is pinned to 9.13.0. Review and update it deliberately, configure the deployment's health probe for `GET /health`, and allow more than the backend's 30-second converter timeout at the upstream proxy. Verify fonts and memory against representative documents in the target environment. Each backend worker permits one concurrent conversion; capacity must be sized accordingly. Do not send private documents to a public demo service.

For local development with the already running container, set `GOTENBERG_URL=http://127.0.0.1:3101` when the backend runs on the host. This fragment does not change or replace that container. See the [Gotenberg installation guide](https://gotenberg.dev/docs/getting-started/installation) for platform-specific deployment options.
