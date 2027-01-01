# Motion Context alpha.7-code.1 — Start here / Начни здесь

Motion Context is a local MCP server, not a standalone editor. It needs a local AI client with stdio MCP support and FFmpeg + ffprobe on PATH. The binary and sample are included; no Rust or Python is needed to use the packaged server. Install FFmpeg from https://ffmpeg.org/download.html if `ffmpeg -version` and `ffprobe -version` do not work.

1. Extract the archive into a folder, for example `C:/MotionContext` on Windows or `/home/me/MotionContext` on Linux.
2. In your MCP client's settings, add a local stdio server. Use your actual absolute paths. Example:

```json
{"mcpServers":{"motion-context":{"command":"C:/MotionContext/motion-mcp.exe","args":["--root","C:/MotionContext/project"]}}}
```

For Linux, use the actual path to `motion-mcp` (without `.exe`) and the `project` directory. Do not copy example paths blindly. Use the client's own configuration format.
3. Reload the client, verify the 23 tools appear, ask: “Use Motion Context to analyse example.mp4: duration, FPS, three actual frames, motion changes.”

Русский: распакуй архив, установи FFmpeg и ffprobe, добавь локальный stdio MCP-сервер с абсолютными путями (пример выше). Папка `project` уже содержит `example.mp4`. Перезапусти клиент и попроси: «через Motion Context проанализируй example.mp4: длительность, fps, три настоящих кадра и изменения движения». Сборка из Rust не нужна для готового архива. Текстовая модель видит измерения, а не зрение автоматически; для изображений нужен поддерживающий их MCP-клиент. Только собственные или разрешённые ролики.

Source and evidence / исходники и доказательства: https://github.com/byteKayze/Motion-Context
