"""Settings, all from environment variables so no secret ever lives in the repo.

With no AI_API_KEY the app runs in mock mode: transcription is simulated from a
demo note or typed text, structuring uses the rule-based fallback, and the cost
meter shows what the job would have cost at the configured prices.
"""
import os

AI_API_KEY = os.getenv("AI_API_KEY", "")
# Any OpenAI-compatible endpoint works here (Scaleway, Groq, a self-hosted
# vLLM or faster-whisper server), which is what keeps the models swappable.
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.scaleway.ai/v1")
STT_BASE_URL = os.getenv("STT_BASE_URL", AI_BASE_URL)
STT_API_KEY = os.getenv("STT_API_KEY", AI_API_KEY)
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3")
# Empty = let Whisper detect the language. Set to "sv" for the Swedish pilot.
STT_LANGUAGE = os.getenv("STT_LANGUAGE", "")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3.6-35b-a3b")
# Reads equipment photos (app/photos.py). Qwen 3.6 is the same model that
# structures notes and takes images on Scaleway; mistral-small-3.2-24b-instruct-2506
# is the other serverless vision model there worth trying.
VISION_MODEL = os.getenv("VISION_MODEL", LLM_MODEL)

# Prices used by the cost meter (EUR, Scaleway list prices, Dec 2026).
STT_EUR_PER_MIN = float(os.getenv("STT_EUR_PER_MIN", "0.003"))
LLM_EUR_PER_M_IN = float(os.getenv("LLM_EUR_PER_M_IN", "0.25"))
LLM_EUR_PER_M_OUT = float(os.getenv("LLM_EUR_PER_M_OUT", "1.50"))
VISION_EUR_PER_M_IN = float(os.getenv("VISION_EUR_PER_M_IN", str(LLM_EUR_PER_M_IN)))
VISION_EUR_PER_M_OUT = float(os.getenv("VISION_EUR_PER_M_OUT", str(LLM_EUR_PER_M_OUT)))
SEK_PER_EUR = float(os.getenv("SEK_PER_EUR", "11.0"))

MOCK = not AI_API_KEY

# Matching knobs (see app/matching.py).
SIMILAR_K = int(os.getenv("SIMILAR_K", "25"))
ASK_THRESHOLD = float(os.getenv("ASK_THRESHOLD", "0.10"))   # chosen by Verdan, 10 Dec: one to two questions per job, depending on the test set
MAX_QUESTIONS = int(os.getenv("MAX_QUESTIONS", "3"))

# Improvements from the realistic-data round. Each can be switched off to
# measure what it adds (README, "What lifts the catch rate"). The three MATCH_
# signals are OFF: at the same number of questions per job they caught fewer
# misses than simply lowering ASK_THRESHOLD, so they are kept only to re-test.
def _flag(name: str, default: str = "1") -> bool:
    return os.getenv(name, default) not in ("0", "false", "no", "")


PARSE_CLOCK = _flag("PARSE_CLOCK")        # "from quarter past eight to half eleven" -> hours
PARSE_SLANG = _flag("PARSE_SLANG")        # trade slang, a bare "gas", oil by the litre, out-of-hours
PARSE_ASIDES = _flag("PARSE_ASIDES")      # "the fan on the other unit sounds rough" is not work done
MATCH_BASE_RATE = _flag("MATCH_BASE_RATE", "0")  # how often similar jobs bill it x how often people forget it
MATCH_TOGETHER = _flag("MATCH_TOGETHER", "0")    # items that go together across all past invoices
MATCH_DEPOT = _flag("MATCH_DEPOT", "0")          # a part swapped or oil changed: ask about the depot
# Learning from past yes/no answers (app/matching.py). PRIOR is how many
# answers the similar-jobs estimate is worth.
LEARN_FROM_ANSWERS = os.getenv("LEARN_FROM_ANSWERS", "1") == "1"
ANSWER_PRIOR = float(os.getenv("ANSWER_PRIOR", "10"))

# Protection for a public link (see app/main.py, guard()).
# DEMO_KEY: when set, every change (new job, answer, edit, approve, reset) needs
# the key. Open the link once as https://<host>/?key=<DEMO_KEY> on each device;
# a cookie remembers it, so the screens need no change. Viewing stays open.
DEMO_KEY = os.getenv("DEMO_KEY", "")
# Hard ceiling on paid AI calls per instance per day, in SEK at the prices
# above. When it is used up, notes are structured by the free rules and voice
# is refused with a request to type. 20 SEK is several hundred demo jobs.
AI_BUDGET_SEK_PER_DAY = float(os.getenv("AI_BUDGET_SEK_PER_DAY", "20"))

# Photos (app/photos.py). KEEP_PHOTOS=0 keeps only what was read off a photo,
# never the image itself: for customers who allow photos for the job but not
# on file. NO_PHOTO_SITES lists sites that ban cameras (comma-separated ids);
# the manager can also switch photos off per site in the app.
KEEP_PHOTOS = _flag("KEEP_PHOTOS")
NO_PHOTO_SITES = {s.strip() for s in os.getenv("NO_PHOTO_SITES", "").split(",") if s.strip()}
MAX_PHOTOS_PER_JOB = int(os.getenv("MAX_PHOTOS_PER_JOB", "4"))
