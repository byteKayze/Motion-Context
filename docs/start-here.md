# Motion Context — Start here / Начни здесь

Motion Context is a local MCP server, not a standalone video editor. The packaged binary requires a local AI client with stdio MCP support and FFmpeg + ffprobe on PATH. Rust and Python are not needed to use the package.

## 1. Download and verify / Скачай и проверь

Download the archive for your platform and its matching `.sha256` file from the [official releases page](https://github.com/byteKayze/Motion-Context/releases). Keep their original names in the same folder. Windows x64 uses `.zip`; Linux x64 uses `.tar.gz`. The published release and an Actions candidate artifact are different things; use a draft artifact only if you intend to test that candidate. When using an Actions artifact, extract the outer artifact ZIP first; verify the platform archive and its `.sha256` inside before extracting the platform archive.

Windows (PowerShell, from the download folder; replace the example filename with the exact downloaded filename):

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'Motion-Context-alpha7-code1-windows-x64.zip'
Get-Content -LiteralPath 'Motion-Context-alpha7-code1-windows-x64.zip.sha256'
```

Compare the 64 hexadecimal characters, ignoring case. They must match exactly. [Get-FileHash documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/get-filehash?view=powershell-5.1).

Linux (from the download folder; replace the example filename if the version differs):

```sh
sha256sum -c Motion-Context-alpha7-code1-linux-x64.tar.gz.sha256
```

Continue only if the archive is listed as `OK`. If a checksum is missing or does not match, stop and download the archive and checksum again from the same official release. A matching hash checks consistency with the trusted checksum; it is not a code signature or malware scan.

Русский: скачай архив своей платформы и соответствующий `.sha256` из официального релиза. Если проверяешь предварительный артефакт Actions, распакуй внешний ZIP и проверяй внутреннюю пару архив + `.sha256`. На Windows сравни 64 символа вывода двух команд (регистр не важен), на Linux дождись `OK`. При несовпадении не запускай программу. Сам SHA-256 не является подписью разработчика.

## 2. Connect / Подключи

1. Extract the archive into a new folder. Inside the extracted top-level folder you should see `motion-mcp.exe` (Windows) or `motion-mcp` (Linux), `START-HERE.md`, and `project/example.mp4`. New verified packages also contain `SHA256SUMS` and `THIRD-PARTY-NOTICES.zip`; older releases may have a different file inventory.
2. In a terminal, run `ffmpeg -version` and `ffprobe -version`. If either is missing, install FFmpeg from https://ffmpeg.org/download.html and ensure both are available to the MCP client on PATH. Restart the client after any PATH change.
3. Add a local stdio server in your MCP client's settings, using its own configuration format. Use absolute paths to the actual binary and the existing `project` folder. Examples for clients accepting an `mcpServers` object:

**Windows**

```json
{"mcpServers":{"motion-context":{"command":"C:/MotionContext/motion-mcp.exe","args":["--root","C:/MotionContext/project"]}}}
```

**Linux**

```json
{"mcpServers":{"motion-context":{"command":"/home/me/MotionContext/motion-mcp","args":["--root","/home/me/MotionContext/project"]}}}
```

The example folder represents the inner top-level directory that contains the executable, not the parent directory where you first extracted the archive. Adjust both paths to that actual location. Do not select your whole home directory as the project root. Only place media you own or are authorized to use inside the dedicated project folder.

4. Reload the client. Verify that Motion Context's tools appear, including `probe_video`, `frame_samples` and `motion_metrics`. Ask: “Use Motion Context to analyse example.mp4: duration, FPS, three actual frames, motion changes.” The client must support MCP image responses to show actual frames; a text-only client receives measurements and metadata, not visual understanding automatically.

Русский: распакуй архив в отдельную папку, проверь `ffmpeg` и `ffprobe`, затем добавь локальный сервер stdio в настройки MCP-клиента. Подставь свои абсолютные пути к программе и папке `project`, не выбирай весь домашний каталог. После перезапуска попроси: «через Motion Context проанализируй example.mp4: длительность, fps, три настоящих кадра и изменения движения». Сборка из Rust не нужна. Фактические изображения доступны только в клиенте, который поддерживает MCP image outputs.

## 3. If it does not work / Если не работает

| Symptom | Check |
| --- | --- |
| Server does not start / сервер не запускается | Absolute executable path, correct OS/architecture, and the client's documented stdio configuration. / Реальный путь, ОС/архитектура и формат настроек клиента. |
| Tools fail on media / ошибка обработки видео | Both FFmpeg commands work where the client runs; file exists inside `--root`. / Обе команды FFmpeg доступны клиенту, файл внутри `--root`. |
| No images / нет кадров | Client supports MCP image output; try text metadata via `probe_video` first. / Нужна поддержка изображений MCP; сначала проверь метаданные. |
| Checksum mismatch / SHA не совпал | Do not run; obtain the matching archive and checksum. / Не запускай, скачай соответствующую пару заново. |

Do not disable operating-system security warnings to force a launch. For a reproducible issue, share the release tag, OS, MCP client version and the exact non-sensitive error; omit tokens, passwords and private file paths/media. [Report an issue](https://github.com/byteKayze/Motion-Context/issues).

Русский: не отключай защиту ОС ради запуска. В отчёте об ошибке укажи тег релиза, ОС, версию MCP-клиента и текст ошибки без секретов, приватных путей или медиа.

Source and evidence / исходники и доказательства: https://github.com/byteKayze/Motion-Context
