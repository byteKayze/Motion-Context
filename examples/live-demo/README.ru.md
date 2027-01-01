# Как работает Motion Context вживую

> Полные фикстуры и доказательства демонстрации сохранены в [зафиксированном QA snapshot](https://github.com/byteKayze/Motion-Context/tree/c96e6652a335709df6913a94c25dd7236f19bd2e). Для полного воспроизведения используйте эту ревизию, компактное видео осталось в пользовательской ветке.

[English](README.md) · [Репозиторий](../../README.ru.md)

**Это реальный MCP-клиент, а не видео с выдуманным интерфейсом.** Он отправляет запросы локальному Rust-серверу, получает настоящие кадры и измерения, проверяет гипотезы своей модели и рендерит редактируемый JSON. Для запуска демо не нужны API-ключи, внешний сервис или скачивание модели.

## Один запуск

Установи Rust 1.101+, Python 3 и FFmpeg/ffprobe с H.264 и PNG. Из корня репозитория:

```sh
cargo build --release --locked && python3 examples/live-demo/run_demo.py --output motion-demo-output
```

Если Rust-бинарник уже собран, достаточно второй команды. Каталог вывода должен быть новым: исходники и предыдущие результаты не перезаписываются. Сборка может скачивать зависимости Cargo, само демо работает локально. Проверено на Linux; полноценный запуск на Windows/macOS ещё не подтверждён.

## Что увидишь

1. **Подключение.** 20 реальных MCP-инструментов версии 0.2.0-alpha.5.
2. **Анализ SPROCKET.** 720×1280, 60fps, 450 действительных кадров за 7,5 секунды. MCP возвращает полноразмерный PNG с исходным PTS 2,7с, последовательные реальные кадры, native SHA-256 и измерения RGB/яркости. Все 450 исходных PTS отдельно проверены через ffprobe.
3. **Собственная обученная MotionOwn RGB v5.** Шесть заранее размеченных оригинальных примеров: две ошибки показаны прямо в результате, а не скрыты.
4. **Звук.** Замер оригинальных Foley-эффектов: −23,5 LUFS / −3,2 dBTP за весь ролик.
5. **Редактирование и рендер.** В исходном примере меняем FPS и финальную Y-координату круга; получаем настоящий 640×360 MP4, 30 fps, 60 кадров. Все PTS проверены независимо, звука нет, повторное создание того же имени отклоняется.

<img src="https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/detail-00.png" width="300" alt="Настоящий PNG, полученный через MCP на PTS 2,7 секунды">

Это исходный кадр, декодированный из оригинального SPROCKET, а не новая генерация. Последовательные PTS окна в 1с: 1,000000 / 1,016667 / 1,033333 / 1,050000. В этих четырёх кадрах 0 точных соседних дублей по native SHA-256.

### Реальный результат модели

| Сцена | Ожидалось | Получили |
|---|---|---|
| Панорама вправо | global_translation | global_translation |
| Панорама вверх | global_translation | global_translation |
| Движение затвора | local_motion | **hold — ошибка** |
| Статика | hold | hold |
| Смешанное движение | unknown | **global_translation — ошибка** |
| Противоположные ролики | unknown | unknown |

Выбранная заранее область carrier [0,205,360,435] даёт global_translation внутри crop. Это не результат для всего кадра, не определение направления и не универсальное распознавание видео. Оставляем требование ручной проверки каждой гипотезы.

### Редактируемый результат

[JSON-план](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/editable-demo-plan.json) → [скачать действительный 2-секундный MP4](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/edited-tween.mp4).

![Фактический кадр нового рендера в 1,5 секунды](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/edited-frame-00.png)

Минималистичная геометрия здесь специально прозрачна для проверки рендера. Более сложный художественно-технический пример — [SPROCKET V3 с UV-лентой, слоями и оригинальным Foley](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/README.md).

[Полный консольный вывод](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/console.txt) · [Результаты 18 запросов в JSON](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/demo-receipt.json) · [Контрольные суммы](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/live-demo/evidence/MANIFEST.sha256).

На записанных примерах работала версия 0.2.0-alpha.5. Это специализированный локальный набор инструментов, а не обещание заменить видеоредактор или модель, понимающую любой ролик.
