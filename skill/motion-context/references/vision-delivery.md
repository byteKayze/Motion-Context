# Vision capability and full-resolution evidence

The MCP is the deterministic input/measurement/render layer, not a vision model by itself. A client's ability to accept a tool-result image and a model's ability to interpret it are distinct.

## Capability modes
- **Video-capable model**: supply local authorized actual video intervals using its documented video interface. Limit each request by duration/pixels/capability and retain original PTS separately; if the model resamples, point its observations back to actual timestamps and check them. Don't assert model-returned timing as measurement.
- **Image-capable model**: send individually decoded PNG/JPEG frames with precise timestamp and frame index, in ordered bounded batches. Supply representative frame at native resolution on demand; prefer at least a useful 720px long edge where source and context allow, preserve aspect ratio and disclose scaling. Never create a postage-stamp grid as analytical evidence. Supply high-resolution crops of region of interest with source coordinates (keep original frame link), especially typography/masks.
- **Text-only client/model**: provide structured facts, exact timing, motion/scene candidate metrics, allowed OCR or locally produced descriptive observations. Require optional local vision or a human for perceptual claims; no declaration that the model saw the video.
- **Unavailable**: retain source identity and access error, do not bypass, do not hallucinate observations.

Return MCP image content for bounded individual images if supported; use resources for larger local media and an indexed structured/plain JSON summary to associate exact source hash, PTS, dimensions, and each visual item. Tool support is negotiated/discovered; no client-independent promise that video MIME is interpreted. Prefer bounded lazy retrieval over dumping all frames or audio into context. Source data must stay local unless the user approves an external inference destination.

## Optional local multimodal complement (research candidates, not installed or tested)
- SmolVLM2-256M or 500M Video-Instruct (Apache-2.0) is resource-constrained baseline, 2.2B for richer understanding. Author reports ~1.38GB GPU RAM for 256M, ~5.2GB for 2.2B video inference, not an assurance for all inputs or actual local measurements. https://huggingface.co/HuggingFaceTB/SmolVLM2-256M-Video-Instruct and https://huggingface.co/HuggingFaceTB/SmolVLM2-2.2B-Instruct
- Qwen3-VL provides a local video-capable path with dynamic sampling/resize/pixel controls; choose a concrete compatible checkpoint and verify its own license/hardware needs. https://github.com/QwenLM/Qwen3-VL and https://github.com/QwenLM/Qwen3-VL/tree/main/qwen-vl-utils
- llama.cpp libmtmd offers local multimodal integration; exact selected client/model combination may differ in image/video/audio support. https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md
- MCP official tool image/resource conventions: https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2025-11-25/server/tools.mdx

Select optional capability only after measuring on identical original synthetic fixtures and authorized references. Assess correct temporal ordering, tiny-text legibility, distinguishing hold from flash/cut, no fabricated audio/objects, elapsed time, memory, and explicit abstention on unknown. Compare with deterministic PTS ground truth. Never advertise a model's author benchmark as an actual local run. Keep core independent of heavyweight model dependencies.
