"""Estimated list prices in USD, used for the ai_calls log and the README cost table.

These are estimates for monitoring, not billing. Update when providers change prices
(checked Dec 2026: Gemini ~$0.034-0.045 per 1K image, $0.0504 per 2K; fal Kontext Pro $0.04 per image;
Replicate BiRefNet on an L40S, ~2-3 s per run).
"""

GEMINI_IMAGE_USD = {"1K": 0.045, "2K": 0.0504}  # upper end of the reported 1K range
FAL_KONTEXT_PRO_USD = 0.04
REPLICATE_BIREFNET_USD = 0.003  # ~3 s on L40S
MOCK_USD = 0.0

# Video director and voice-over. Estimates only: Google's pricing page could not be read from the build
# environment, so these are placeholders to be checked before launch (the ai_calls log uses them).
GEMINI_TEXT_LITE_USD_PER_CALL = 0.0005  # ~2k tokens in, ~1.5k out on a flash-lite model
GEMINI_TTS_USD_PER_CHAR = 0.00002  # ~ $0.002 for a 100-character voice-over line
