# Fix for Pillow >= 10.0.0 compatibility (ANTIALIAS was removed)
# This MUST run before any moviepy imports
try:
    from PIL import Image

    if not hasattr(Image, "ANTIALIAS"):
        Image.ANTIALIAS = Image.LANCZOS
        print("[PIL FIX] Image.ANTIALIAS aliased to Image.LANCZOS")
except ImportError:
    pass

import re
import base64
import json
import time
import os
import requests
import assemblyai as aai

from utils import *
from cache import *
from .Tts import TTS
from llm_provider import generate_text
from config import *
from status import *
from uuid import uuid4
from constants import *
from typing import Any, List

try:
    from moviepy.editor import (
        AudioFileClip,
        CompositeAudioClip,
        CompositeVideoClip,
        ImageClip,
        TextClip,
        concatenate_videoclips,
    )
    from moviepy.video.fx.all import crop
    from moviepy.audio.fx import all as afx
except ImportError:
    from moviepy import (
        AudioFileClip,
        CompositeAudioClip,
        CompositeVideoClip,
        ImageClip,
        TextClip,
        concatenate_videoclips,
    )
    from moviepy.audio.fx import MultiplyVolume
    from moviepy.video.fx import Crop

    class _AfxCompat:
        @staticmethod
        def volumex(factor: float):
            return MultiplyVolume(factor)

    afx = _AfxCompat()

    def crop(clip, **kwargs):
        if hasattr(clip, "cropped"):
            return clip.cropped(**kwargs)
        return clip.with_effects([Crop(**kwargs)])


from termcolor import colored
from selenium_firefox import *
from selenium import webdriver

try:
    from moviepy.config import change_settings
except ImportError:

    def change_settings(_settings):
        return None


from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.firefox.options import Options
from moviepy.video.tools.subtitles import SubtitlesClip
from webdriver_manager.firefox import GeckoDriverManager
from datetime import datetime

# Cache for geckodriver service (avoid downloading every time in cron)
_geckodriver_service = None


def _with_fps(clip, fps: int):
    if hasattr(clip, "set_fps"):
        return clip.set_fps(fps)
    if hasattr(clip, "with_fps"):
        return clip.with_fps(fps)
    return clip


def _with_duration(clip, duration: float):
    if hasattr(clip, "set_duration"):
        return clip.set_duration(duration)
    if hasattr(clip, "with_duration"):
        return clip.with_duration(duration)
    clip.duration = duration
    return clip


def _with_audio(clip, audio):
    if hasattr(clip, "set_audio"):
        return clip.set_audio(audio)
    if hasattr(clip, "with_audio"):
        return clip.with_audio(audio)
    return clip


def _with_position(clip, position):
    if hasattr(clip, "set_pos"):
        return clip.set_pos(position)
    if hasattr(clip, "set_position"):
        return clip.set_position(position)
    if hasattr(clip, "with_position"):
        return clip.with_position(position)
    return clip


def _resize_clip(clip, size):
    if hasattr(clip, "resize"):
        return clip.resize(size)
    if hasattr(clip, "resized"):
        return clip.resized(new_size=size)
    return clip


def _apply_volume(clip, factor: float):
    if hasattr(clip, "fx"):
        return clip.fx(afx.volumex, factor)
    if hasattr(clip, "with_effects"):
        return clip.with_effects([afx.volumex(factor)])
    return clip


def get_cached_geckodriver():
    """Get or create cached geckodriver service to avoid network calls"""
    global _geckodriver_service
    if _geckodriver_service is None:
        driver_path = GeckoDriverManager().install()
        _geckodriver_service = Service(driver_path)
    return _geckodriver_service


def _visibility_text(element: Any) -> str:
    values = [
        getattr(element, "text", ""),
        element.get_attribute("aria-label"),
        element.get_attribute("name"),
        element.get_attribute("innerText"),
    ]
    return " ".join(str(value).strip() for value in values if value).lower()


def _select_visibility_option(radio_buttons: list[Any], desired_visibility: str) -> str:
    normalized = desired_visibility.strip().lower()
    synonyms = {
        "public": {"public"},
        "unlisted": {"unlisted"},
        "private": {"private"},
    }

    for button in radio_buttons:
        button_text = _visibility_text(button)
        if any(
            token in button_text for token in synonyms.get(normalized, {normalized})
        ):
            button.click()
            return normalized

    fallback_indexes = {"public": 0, "private": 1, "unlisted": 2}
    fallback_index = fallback_indexes.get(normalized)
    if fallback_index is not None and len(radio_buttons) > fallback_index:
        radio_buttons[fallback_index].click()
        return normalized

    if radio_buttons:
        radio_buttons[0].click()
    return "unknown"


# Set ImageMagick Path
change_settings({"IMAGEMAGICK_BINARY": get_imagemagick_path()})


class YouTube:
    """
    Class for YouTube Automation.

    Steps to create a YouTube Short:
    1. Generate a topic [DONE]
    2. Generate a script [DONE]
    3. Generate metadata (Title, Description, Tags) [DONE]
    4. Generate AI Image Prompts [DONE]
    4. Generate Images based on generated Prompts [DONE]
    5. Convert Text-to-Speech [DONE]
    6. Show images each for n seconds, n: Duration of TTS / Amount of images [DONE]
    7. Combine Concatenated Images with the Text-to-Speech [DONE]
    """

    def __init__(
        self,
        account_uuid: str,
        account_nickname: str,
        fp_profile_path: str,
        niche: str,
        language: str,
    ) -> None:
        """
        Constructor for YouTube Class.

        Args:
            account_uuid (str): The unique identifier for the YouTube account.
            account_nickname (str): The nickname for the YouTube account.
            fp_profile_path (str): Path to the firefox profile that is logged into the specificed YouTube Account.
            niche (str): The niche of the provided YouTube Channel.
            language (str): The language of the Automation.

        Returns:
            None
        """
        self._account_uuid: str = account_uuid
        self._account_nickname: str = account_nickname
        self._fp_profile_path: str = fp_profile_path
        self._niche: str = niche
        self._language: str = language
        self.publish_visibility: str = get_youtube_publish_visibility()

        self.images = []

        # Initialize the Firefox profile
        self.options: Options = Options()

        # Set headless state of browser
        if get_headless():
            self.options.add_argument("--headless")

        if not os.path.isdir(self._fp_profile_path):
            raise ValueError(
                f"Firefox profile path does not exist or is not a directory: {self._fp_profile_path}"
            )

        self.options.add_argument("-profile")
        self.options.add_argument(self._fp_profile_path)

        # Set the service (cached to avoid network calls)
        self.service: Service = get_cached_geckodriver()

        # Initialize the browser
        self.browser: webdriver.Firefox = webdriver.Firefox(
            service=self.service, options=self.options
        )

    @property
    def niche(self) -> str:
        """
        Getter Method for the niche.

        Returns:
            niche (str): The niche
        """
        return self._niche

    @property
    def language(self) -> str:
        """
        Getter Method for the language to use.

        Returns:
            language (str): The language
        """
        return self._language

    def generate_response(self, prompt: str, model_name: str = None) -> str:
        """
        Generates an LLM Response based on a prompt and the user-provided model.

        Args:
            prompt (str): The prompt to use in the text generation.

        Returns:
            response (str): The generated AI Repsonse.
        """
        return generate_text(prompt, model_name=model_name)

    def generate_topic(self) -> str:
        """
        Generates a topic based on the YouTube Channel niche.

        Returns:
            topic (str): The generated topic.
        """
        completion = self.generate_response(
            f"Please generate a specific video idea that takes about the following topic: {self.niche}. Make it exactly one sentence. Only return the topic, nothing else."
        )

        if not completion:
            error("Failed to generate Topic.")

        self.subject = completion

        return completion

    def generate_script(self) -> str:
        """
        Generate a script for a video, depending on the subject of the video, the number of paragraphs, and the AI model.

        Returns:
            script (str): The script of the video.
        """
        sentence_length = get_script_sentence_length()
        prompt = f"""
        Generate a script for a video in {sentence_length} sentences, depending on the subject of the video.

        The script is to be returned as a string with the specified number of paragraphs.

        Here is an example of a string:
        "This is an example string."

        Do not under any circumstance reference this prompt in your response.

        Get straight to the point, don't start with unnecessary things like, "welcome to this video".

        Obviously, the script should be related to the subject of the video.
        
        YOU MUST NOT EXCEED THE {sentence_length} SENTENCES LIMIT. MAKE SURE THE {sentence_length} SENTENCES ARE SHORT.
        YOU MUST NOT INCLUDE ANY TYPE OF MARKDOWN OR FORMATTING IN THE SCRIPT, NEVER USE A TITLE.
        YOU MUST WRITE THE SCRIPT IN THE LANGUAGE SPECIFIED IN [LANGUAGE].
        ONLY RETURN THE RAW CONTENT OF THE SCRIPT. DO NOT INCLUDE "VOICEOVER", "NARRATOR" OR SIMILAR INDICATORS OF WHAT SHOULD BE SPOKEN AT THE BEGINNING OF EACH PARAGRAPH OR LINE. YOU MUST NOT MENTION THE PROMPT, OR ANYTHING ABOUT THE SCRIPT ITSELF. ALSO, NEVER TALK ABOUT THE AMOUNT OF PARAGRAPHS OR LINES. JUST WRITE THE SCRIPT
        
        Subject: {self.subject}
        Language: {self.language}
        """
        completion = self.generate_response(prompt)

        # Apply regex to remove *
        completion = re.sub(r"\*", "", completion)

        if not completion:
            error("The generated script is empty.")
            return

        if len(completion) > 5000:
            if get_verbose():
                warning("Generated Script is too long. Retrying...")
            return self.generate_script()

        self.script = completion

        return completion

    def generate_metadata(self) -> dict:
        """
        Generates Video metadata for the to-be-uploaded YouTube Short (Title, Description).

        Returns:
            metadata (dict): The generated metadata.
        """
        title = self.generate_response(
            f"Please generate a YouTube Video Title for the following subject, including hashtags: {self.subject}. Only return the title, nothing else. Limit the title under 100 characters."
        )

        if len(title) > 100:
            if get_verbose():
                warning("Generated Title is too long. Retrying...")
            return self.generate_metadata()

        description = self.generate_response(
            f"Please generate a YouTube Video Description for the following script: {self.script}. Only return the description, nothing else."
        )

        self.metadata = {"title": title, "description": description}

        return self.metadata

    def generate_prompts(self) -> List[str]:
        """
        Generates AI Image Prompts based on the provided Video Script.

        Returns:
            image_prompts (List[str]): Generated List of image prompts.
        """
        # Calculate reasonable number of prompts (1 per ~50 chars, min 3, max 8)
        script_len = len(self.script)
        n_prompts = min(max(int(script_len / 50), 3), 8)

        if get_verbose():
            info(
                f" => Generating {n_prompts} image prompts for {script_len} char script"
            )

        # Split script into segments for sequential storytelling
        sentences = [s.strip() for s in self.script.split(".") if len(s.strip()) > 5]
        segments = []
        step = max(1, len(sentences) // n_prompts)
        for i in range(0, min(len(sentences), n_prompts * step), step):
            chunk = sentences[i : i + step]
            segment_text = ". ".join(chunk)
            if len(segment_text) > 100:
                segment_text = segment_text[:100] + "..."
            segments.append(segment_text)

        # Ensure we have at least 3 segments
        while len(segments) < 3:
            segments.append(f"Scene showing {self.subject}")

        prompt = f"""Create {n_prompts} detailed cinematic image prompts for a YouTube Short video.

STORY SEGMENTS TO VISUALIZE:
"""
        for i, segment in enumerate(segments[:n_prompts], 1):
            prompt += f"{i}. {segment}\n"

        prompt += f"""
Requirements for EACH prompt:
- Start with camera shot type (wide shot, close-up, medium shot)
- Describe the visual scene from that segment
- Include lighting, colors, and emotional mood
- Use cinematic photography terms
- Make it detailed but under 200 words

EXAMPLE OUTPUT FORMAT:
[
  "Wide cinematic shot of elderly man standing alone on windswept hill at golden hour, releasing white balloons into vast orange sunset sky, weathered hands letting go of strings, dramatic silhouette against glowing horizon, nostalgic amber and purple color palette, shallow depth of field, melancholic atmosphere",
  
  "Intimate close-up of trembling hands carefully unfolding yellowed love letter, natural window light illuminating dust particles, shallow depth of field on paper edges, nostalgic and intimate atmosphere, soft focus background",
  
  "Medium shot through rain-streaked glass, blurred city lights creating bokeh effect, subject silhouette visible through water droplets, melancholic blue and purple color grading, reflections add depth"
]

CRITICAL: Generate actual prompts NOW. Do not say you'll write them. Return the complete JSON array immediately."""

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                completion = self.generate_response(prompt)

                if get_verbose():
                    info(f" => LLM response length: {len(str(completion))} chars")

                # Check if response is placeholder/thinking text
                placeholder_phrases = [
                    "i'll write",
                    "i will write",
                    "here are",
                    "writing",
                    "generating",
                    "let me",
                ]
                completion_lower = str(completion).lower()
                if (
                    any(phrase in completion_lower for phrase in placeholder_phrases)
                    and len(str(completion)) < 100
                ):
                    if get_verbose():
                        warning(f"LLM returned placeholder text: {completion[:50]}...")
                    # Skip to next attempt with stronger instructions
                    if attempt < max_attempts - 1:
                        time.sleep(2)
                    continue

                # Clean the response
                cleaned = (
                    str(completion).replace("```json", "").replace("```", "").strip()
                )

                # Try to parse as JSON
                try:
                    image_prompts = json.loads(cleaned)
                    if isinstance(image_prompts, list) and len(image_prompts) > 0:
                        # Validate prompts are actual strings with cinematic content
                        valid_prompts = []
                        for p in image_prompts:
                            if (
                                isinstance(p, str)
                                and len(p) > 50
                                and any(
                                    word in p.lower()
                                    for word in [
                                        "shot",
                                        "scene",
                                        "cinematic",
                                        "lighting",
                                        "photograph",
                                    ]
                                )
                            ):
                                valid_prompts.append(p)

                        if len(valid_prompts) >= 3:
                            self.image_prompts = valid_prompts[:n_prompts]
                            success(
                                f"Generated {len(self.image_prompts)} detailed Image Prompts."
                            )
                            return self.image_prompts
                except json.JSONDecodeError:
                    pass

                # Try regex extraction with better pattern
                r = re.compile(r"\[[\s\S]*?\]", re.DOTALL)
                matches = r.findall(cleaned)
                if matches:
                    try:
                        # Find the longest match (likely the full array)
                        longest_match = max(matches, key=len)
                        extracted = json.loads(longest_match)
                        if isinstance(extracted, list) and len(extracted) > 0:
                            valid_prompts = []
                            for p in extracted:
                                if isinstance(p, str) and len(p) > 50:
                                    valid_prompts.append(p)
                            if len(valid_prompts) >= 3:
                                self.image_prompts = valid_prompts[:n_prompts]
                                success(
                                    f"Generated {len(self.image_prompts)} detailed Image Prompts."
                                )
                                return self.image_prompts
                    except:
                        pass

                if attempt < max_attempts - 1:
                    if get_verbose():
                        warning(f"Attempt {attempt + 1}: Invalid prompts, retrying...")
                    time.sleep(2)

            except Exception as e:
                if get_verbose():
                    warning(f"Attempt {attempt + 1} failed: {e}")
                if attempt < max_attempts - 1:
                    time.sleep(2)

        # Fallback: generate detailed prompts from script segments
        if get_verbose():
            warning("Using fallback: generating prompts from story segments...")
        return self._generate_detailed_fallback_prompts(segments[:n_prompts])

    def _generate_detailed_fallback_prompts(self, segments: List[str]) -> List[str]:
        """
        Generate detailed cinematic prompts from story segments.

        Args:
            segments (List[str]): Story segments to visualize

        Returns:
            List[str]: Generated detailed prompts
        """
        prompts = []

        # Cinematic templates for different shot types
        templates = [
            "Wide cinematic shot of {scene}, {lighting} illuminating the scene, {color_tone} color palette, {atmosphere}, shallow depth of field, professional photography",
            "Intimate close-up of {subject}, {detail_focus}, {lighting}, {texture} texture visible, {atmosphere}, cinematic shallow focus",
            "Medium shot capturing {action}, {setting} in soft focus background, {lighting}, {color_tone} tones, {mood}, 35mm film aesthetic",
            "Dramatic low angle shot of {subject}, {lighting} from above, {atmosphere}, {color_tone} color grading, cinematic composition",
            "Over-the-shoulder shot showing {perspective}, {lighting}, {setting} visible in background, {atmosphere}, professional photography",
        ]

        lighting_options = [
            "golden hour sunlight",
            "soft diffused window light",
            "dramatic side lighting",
            "warm tungsten interior light",
            "cool morning light",
            " Rembrandt lighting",
        ]
        color_options = [
            "warm amber and gold",
            "cool blue and teal",
            "rich earth tones",
            "nostalgic sepia",
            "dramatic high contrast",
            "soft pastel",
        ]
        atmosphere_options = [
            "emotional and contemplative",
            "hopeful and serene",
            "melancholic yet beautiful",
            "intimate storytelling atmosphere",
            "cinematic documentary style",
        ]

        for i, segment in enumerate(segments):
            if not segment:
                continue

            # Get template (cycle through them)
            template = templates[i % len(templates)]

            # Extract key elements from segment (first sentence or important clause)
            main_text = segment.split(",")[0] if "," in segment else segment
            if len(main_text) > 120:
                main_text = main_text[:120].rsplit(" ", 1)[0] + "..."

            # Build detailed prompt
            prompt = template.format(
                scene=main_text,
                subject=main_text,
                action=main_text,
                setting=f"related to {self.subject}",
                detail_focus="emotional expression and gesture",
                perspective=main_text,
                texture="detailed natural",
                lighting=lighting_options[i % len(lighting_options)],
                color_tone=color_options[i % len(color_options)],
                atmosphere=atmosphere_options[i % len(atmosphere_options)],
                mood=atmosphere_options[i % len(atmosphere_options)],
            )

            prompts.append(prompt)

        # Ensure we have at least 3 prompts
        while len(prompts) < 3:
            generic = f"Cinematic emotional scene: {self.subject}. {lighting_options[len(prompts) % len(lighting_options)]}, {color_options[len(prompts) % len(color_options)]}, {atmosphere_options[len(prompts) % len(atmosphere_options)]}, professional photography"
            prompts.append(generic)

        self.image_prompts = prompts
        success(
            f"Generated {len(self.image_prompts)} detailed Image Prompts (fallback)."
        )
        return self.image_prompts

    def _generate_fallback_prompts(self, n_prompts: int) -> List[str]:
        """
        Generate fallback image prompts from script segments.

        Args:
            n_prompts (int): Number of prompts to generate

        Returns:
            List[str]: Generated prompts
        """
        # Split script into sentences
        sentences = [s.strip() for s in self.script.split(".") if len(s.strip()) > 10]

        prompts = []
        step = max(1, len(sentences) // n_prompts)

        for i in range(0, min(len(sentences), n_prompts * step), step):
            # Take a chunk of sentences
            chunk = sentences[i : i + step]
            text = ". ".join(chunk)[:150]  # Limit length

            # Create a cinematic prompt from the text
            prompt = f"Cinematic emotional scene: {text}. Atmospheric lighting, detailed composition, storytelling photography, 4K quality."
            prompts.append(prompt)

        # If we still don't have enough, add generic prompts
        while len(prompts) < n_prompts:
            prompts.append(
                f"Emotional cinematic scene related to {self.subject}. Dramatic lighting, professional photography."
            )

        self.image_prompts = prompts[:n_prompts]
        success(f"Generated {len(self.image_prompts)} Image Prompts (fallback).")
        return self.image_prompts

    def _persist_image(self, image_bytes: bytes, provider_label: str) -> str:
        """
        Writes generated image bytes to a PNG file in .mp.

        Args:
            image_bytes (bytes): Image payload
            provider_label (str): Label for logging

        Returns:
            path (str): Absolute image path
        """
        image_path = os.path.join(ROOT_DIR, ".mp", str(uuid4()) + ".png")

        with open(image_path, "wb") as image_file:
            image_file.write(image_bytes)

        if get_verbose():
            info(f' => Wrote image from {provider_label} to "{image_path}"')

        self.images.append(image_path)
        return image_path

    def generate_image_nanobanana2(self, prompt: str) -> str:
        """
        Generates an AI Image using Nano Banana 2 API (Gemini image API).

        Args:
            prompt (str): Prompt for image generation

        Returns:
            path (str): The path to the generated image.
        """
        print(f"Generating Image using Nano Banana 2 API: {prompt}")

        api_key = get_nanobanana2_api_key()
        if not api_key:
            error("nanobanana2_api_key is not configured.")
            return None

        base_url = get_nanobanana2_api_base_url().rstrip("/")
        model = get_nanobanana2_model()
        aspect_ratio = get_nanobanana2_aspect_ratio()

        endpoint = f"{base_url}/models/{model}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": aspect_ratio},
            },
        }

        try:
            response = requests.post(
                endpoint,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=300,
            )
            response.raise_for_status()
            body = response.json()

            candidates = body.get("candidates", [])
            for candidate in candidates:
                content = candidate.get("content", {})
                for part in content.get("parts", []):
                    inline_data = part.get("inlineData") or part.get("inline_data")
                    if not inline_data:
                        continue
                    data = inline_data.get("data")
                    mime_type = inline_data.get("mimeType") or inline_data.get(
                        "mime_type", ""
                    )
                    if data and str(mime_type).startswith("image/"):
                        image_bytes = base64.b64decode(data)
                        return self._persist_image(image_bytes, "Nano Banana 2 API")

            if get_verbose():
                warning(
                    f"Nano Banana 2 did not return an image payload. Response: {body}"
                )
            return None
        except Exception as e:
            if get_verbose():
                warning(f"Failed to generate image with Nano Banana 2 API: {str(e)}")
            return None

    def generate_image(self, prompt: str, max_retries: int = 3) -> str:
        """
        Generates an AI Image based on the given prompt using Nano Banana 2.
        Retries with same detailed prompt (no simplification to preserve story quality).

        Args:
            prompt (str): Detailed cinematic prompt for image generation
            max_retries (int): Maximum retry attempts

        Returns:
            path (str): The path to the generated image.
        """
        # Try with same detailed prompt multiple times
        for attempt in range(max_retries):
            if get_verbose():
                info(f" => Image attempt {attempt + 1}/{max_retries}")

            result = self.generate_image_nanobanana2(prompt)
            if result:
                return result

            # If failed, wait and retry (don't simplify - preserve story quality)
            if attempt < max_retries - 1:
                wait_time = 3 + attempt * 2  # Increasing delay: 3s, 5s, 7s
                if get_verbose():
                    warning(
                        f"Image failed, retrying in {wait_time}s with same prompt..."
                    )
                time.sleep(wait_time)

        error(
            f"Failed to generate image after {max_retries} attempts. Prompt: {prompt[:80]}..."
        )
        return None

    def generate_script_to_speech(self, tts_instance: TTS) -> str:
        """
        Converts the generated script into Speech using KittenTTS and returns the path to the wav file.

        Args:
            tts_instance (tts): Instance of TTS Class.

        Returns:
            path_to_wav (str): Path to generated audio (WAV Format).
        """
        path = os.path.join(ROOT_DIR, ".mp", str(uuid4()) + ".wav")

        # Clean script, remove every character that is not a word character, a space, a period, a question mark, or an exclamation mark.
        self.script = re.sub(r"[^\w\s.?!]", "", self.script)

        tts_instance.synthesize(self.script, path)

        self.tts_path = path

        if get_verbose():
            info(f' => Wrote TTS to "{path}"')

        return path

    def add_video(self, video: dict) -> None:
        """
        Adds a video to the cache.

        Args:
            video (dict): The video to add

        Returns:
            None
        """
        videos = self.get_videos()
        videos.append(video)

        cache = get_youtube_cache_path()

        with open(cache, "r") as file:
            previous_json = json.loads(file.read())

            # Find our account
            accounts = previous_json["accounts"]
            for account in accounts:
                if account["id"] == self._account_uuid:
                    account["videos"].append(video)

            # Commit changes
            with open(cache, "w") as f:
                f.write(json.dumps(previous_json))

    def generate_subtitles(self, audio_path: str) -> str:
        """
        Generates subtitles for the audio using the configured STT provider.

        Args:
            audio_path (str): The path to the audio file.

        Returns:
            path (str): The path to the generated SRT File.
        """
        provider = str(get_stt_provider() or "local_whisper").lower()

        if provider == "local_whisper":
            return self.generate_subtitles_local_whisper(audio_path)

        if provider == "third_party_assemblyai":
            return self.generate_subtitles_assemblyai(audio_path)

        warning(f"Unknown stt_provider '{provider}'. Falling back to local_whisper.")
        return self.generate_subtitles_local_whisper(audio_path)

    def generate_subtitles_assemblyai(self, audio_path: str) -> str:
        """
        Generates subtitles using AssemblyAI.

        Args:
            audio_path (str): Audio file path

        Returns:
            path (str): Path to SRT file
        """
        aai.settings.api_key = get_assemblyai_api_key()
        # Use Universal-3 Pro for highest accuracy with Universal-2 fallback
        # speech_models must be a list of strings with valid model names
        config = aai.TranscriptionConfig(
            speech_models=["universal-3-pro", "universal-2"],
            punctuate=True,
            format_text=True,
        )
        transcriber = aai.Transcriber(config=config)
        transcript = transcriber.transcribe(audio_path)
        subtitles = transcript.export_subtitles_srt()

        srt_path = os.path.join(ROOT_DIR, ".mp", str(uuid4()) + ".srt")

        with open(srt_path, "w") as file:
            file.write(subtitles)

        return srt_path

    def _format_srt_timestamp(self, seconds: float) -> str:
        """
        Formats a timestamp in seconds to SRT format.

        Args:
            seconds (float): Seconds

        Returns:
            ts (str): HH:MM:SS,mmm
        """
        total_millis = max(0, int(round(seconds * 1000)))
        hours = total_millis // 3600000
        minutes = (total_millis % 3600000) // 60000
        secs = (total_millis % 60000) // 1000
        millis = total_millis % 1000
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    def generate_subtitles_local_whisper(self, audio_path: str) -> str:
        """
        Generates subtitles using local Whisper (faster-whisper).

        Args:
            audio_path (str): Audio file path

        Returns:
            path (str): Path to SRT file
        """
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            error(
                "Local STT selected but 'faster-whisper' is not installed. "
                "Install it or switch stt_provider to third_party_assemblyai."
            )
            raise

        model = WhisperModel(
            get_whisper_model(),
            device=get_whisper_device(),
            compute_type=get_whisper_compute_type(),
        )
        segments, _ = model.transcribe(audio_path, vad_filter=True)

        lines = []
        for idx, segment in enumerate(segments, start=1):
            start = self._format_srt_timestamp(segment.start)
            end = self._format_srt_timestamp(segment.end)
            text = str(segment.text).strip()

            if not text:
                continue

            lines.append(str(idx))
            lines.append(f"{start} --> {end}")
            lines.append(text)
            lines.append("")

        subtitles = "\n".join(lines)
        srt_path = os.path.join(ROOT_DIR, ".mp", str(uuid4()) + ".srt")
        with open(srt_path, "w", encoding="utf-8") as file:
            file.write(subtitles)

        return srt_path

    def choose_smart_song(self) -> str:
        """
        Chooses a song based on the detected mood from the script.
        Falls back to random selection if mood directory doesn't exist.

        Returns:
            str: The path to the chosen song.
        """
        # Detect mood from script
        script_lower = (
            self.script.lower() if hasattr(self, "script") and self.script else ""
        )

        # Mood keywords
        mood_keywords = {
            "sad": [
                "sad",
                "grief",
                "loss",
                "cry",
                "tears",
                "death",
                "alone",
                "pain",
                "sorrow",
                "mourning",
            ],
            "hopeful": [
                "hope",
                "overcome",
                "strength",
                "victory",
                "triumph",
                "courage",
                "brave",
                "healing",
                "joy",
            ],
            "dramatic": [
                "intense",
                "epic",
                "dramatic",
                "struggle",
                "conflict",
                "battle",
                "tension",
                "mystery",
                "danger",
            ],
            "peaceful": [
                "peace",
                "calm",
                "serene",
                "gentle",
                "quiet",
                "tranquil",
                "harmony",
                "nature",
            ],
            "weird": [
                "bizarre",
                "strange",
                "uncanny",
                "creepy",
                "disturbing",
                "unsettling",
                "weird",
                "surreal",
                "liminal",
                "glitch",
                "reality",
            ],
            "trippy": [
                "trippy",
                "psychedelic",
                "perception",
                "consciousness",
                "dream",
                "synchronicity",
                "matrix",
                "time loop",
                "déjà vu",
                "dimension",
            ],
        }

        # Score each mood
        mood_scores = {}
        for mood, keywords in mood_keywords.items():
            score = sum(1 for keyword in keywords if keyword in script_lower)
            mood_scores[mood] = score

        # Determine dominant mood
        detected_mood = max(mood_scores, key=mood_scores.get)
        if mood_scores[detected_mood] == 0:
            detected_mood = "neutral"  # Default if no mood detected

        songs_dir = os.path.join(ROOT_DIR, "Songs")
        mood_dir = os.path.join(songs_dir, detected_mood)

        # Try to find songs in mood directory
        if os.path.exists(mood_dir):
            mood_songs = [
                os.path.join(mood_dir, f)
                for f in os.listdir(mood_dir)
                if f.lower().endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg"))
            ]
            if mood_songs:
                chosen = random.choice(mood_songs)
                song_name = os.path.basename(chosen)
                success(f" => Chose {detected_mood} mood song: {song_name}")
                return chosen

        # Fallback to random from all songs
        warning(f"No songs found for {detected_mood} mood, using random selection")
        return choose_random_song()

    def combine(self) -> str:
        """
        Combines everything into the final video.

        Returns:
            path (str): The path to the generated MP4 File.
        """
        combined_image_path = os.path.join(ROOT_DIR, ".mp", str(uuid4()) + ".mp4")
        threads = get_threads()
        tts_clip = AudioFileClip(self.tts_path)
        max_duration = tts_clip.duration
        req_dur = max_duration / len(self.images)

        # Make a generator that returns a TextClip when called with consecutive
        generator = lambda txt: TextClip(
            txt,
            font=os.path.join(get_fonts_dir(), get_font()),
            fontsize=100,
            color="#FFFF00",
            stroke_color="black",
            stroke_width=5,
            size=(1080, 1920),
            method="caption",
        )

        print(colored("[+] Combining images...", "blue"))

        clips = []
        tot_dur = 0
        # Add downloaded clips over and over until the duration of the audio (max_duration) has been reached
        while tot_dur < max_duration:
            for image_path in self.images:
                clip = ImageClip(image_path)
                clip = _with_duration(clip, req_dur)
                clip = _with_fps(clip, 30)

                # Not all images are same size,
                # so we need to resize them
                if round((clip.w / clip.h), 4) < 0.5625:
                    if get_verbose():
                        info(f" => Resizing Image: {image_path} to 1080x1920")
                    clip = crop(
                        clip,
                        width=clip.w,
                        height=round(clip.w / 0.5625),
                        x_center=clip.w / 2,
                        y_center=clip.h / 2,
                    )
                else:
                    if get_verbose():
                        info(f" => Resizing Image: {image_path} to 1920x1080")
                    clip = crop(
                        clip,
                        width=round(0.5625 * clip.h),
                        height=clip.h,
                        x_center=clip.w / 2,
                        y_center=clip.h / 2,
                    )
                clip = _resize_clip(clip, (1080, 1920))

                # FX (Fade In)
                # clip = clip.fadein(2)

                clips.append(clip)
                tot_dur += clip.duration

        final_clip = concatenate_videoclips(clips)
        final_clip = _with_fps(final_clip, 30)
        random_song = self.choose_smart_song()

        subtitles = None
        try:
            subtitles_path = self.generate_subtitles(self.tts_path)
            equalize_subtitles(subtitles_path, 10)
            subtitles = SubtitlesClip(subtitles_path, generator)
            subtitles = _with_position(subtitles, ("center", "center"))
        except Exception as e:
            warning(f"Failed to generate subtitles, continuing without subtitles: {e}")

        random_song_clip = _with_fps(AudioFileClip(random_song), 44100)

        # Turn down volume
        random_song_clip = _apply_volume(random_song_clip, 0.1)
        comp_audio = CompositeAudioClip([_with_fps(tts_clip, 44100), random_song_clip])

        final_clip = _with_audio(final_clip, comp_audio)
        final_clip = _with_duration(final_clip, tts_clip.duration)

        if subtitles is not None:
            final_clip = CompositeVideoClip([final_clip, subtitles])

        final_clip.write_videofile(combined_image_path, threads=threads)

        success(f'Wrote Video to "{combined_image_path}"')

        return combined_image_path

    def generate_video(self, tts_instance: TTS) -> str:
        """
        Generates a YouTube Short based on the provided niche and language.

        Args:
            tts_instance (TTS): Instance of TTS Class.

        Returns:
            path (str): The path to the generated MP4 File.
        """
        # Generate the Topic
        self.generate_topic()

        # Generate the Script
        self.generate_script()

        # Generate the Metadata
        self.generate_metadata()

        # Generate the Image Prompts
        self.generate_prompts()

        # Generate the Images
        for prompt in self.image_prompts:
            self.generate_image(prompt)

        # Generate the TTS
        self.generate_script_to_speech(tts_instance)

        # Combine everything
        path = self.combine()

        if get_verbose():
            info(f" => Generated Video: {path}")

        self.video_path = os.path.abspath(path)

        return path

    def save_metadata(
        self, mood: str = "unknown", upload_status: str = "pending"
    ) -> dict:
        """
        Save video metadata to JSON file for manual upload if needed.
        This is automatically called after video generation.

        Args:
            mood (str): The mood/theme of the video
            upload_status (str): Current upload status (pending, success, failed)

        Returns:
            metadata (dict): The saved metadata
        """
        metadata = {
            "timestamp": datetime.now().isoformat(),
            "video_path": getattr(self, "video_path", None),
            "mood": mood,
            "subject": getattr(self, "subject", None),
            "script": getattr(self, "script", None),
            "title": self.metadata.get("title") if hasattr(self, "metadata") else None,
            "description": self.metadata.get("description")
            if hasattr(self, "metadata")
            else None,
            "upload_status": upload_status,
            "image_count": len(self.images) if hasattr(self, "images") else 0,
            "image_prompts": self.image_prompts
            if hasattr(self, "image_prompts")
            else [],
        }

        # Save to metadata file
        metadata_file = os.path.join(ROOT_DIR, ".mp", "video_metadata.json")

        # Load existing metadata
        all_metadata = []
        if os.path.exists(metadata_file):
            try:
                with open(metadata_file, "r") as f:
                    all_metadata = json.load(f)
            except:
                pass

        # Add new entry
        all_metadata.append(metadata)

        # Save back
        try:
            with open(metadata_file, "w") as f:
                json.dump(all_metadata, f, indent=2)
            if get_verbose():
                info(f" => Metadata saved to: {metadata_file}")
        except Exception as e:
            warning(f"Failed to save metadata: {e}")

        return metadata

    def get_channel_id(self) -> str:
        """
        Gets the Channel ID of the YouTube Account.

        Returns:
            channel_id (str): The Channel ID.
        """
        driver = self.browser
        driver.get("https://studio.youtube.com")
        time.sleep(2)
        channel_id = driver.current_url.split("/")[-1]
        self.channel_id = channel_id

        return channel_id

    def upload_video(self) -> bool:
        """
        Uploads the video to YouTube.

        Returns:
            success (bool): Whether the upload was successful or not.
        """
        try:
            self.get_channel_id()

            driver = self.browser
            verbose = get_verbose()

            # Helper function to take debug screenshots
            def screenshot(step_name):
                try:
                    ts = int(time.time())
                    path = f"/home/violet/workspace/MoneyPrinterV2/.mp/debug_{step_name}_{ts}.png"
                    driver.save_screenshot(path)
                    if verbose:
                        info(f"\t=> Screenshot saved: debug_{step_name}_{ts}.png")
                    return path
                except Exception as e:
                    if verbose:
                        warning(f"\t=> Failed to save screenshot: {e}")
                    return None

            # Go to youtube.com/upload
            if verbose:
                info("\t=> Step 1: Navigating to YouTube upload...")
            driver.get("https://www.youtube.com/upload")
            time.sleep(3)
            screenshot("01_after_navigate")

            # Set video file
            if verbose:
                info("\t=> Step 2: Setting video file...")
            FILE_PICKER_TAG = "ytcp-uploads-file-picker"
            file_picker = driver.find_element(By.TAG_NAME, FILE_PICKER_TAG)
            INPUT_TAG = "input"
            file_input = file_picker.find_element(By.TAG_NAME, INPUT_TAG)
            file_input.send_keys(self.video_path)
            if verbose:
                info(f"\t=> Video file sent: {self.video_path}")

            # Wait for upload dialog to appear and form to load
            if verbose:
                info("\t=> Step 3: Waiting for upload form...")
            time.sleep(8)  # Give YouTube time to process and show form
            screenshot("03_after_file_set")

            # Set title - wait for form elements with retry
            if verbose:
                info("\t=> Step 4: Finding title/description fields...")

            max_retries = 3
            textboxes = []
            for attempt in range(max_retries):
                textboxes = driver.find_elements(By.ID, YOUTUBE_TEXTBOX_ID)
                if verbose:
                    info(
                        f"\t=> Attempt {attempt + 1}: Found {len(textboxes)} textboxes"
                    )

                if len(textboxes) >= 2:
                    break
                elif len(textboxes) == 1:
                    # Sometimes only one textbox is visible initially
                    if verbose:
                        info(
                            "\t=> Only 1 textbox found, waiting for description field..."
                        )
                    time.sleep(3)
                else:
                    if verbose:
                        info(f"\t=> No textboxes found, waiting...")
                    time.sleep(5)
                    screenshot(f"04_no_textboxes_attempt_{attempt + 1}")

            # Final screenshot of textbox state
            screenshot("04_textboxes_found")

            if len(textboxes) < 1:
                error(f"Could not find title field after {max_retries} attempts")
                screenshot("04_error_no_textboxes")
                driver.quit()
                return False

            title_el = textboxes[0]
            description_el = textboxes[-1] if len(textboxes) > 1 else None

            if verbose:
                info(f"\t=> Title element found: {title_el.is_displayed()}")
                if description_el:
                    info(
                        f"\t=> Description element found: {description_el.is_displayed()}"
                    )
                else:
                    info("\t=> Description element not found separately")

            if verbose:
                info("\t=> Step 5: Setting title...")

            title_el.click()
            time.sleep(1)
            title_el.clear()
            title_el.send_keys(self.metadata["title"])
            if verbose:
                info(f"\t=> Title set: {self.metadata['title'][:50]}...")

            # Dismiss any hashtag dropdowns
            from selenium.webdriver.common.keys import Keys

            title_el.send_keys(Keys.ESCAPE)
            time.sleep(0.5)
            screenshot("05_after_title")

            if verbose:
                info("\t=> Step 6: Setting description...")

            # Set description
            if description_el:
                time.sleep(2)
                description_el.click()
                time.sleep(0.5)
                description_el.clear()
                description_el.send_keys(self.metadata["description"])
                if verbose:
                    info(
                        f"\t=> Description set ({len(self.metadata['description'])} chars)"
                    )
                time.sleep(0.5)
            else:
                warning("Could not set description - element not found")
            screenshot("06_after_description")

            # Set `made for kids` option
            if verbose:
                info("\t=> Step 7: Setting 'made for kids' option...")
            screenshot("07_before_kids")

            is_for_kids_checkbox = driver.find_element(
                By.NAME, YOUTUBE_MADE_FOR_KIDS_NAME
            )
            is_not_for_kids_checkbox = driver.find_element(
                By.NAME, YOUTUBE_NOT_MADE_FOR_KIDS_NAME
            )

            if not get_is_for_kids():
                is_not_for_kids_checkbox.click()
                if verbose:
                    info("\t=> Set: Not made for kids")
            else:
                is_for_kids_checkbox.click()
                if verbose:
                    info("\t=> Set: Made for kids")

            time.sleep(0.5)
            screenshot("07_after_kids")

            # Click next
            if verbose:
                info("\t=> Step 8: Clicking next (details)...")

            next_button = driver.find_element(By.ID, YOUTUBE_NEXT_BUTTON_ID)
            next_button.click()
            time.sleep(2)
            screenshot("08_after_next1")

            # Click next again
            if verbose:
                info("\t=> Step 9: Clicking next (video elements)...")
            next_button = driver.find_element(By.ID, YOUTUBE_NEXT_BUTTON_ID)
            next_button.click()
            time.sleep(2)
            screenshot("09_after_next2")

            # Click next again
            if verbose:
                info("\t=> Step 10: Clicking next (checks)...")
            next_button = driver.find_element(By.ID, YOUTUBE_NEXT_BUTTON_ID)
            next_button.click()
            time.sleep(2)
            screenshot("10_after_next3")

            desired_visibility = (
                str(
                    getattr(
                        self, "publish_visibility", get_youtube_publish_visibility()
                    )
                )
                .strip()
                .lower()
            )
            if verbose:
                info("\t=> Step 11: Setting visibility...")
            screenshot("11_before_visibility")

            radio_button = driver.find_elements(By.XPATH, YOUTUBE_RADIO_BUTTON_XPATH)
            chosen_visibility = _select_visibility_option(
                radio_button, desired_visibility
            )
            if verbose:
                info(
                    f"\t=> Set visibility target: {desired_visibility} (selected: {chosen_visibility})"
                )
            screenshot("11_after_visibility")

            if verbose:
                info("\t=> Step 12: Clicking done button...")

            # Click done button
            done_button = driver.find_element(By.ID, YOUTUBE_DONE_BUTTON_ID)
            done_button.click()
            time.sleep(3)
            screenshot("12_after_done")

            # Get latest video
            if verbose:
                info("\t=> Step 13: Getting video URL...")

            # Get the latest uploaded video URL
            driver.get(
                f"https://studio.youtube.com/channel/{self.channel_id}/videos/short"
            )
            time.sleep(3)
            screenshot("13_in_studio")

            videos = driver.find_elements(By.TAG_NAME, "ytcp-video-row")

            if not videos:
                warning(
                    "No videos found in studio after upload. Treating upload as failed verification."
                )
                try:
                    screenshot_path = f"/home/violet/workspace/MoneyPrinterV2/.mp/upload_debug_{int(time.time())}.png"
                    driver.save_screenshot(screenshot_path)
                    info(f"Debug screenshot saved: {screenshot_path}")
                except:
                    pass
                driver.quit()
                return False

            first_video = videos[0]
            anchor_tag = first_video.find_element(By.TAG_NAME, "a")
            href = anchor_tag.get_attribute("href")
            if verbose:
                info(f"\t=> Extracting video ID from URL: {href}")
            video_id = href.split("/")[-2]

            # Build URL
            url = build_url(video_id)

            self.uploaded_video_url = url

            if verbose:
                success(f" => Uploaded Video: {url}")

            # Add video to cache
            self.add_video(
                {
                    "title": self.metadata["title"],
                    "description": self.metadata["description"],
                    "url": url,
                    "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            )

            # Close the browser
            driver.quit()

            return True
        except Exception as e:
            # Take screenshot on any error for debugging
            try:
                screenshot_path = f"/home/violet/workspace/MoneyPrinterV2/.mp/upload_error_{int(time.time())}.png"
                self.browser.save_screenshot(screenshot_path)
                error(f"Upload failed. Debug screenshot saved: {screenshot_path}")
            except:
                pass
            self.browser.quit()
            return False

    def get_videos(self) -> List[dict]:
        """
        Gets the uploaded videos from the YouTube Channel.

        Returns:
            videos (List[dict]): The uploaded videos.
        """
        if not os.path.exists(get_youtube_cache_path()):
            # Create the cache file
            with open(get_youtube_cache_path(), "w") as file:
                json.dump({"videos": []}, file, indent=4)
            return []

        videos = []
        # Read the cache file
        with open(get_youtube_cache_path(), "r") as file:
            previous_json = json.loads(file.read())
            # Find our account
            accounts = previous_json["accounts"]
            for account in accounts:
                if account["id"] == self._account_uuid:
                    videos = account["videos"]

        return videos
