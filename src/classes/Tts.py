"""
TTS Module - Uses KittenTTS as primary (local, fast, free) with Deepgram and Edge TTS as fallbacks.
KittenTTS provides 8 built-in voices perfect for storytelling without API costs.
Enhanced voice matching for emotional story content.
"""

import os
import requests
import edge_tts
import asyncio

from config import ROOT_DIR, get_tts_voice

# Try to import KittenTTS (optional dependency)
try:
    from kittentts import KittenTTS
    import soundfile as sf

    KITTENTTS_AVAILABLE = True
except ImportError:
    KITTENTTS_AVAILABLE = False
    print(
        "[TTS] KittenTTS not installed. Install with: pip install https://github.com/KittenML/KittenTTS/releases/download/0.8.1/kittentts-0.8.1-py3-none-any.whl"
    )

# KittenTTS voice mapping based on mood
# 8 voices: Bella, Jasper, Luna, Bruno, Rosie, Hugo, Kiki, Leo
KITTEN_VOICES = {
    # Female voices - softer, emotional
    "sad": "Rosie",  # Soft, empathetic, perfect for grief/loss
    "grief": "Rosie",  # Deep emotional resonance
    "hopeful": "Luna",  # Warm, uplifting, encouraging
    "peaceful": "Bella",  # Calm, soothing, meditative
    "nostalgic": "Rosie",  # Wistful, reflective
    "romantic": "Luna",  # Warm, affectionate
    "gentle": "Bella",  # Soft, tender
    "joyful": "Kiki",  # Bright, cheerful
    # Male voices - strong, dramatic, mysterious
    "dramatic": "Bruno",  # Strong, expressive, theatrical
    "triumphant": "Leo",  # Confident, victorious
    "tense": "Jasper",  # Deep, serious, suspenseful
    "mysterious": "Hugo",  # Deep, intriguing, enigmatic
    "eerie": "Jasper",  # Unsettling mystery
    "inspiring": "Leo",  # Confident, motivational
    "angry": "Bruno",  # Strong, forceful
    "fearful": "Jasper",  # Neutral but tense
    # Weird/Trippy - distinctive character voices
    "weird": "Hugo",  # Deep, otherworldly quality
    "trippy": "Jasper",  # Altered perception suitable
    "neutral": "Jasper",  # Clear, balanced, documentary-style
    "default": "Luna",  # Default warm, friendly voice
}

# KittenTTS model sizes (user can configure)
KITTEN_MODELS = {
    "mini": "KittenML/kitten-tts-mini-0.8",  # 80M - highest quality
    "micro": "KittenML/kitten-tts-micro-0.8",  # 40M - balanced
    "nano": "KittenML/kitten-tts-nano-0.8",  # 15M - fastest
}

# Deepgram Aura-2 voice mapping (fallback)
DEEPGRAM_VOICES = {
    # Highly emotional voices for storytelling
    "sad": "aura-2-thalia-en",
    "grief": "aura-2-thalia-en",
    "hopeful": "aura-2-asteria-en",
    "triumphant": "aura-2-athena-en",
    "dramatic": "aura-2-andromeda-en",
    "tense": "aura-2-orion-en",
    "neutral": "aura-2-luna-en",
    "peaceful": "aura-2-stella-en",
    "mysterious": "aura-2-orion-en",
    "eerie": "aura-2-orion-en",
    "inspiring": "aura-2-athena-en",
    "nostalgic": "aura-2-thalia-en",
    "romantic": "aura-2-asteria-en",
    "fearful": "aura-2-luna-en",
    "angry": "aura-2-andromeda-en",
    "joyful": "aura-2-asteria-en",
    "gentle": "aura-2-thalia-en",
    "weird": "aura-2-orion-en",
    "trippy": "aura-2-orion-en",
    "default": "aura-2-asteria-en",
}

# Enhanced mood keywords with emotional intensity scoring
MOOD_KEYWORDS = {
    "sad": {
        "words": [
            "sad",
            "grief",
            "loss",
            "cry",
            "tears",
            "mourning",
            "death",
            "died",
            "alone",
            "pain",
            "sorrow",
            "heartbreak",
            "heartbroken",
            "suffering",
            "melancholy",
            "devastated",
            "tragic",
        ],
        "weight": 2.0,  # High priority - sadness is core to many stories
    },
    "grief": {
        "words": [
            "funeral",
            "buried",
            "grief",
            "mourning",
            "departed",
            "never see again",
            "final goodbye",
        ],
        "weight": 2.5,  # Highest priority - specific deep grief
    },
    "hopeful": {
        "words": [
            "hope",
            "hopeful",
            "better days",
            "light at the end",
            "miracle",
            "prayer answered",
            "wishing",
        ],
        "weight": 1.5,
    },
    "triumphant": {
        "words": [
            "victory",
            "won",
            "succeeded",
            "achieved",
            "dream come true",
            "against all odds",
            "victorious",
            "champion",
        ],
        "weight": 1.8,
    },
    "dramatic": {
        "words": [
            "suddenly",
            "shocking",
            "unbelievable",
            "impossible",
            "miracle",
            "dramatic",
            "intense",
            "struggle",
            "conflict",
            "battle",
            "fight",
            "war",
            "survival",
        ],
        "weight": 1.5,
    },
    "tense": {
        "words": [
            "danger",
            "hiding",
            "running",
            "chase",
            "escape",
            "trapped",
            "cornered",
            "nowhere to run",
            "critical moment",
        ],
        "weight": 1.6,
    },
    "mysterious": {
        "words": [
            "mystery",
            "secret",
            "unknown",
            "shadow",
            "whisper",
            "hidden",
            "disappeared",
            "vanished",
            "unexplained",
        ],
        "weight": 1.4,
    },
    "eerie": {
        "words": [
            "ghost",
            "haunted",
            "possessed",
            "supernatural",
            "possession",
            "evil",
            "demonic",
            "unholy",
            "cemetery",
        ],
        "weight": 1.7,
    },
    "inspiring": {
        "words": [
            "inspire",
            "overcome",
            "strength",
            "courage",
            "brave",
            "never give up",
            "perseverance",
            "determination",
        ],
        "weight": 1.5,
    },
    "nostalgic": {
        "words": [
            "remember",
            "childhood",
            "years ago",
            "used to be",
            "memories",
            "flashback",
            "those were the days",
        ],
        "weight": 1.3,
    },
    "peaceful": {
        "words": [
            "peace",
            "calm",
            "serene",
            "tranquil",
            "quiet",
            "stillness",
            "harmony",
            "meditation",
            "zen",
        ],
        "weight": 1.2,
    },
    "romantic": {
        "words": [
            "love",
            "loved",
            "heart",
            "beloved",
            "soulmate",
            "eternal love",
            "passion",
            "romance",
        ],
        "weight": 1.4,
    },
    "angry": {
        "words": [
            "furious",
            "rage",
            "angry",
            "betrayed",
            "revenge",
            "vengeance",
            "outraged",
            "screamed",
        ],
        "weight": 1.5,
    },
    "joyful": {
        "words": [
            "joy",
            "happy",
            "celebration",
            "laughter",
            "smiling",
            "blessed",
            "grateful",
            "thankful",
        ],
        "weight": 1.3,
    },
}

# Edge TTS fallback voices
EDGE_VOICES = {
    "Jasper": "en-US-GuyNeural",
    "Jenny": "en-US-JennyNeural",
    "Aria": "en-US-AriaNeural",
    "Guy": "en-US-GuyNeural",
    "Davis": "en-US-AndrewNeural",
    "Andrew": "en-US-AndrewNeural",
    "Brian": "en-US-BrianNeural",
    "Emma": "en-US-EmmaNeural",
    "Ava": "en-US-AvaNeural",
    "Ana": "en-US-AnaNeural",
}

DEFAULT_EDGE_VOICE = "en-US-GuyNeural"


def _load_tts_config() -> dict:
    """Load TTS configuration from config.json."""
    import json

    with open(os.path.join(ROOT_DIR, "config.json"), "r") as file:
        config = json.load(file)
    return config.get("tts", {})


class TTS:
    def __init__(self) -> None:
        """
        Initialize TTS with KittenTTS as primary, Deepgram and Edge TTS as fallbacks.
        KittenTTS is local, fast, and free - perfect for automated content creation.
        """
        self._config = _load_tts_config()
        self._provider = self._config.get(
            "provider", "kittentts"
        )  # Default to KittenTTS
        self._api_key = self._config.get("api_key", "")
        self._voice_mapping = self._config.get("voice_mapping", KITTEN_VOICES)
        self._auto_detect_mood = self._config.get("auto_detect_mood", True)

        # KittenTTS model selection (mini/micro/nano)
        self._kitten_model = self._config.get(
            "kitten_model", "mini"
        )  # Default to highest quality
        self._kitten_tts = None  # Lazy initialization

        # Edge TTS fallback settings
        edge_voice = get_tts_voice()
        self._edge_voice = EDGE_VOICES.get(edge_voice, DEFAULT_EDGE_VOICE)

    def _init_kitten(self):
        """Lazy initialization of KittenTTS model."""
        if self._kitten_tts is None and KITTENTTS_AVAILABLE:
            model_name = KITTEN_MODELS.get(self._kitten_model, KITTEN_MODELS["mini"])
            print(f"[TTS] Loading KittenTTS model: {model_name}...")
            try:
                self._kitten_tts = KittenTTS(model_name)
                print(f"[TTS] KittenTTS loaded successfully!")
                print(f"[TTS] Available voices: {self._kitten_tts.available_voices}")
            except Exception as e:
                print(f"[TTS] Failed to load KittenTTS: {e}")
                self._kitten_tts = None
        return self._kitten_tts is not None

    def _get_kitten_voice(self, mood: str) -> str:
        """Get KittenTTS voice for mood."""
        return KITTEN_VOICES.get(mood, KITTEN_VOICES.get("default", "Luna"))

    def _synthesize_kitten(self, text: str, output_file: str, mood: str = None) -> str:
        """
        Synthesize using KittenTTS (local, fast, free).

        Args:
            text: Text to synthesize
            output_file: Output file path
            mood: Optional mood override

        Returns:
            Path to audio file
        """
        if not self._init_kitten():
            raise RuntimeError("KittenTTS not available")

        voice = self._get_kitten_voice(mood) if mood else "Luna"
        print(f"[TTS] Using KittenTTS voice: {voice} (mood: {mood or 'default'})")

        try:
            # Generate audio
            audio = self._kitten_tts.generate(
                text=text,
                voice=voice,
                speed=1.0,
                clean_text=True,  # Auto-preprocess numbers/symbols
            )

            # Save to file
            sf.write(output_file, audio, 24000)
            print(f"[TTS] KittenTTS synthesis complete: {output_file}")
            return output_file

        except Exception as e:
            raise RuntimeError(f"KittenTTS synthesis failed: {e}")

    def analyze_mood(self, text: str) -> str:
        """
        Analyze text to determine emotional mood for voice selection.
        Uses weighted scoring to prioritize stronger emotional signals.

        Args:
            text: Script or story text to analyze

        Returns:
            Detected mood for voice selection
        """
        text_lower = text.lower()

        # Score each mood based on keyword matches
        mood_scores = {}

        for mood, data in MOOD_KEYWORDS.items():
            score = 0
            words = data["words"]
            weight = data["weight"]

            for word in words:
                if word in text_lower:
                    # Longer words get higher scores (more specific)
                    score += len(word) * weight

            if score > 0:
                mood_scores[mood] = score

        # Return the mood with highest score, or default
        if mood_scores:
            best_mood = max(mood_scores, key=mood_scores.get)
            print(
                f"[TTS] Detected mood: {best_mood} (score: {mood_scores[best_mood]:.1f})"
            )
            return best_mood

        return "default"

    def _get_deepgram_voice(self, mood: str) -> str:
        """Get Deepgram voice for mood."""
        return self._voice_mapping.get(
            mood, self._voice_mapping.get("default", "aura-2-asteria-en")
        )

    def _synthesize_deepgram(
        self, text: str, output_file: str, mood: str = None
    ) -> str:
        """
        Synthesize using Deepgram Aura-2 API.

        Args:
            text: Text to synthesize
            output_file: Output file path
            mood: Optional mood override

        Returns:
            Path to audio file
        """
        if not self._api_key:
            raise ValueError("Deepgram API key not configured")

        voice = (
            self._get_deepgram_voice(mood)
            if mood
            else self._voice_mapping.get("default")
        )

        url = "https://api.deepgram.com/v1/speak"
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        params = {
            "model": voice,
        }
        payload = {
            "text": text,
        }

        try:
            response = requests.post(
                url,
                headers=headers,
                params=params,
                json=payload,
                timeout=60,
                stream=True,
            )
            response.raise_for_status()

            # Save audio stream
            with open(output_file, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

            return output_file

        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Deepgram API request failed: {e}")

    async def _synthesize_edge_async(self, text: str, output_file: str) -> str:
        """Async synthesis using Edge TTS (fallback)."""
        communicate = edge_tts.Communicate(
            text=text, voice=self._edge_voice, rate="+0%", volume="+0%"
        )
        await communicate.save(output_file)
        return output_file

    def synthesize(self, text: str, output_file: str = None) -> str:
        """
        Synthesize text to speech using Deepgram (primary) with Edge fallback.

        Args:
            text: Text to synthesize
            output_file: Output file path (default: .mp/audio.wav)

        Returns:
            Path to generated audio file
        """
        if output_file is None:
            output_file = os.path.join(ROOT_DIR, ".mp", "audio.wav")

        os.makedirs(os.path.dirname(output_file), exist_ok=True)

        # Try KittenTTS first (local, fast, free)
        if KITTENTTS_AVAILABLE:
            try:
                mood = None
                if self._auto_detect_mood:
                    mood = self.analyze_mood(text)
                    print(f"[TTS] Detected mood: {mood}")

                print(f"[TTS] Using KittenTTS (local, fast, free)...")
                return self._synthesize_kitten(text, output_file, mood)

            except Exception as e:
                print(f"[TTS] KittenTTS failed: {e}")
                print("[TTS] Falling back to Deepgram...")
        else:
            print("[TTS] KittenTTS not available, trying Deepgram...")

        # Try Deepgram as fallback
        if self._api_key:
            try:
                mood = None
                if self._auto_detect_mood:
                    mood = self.analyze_mood(text)
                    print(f"[TTS] Detected mood: {mood}")

                print(f"[TTS] Using Deepgram Aura-2 for natural voice synthesis...")
                return self._synthesize_deepgram(text, output_file, mood)

            except Exception as e:
                print(f"[TTS] Deepgram failed: {e}")
                print("[TTS] Falling back to Edge TTS...")
        else:
            print("[TTS] Deepgram API key not configured, using Edge TTS...")

        # Final fallback to Edge TTS
        print(f"[TTS] Using Edge TTS (voice: {self._edge_voice})")
        asyncio.run(self._synthesize_edge_async(text, output_file))
        return output_file


# Backward compatibility
def synthesize_speech(text: str, output_file: str = None) -> str:
    """Convenience function for one-off synthesis."""
    tts = TTS()
    return tts.synthesize(text, output_file)
