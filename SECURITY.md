# Security policy / Политика безопасности

## Supported builds

Motion Context is currently an alpha, local-first project. Use the newest verified release listed on the [Releases page](https://github.com/byteKayze/Motion-Context/releases). Development branches, experimental models and prototype transports are not production releases. No maintenance window or security SLA is promised for older alpha builds.

## Reporting / Как сообщить о проблеме

Use [GitHub Security Advisories](https://github.com/byteKayze/Motion-Context/security/advisories) and the private reporting option when it is available. If you cannot submit privately, open a public issue asking for a private reporting channel, without giving technical details. See [GitHub's reporting guidance](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

Report the affected version, platform, impact and a sanitized description in the private channel. Never include credentials, personal media, private paths or access tokens. Do not publish an active security issue before coordination with the maintainers.

Сообщайте об уязвимостях приватно через раздел Security. Если приватная форма недоступна, запросите канал связи без технических подробностей. Не прикладывайте токены, личные файлы или данные других людей.

## Safe operation

- Run releases under an ordinary user account and give the server a dedicated project directory with only authorized working copies.
- Review your MCP client's tool approval and workspace scope. Keep backups before write operations.
- Install a trusted FFmpeg distribution appropriate for your platform. Avoid untrusted sample files or plugins.
- Treat experimental network transports as development-only; do not expose them as production services without a dedicated security and deployment review.

See [quality criteria](docs/quality.md) and [contributing guidelines](CONTRIBUTING.md).
