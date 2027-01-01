# Contributing / Как помочь проекту

Motion Context welcomes focused improvements to local video analysis, editing, rendering, accessibility, documentation and reproducible evaluation.

## Before opening a pull request

1. Read the [user guide](README.md), [architecture](docs/architecture.md) and [quality checklist](docs/quality.md).
2. Create a separate branch from the current main. Keep changes small, related and reviewable.
3. Use Rust 1.101.0 for the current alpha, with FFmpeg and ffprobe installed. Run the existing locked build and formatting checks:

   ```sh
   cargo +1.101.0 fmt --all -- --check
   cargo +1.101.0 test --locked
   cargo +1.101.0 build --release --locked
   ```

   Follow [QA materialization](docs/qa-materialization.md) for the full pinned integration corpus. Include the exact command, platform and outcome; a test that did not run is not a pass.
4. For media changes, attach only original or redistributable examples. Show actual decoded frames, timestamps and any remaining visual defects. For performance, compare identical inputs and report hardware, time and memory.
5. Update the documentation and limitations together with the feature. Regenerate the root `SHA256SUMS` from the exact tracked source tree, excluding the manifest itself; verify coverage and hashes before submitting.

Use the [security policy](SECURITY.md) for sensitive reports instead of public issues. Don't include credentials, private files or unauthorized media. Contributions must be compatible with the repository's [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE) licensing; identify any additional third-party obligations.

## Review standard

A passing CI run is necessary evidence but not a substitute for review. Keep unfinished work as a draft. Distinguish locally tested code, independently verified results and published releases.

## По-русски

Работайте в отдельной ветке, добавляйте проверяемые тесты и указывайте точную версию, реальные команды и результат. Визуальные изменения сопровождайте кадрами из итогового рендера, не обложками. Не публикуйте личные данные и закрытые материалы. [Инструкция на русском](README.ru.md) · [Критерии качества](docs/quality.md).

[Kayze + Codex](CONTRIBUTORS.md)
