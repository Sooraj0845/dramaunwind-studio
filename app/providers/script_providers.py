"""Free AI script generator with Devanagari Hindi narration, Gemini Free Tier, Ollama, and offline fallback."""

from __future__ import annotations

import hashlib
import json
import random
import re
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings
from app.db import Database


CATEGORIES = ("mythology", "mystery", "comedy", "science")

TOPIC_BANK: Dict[str, List[str]] = {
    "mythology": [
        "What if Kumbhakarna had refused the war after waking up?",
        "The hidden lesson behind Ravana's golden Lanka architecture",
        "Karna's untold dilemma the night before Kurukshetra",
        "Why Hanuman carried the entire mountain instead of searching one herb",
        "What if Vibhishana had tried one final secret truce with Rama?",
        "The ancient mystery of the sunken city of Dwarka",
    ],
    "mystery": [
        "The silent village clock that stopped at 3:17 AM for 40 years",
        "Why three compasses spin backwards inside a Himalayan valley",
        "The railway ticket from 1954 found in a sealed station locker",
        "The lighthouse keeper who wrote one strange entry before vanishing",
        "How an abandoned radio tower broadcast weather from tomorrow",
        "The mirror room inside an old Rajasthan haveli nobody entered twice",
    ],
    "comedy": [
        "Raju tries to explain AI to Dadi during Sunday chai",
        "Chintu's zero rupee Goa trip plan vs Meera's actual budget sheet",
        "When the colony uncle becomes a self-proclaimed YouTube tech guru",
        "Raju orders authentic street momos from a five star cloud kitchen",
        "Power cut at 8 PM: Indian family turns into a live courtroom",
        "Chintu brings an automatic robot vacuum home to impress Dadi",
    ],
    "science": [
        "What if your phone AI started remembering dreams you never had?",
        "If Earth stopped spinning for just 5 seconds, what survives?",
        "The day a time traveler left a sticky note on ISRO's first rocket",
        "What happens inside a black hole if time flows sideways?",
        "If humans could upload one childhood memory to the cloud",
        "Why an AI designed to stop traffic jams ended up locking the whole city",
    ],
}


@dataclass
class SceneSpec:
    index: int
    narration: str
    subtitle_text: str
    visual_prompt: str
    camera_motion: str
    sfx_cue: str
    duration_sec: float


@dataclass
class GeneratedScript:
    category: str
    topic_seed: str
    title: str
    hook: str
    scenes: List[SceneSpec]
    description: str
    hashtags: List[str]
    thumbnail_concept: str
    fiction_disclaimer: str
    provider_used: str

    def full_voiceover_text(self) -> str:
        return " ".join(scene.narration.strip() for scene in self.scenes if scene.narration.strip())

    def content_hash(self) -> str:
        normalized = re.sub(r"\s+", " ", f"{self.category}|{self.title}|{self.full_voiceover_text()}".lower()).strip()
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["content_hash"] = self.content_hash()
        return payload


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", text.lower()) if len(t) > 2}


def jaccard_similarity(text_a: str, text_b: str) -> float:
    a, b = _tokenize(text_a), _tokenize(text_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Model output did not contain a valid JSON object.")
    return json.loads(cleaned[start : end + 1])


def _build_prompt(category: str, topic_seed: str, min_sec: int, max_sec: int) -> str:
    disclaimer_rule = (
        "Explicitly note in fiction_disclaimer that this is an imaginative retelling, not historical or scripture fact."
        if category in ("mythology", "mystery")
        else "Include a brief creative-fiction note in fiction_disclaimer."
    )
    return (
        f"You are writing a high-retention Hindi YouTube Short (9:16 vertical, {min_sec}-{max_sec} seconds) "
        f"for 'DramaUnwind Studio' (Tagline: Every Story Has Another Side.).\n"
        f"Category: {category}\n"
        f"Topic seed: {topic_seed}\n"
        f"{disclaimer_rule}\n"
        "CRITICAL AUDIO RULE: Write `narration`, `hook`, and `subtitle_text` strictly in natural spoken **Devanagari Hindi (हिन्दी देवनागरी)** "
        "with Hindi punctuation (`।`, `,`, `?`). Write any English loanwords phonetically in Devanagari (e.g., `ए.आई.`, `कम्पास`, `ट्रैफ़िक`) "
        "so Hindi TTS pronounces every word clearly!\n"
        "CRITICAL VISUAL RULE: Write `visual_prompt` in vivid **English** describing a 3D animated / cinematic vertical illustration with characters, lighting, and setting.\n"
        "Return ONLY valid JSON with keys:\n"
        "{\n"
        '  "title": "catchy Hindi/Hinglish title <= 75 chars",\n'
        '  "hook": "first 3-second arresting line in Devanagari Hindi",\n'
        '  "scenes": [\n'
        "    {\n"
        '      "index": 1,\n'
        '      "narration": "natural spoken Devanagari Hindi sentence",\n'
        '      "subtitle_text": "short punchy Devanagari Hindi subtitle <= 12 words",\n'
        '      "visual_prompt": "vivid English 3D animation / cinematic scene prompt",\n'
        '      "camera_motion": "zoom_in|zoom_out|pan_left|pan_right|shake",\n'
        '      "sfx_cue": "impact|whoosh|chime|pop|glitch|none",\n'
        '      "duration_sec": 7.5\n'
        "    }\n"
        "  ],\n"
        '  "description": "engaging YouTube description with Every Story Has Another Side.",\n'
        '  "hashtags": ["#Shorts", "#DramaUnwindStudio", "#HindiStory"],\n'
        '  "thumbnail_concept": "bold vertical frame visual idea",\n'
        '  "fiction_disclaimer": "clear disclaimer text"\n'
        "}\n"
        "Aim for 5 scenes totaling 38 to 50 seconds."
    )


def _parse_script_payload(
    data: Dict[str, Any], category: str, topic_seed: str, provider_used: str
) -> GeneratedScript:
    scenes_raw = data.get("scenes") or []
    if len(scenes_raw) < 3:
        raise ValueError("Script must contain at least 3 scenes.")
    scenes: List[SceneSpec] = []
    for idx, item in enumerate(scenes_raw, start=1):
        narration = str(item.get("narration", "")).strip()
        if not narration:
            continue
        dur = float(item.get("duration_sec", 7.0))
        dur = max(3.5, min(14.0, dur))
        scenes.append(
            SceneSpec(
                index=idx,
                narration=narration,
                subtitle_text=str(item.get("subtitle_text", narration[:65])).strip(),
                visual_prompt=str(item.get("visual_prompt", f"{category} vertical cinematic 3d animation scene {idx}")).strip(),
                camera_motion=str(item.get("camera_motion", "zoom_in")).strip(),
                sfx_cue=str(item.get("sfx_cue", "none")).strip(),
                duration_sec=dur,
            )
        )
    if len(scenes) < 3:
        raise ValueError("Parsed fewer than 3 valid scenes.")
    hashtags = [str(h).strip() for h in (data.get("hashtags") or ["#Shorts", "#DramaUnwindStudio"]) if str(h).strip()]
    if "#Shorts" not in hashtags:
        hashtags.insert(0, "#Shorts")
    return GeneratedScript(
        category=category,
        topic_seed=topic_seed,
        title=str(data.get("title", topic_seed[:65])).strip()[:95],
        hook=str(data.get("hook", scenes[0].narration)).strip(),
        scenes=scenes,
        description=str(data.get("description", f"{topic_seed}\n\nEvery Story Has Another Side.")).strip(),
        hashtags=hashtags[:10],
        thumbnail_concept=str(data.get("thumbnail_concept", "Dramatic vertical close-up with gold title banner")).strip(),
        fiction_disclaimer=str(
            data.get(
                "fiction_disclaimer",
                "नोट: यह वीडियो ड्रामा-अनवाइंड स्टूडियो की एक काल्पनिक रचनात्मक कहानी है।",
            )
        ).strip(),
        provider_used=provider_used,
    )


class GeminiFreeAdapter:
    """Google AI Studio Gemini Free Tier adapter with strict daily quota cap."""

    name = "gemini_free"

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def generate(self, category: str, topic_seed: str, min_sec: int, max_sec: int) -> GeneratedScript:
        if not self.settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY not configured.")
        if not self.db.check_and_increment_quota("gemini_free", self.settings.gemini_max_daily_requests):
            raise RuntimeError("Gemini free daily quota cap reached (zero-budget guard).")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent?key={self.settings.gemini_api_key}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": _build_prompt(category, topic_seed, min_sec, max_sec)}]}],
                "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Gemini HTTP {exc.code}: stopped safely without billing.") from exc
        except Exception as exc:
            sanitized = str(exc).replace(self.settings.gemini_api_key, "***")
            raise RuntimeError(f"Gemini request failed: {sanitized}") from exc

        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        return _parse_script_payload(_extract_json_object(text), category, topic_seed, self.name)


class OllamaLocalAdapter:
    """Local Ollama adapter (100% free, offline, fits 4GB VRAM with 3B models)."""

    name = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, category: str, topic_seed: str, min_sec: int, max_sec: int) -> GeneratedScript:
        url = f"{self.settings.ollama_base_url.rstrip('/')}/api/generate"
        body = json.dumps(
            {
                "model": self.settings.ollama_model,
                "prompt": _build_prompt(category, topic_seed, min_sec, max_sec),
                "format": "json",
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return _parse_script_payload(_extract_json_object(payload["response"]), category, topic_seed, self.name)


class OfflineStoryGraphAdapter:
    """Zero-dependency Devanagari Hindi story generator for clear Hindi TTS pronunciation."""

    name = "offline_template"

    _BLUEPRINTS: Dict[str, List[Dict[str, Any]]] = {
        "mythology": [
            {
                "title": "कुंभकर्ण का वह फैसला जो इतिहास बदल सकता था",
                "hook": "क्या होता अगर कुंभकर्ण ने नींद से उठकर युद्ध करने से मना कर दिया होता?",
                "scenes": [
                    ("क्या होता अगर कुंभकर्ण ने नींद से उठकर युद्ध करने से मना कर दिया होता?", "अगर कुंभकर्ण युद्ध से मना कर देता?", "Epic 3D animation style giant ancient Indian warrior waking inside golden palace lit by glowing oil lamps, dramatic volumetric lighting", "zoom_in", "impact", 7.0),
                    ("हम सब जानते हैं कि वह भाई के कर्तव्य के लिए लड़ा, पर एक रात पहले उसने सच बोलने की कोशिश की थी।", "कर्तव्य और सच के बीच एक रात", "3D cinematic animation of two ancient Indian royal brothers debating beside sacred fire altar in golden Lanka", "pan_right", "chime", 8.0),
                    ("इस काल्पनिक कहानी में, कुंभकर्ण ने भारी गदा नीचे रखकर रावण से शांति का आखिरी रास्ता मांग लिया।", "शस्त्र नहीं, शांति का आखिरी रास्ता", "Dramatic close up 3D render of ornate golden mace resting on carved temple stone floor with warm embers", "zoom_out", "whoosh", 8.0),
                    ("रावण दंग रह गया, क्योंकि जो भाई हमेशा सोता था, आज वह सबसे ज़्यादा जाग चुका था।", "जो हमेशा सोता था, आज वह जागा", "Epic silhouette of ancient king standing before stormy ocean waves and golden bridge at twilight", "zoom_in", "impact", 8.0),
                    ("शायद तब अहंकार और कर्तव्य की रेखा और साफ़ दिखती। हर कहानी का एक दूसरा पहलू होता है।", "हर कहानी का एक दूसरा पहलू होता है", "Majestic golden sunrise over calm ancient ocean temple horizon, 3D animation cinematic glow", "pan_left", "chime", 8.0),
                ],
                "disclaimer": "काल्पनिक कहानी: यह वीडियो पारंपरिक रामायण कथा से प्रेरित एक रचनात्मक कल्पना है, ऐतिहासिक या शास्त्रीय तथ्य का दावा नहीं।",
            },
            {
                "title": "कुरुक्षेत्र की आखिरी रात: कर्ण का अनकहा सवाल",
                "hook": "कुरुक्षेत्र की आखिरी रात को कर्ण ने आसमान से सिर्फ़ एक सवाल पूछा था।",
                "scenes": [
                    ("कुरुक्षेत्र की आखिरी रात को कर्ण ने आसमान से सिर्फ़ एक सवाल पूछा था।", "कर्ण का आखिरी रात का सवाल", "3D animation epic Indian warrior looking up at starry sky beside moonlit battlefield tents and glowing embers", "zoom_in", "impact", 7.0),
                    ("कवच और कुंडल दान करने के बाद भी, क्या वह खुद को कमज़ोर मानता था? बिल्कुल नहीं।", "बिना कवच के भी निडर योद्धा", "Cinematic 3D render of ancient archer sharpening golden bow beside flickering campfire at night", "pan_left", "whoosh", 8.0),
                    ("इस काल्पनिक दृश्य में, कर्ण अपनी माँ के वचन और मित्र के भरोसे को एक साथ देखता है।", "वचन और दोस्ती का संघर्ष", "Dramatic golden reflection on carved wooden chariot wheel under moonlight, 3D digital art", "zoom_out", "chime", 8.0),
                    ("जीत और हार से ऊपर, उसने अपनी पहचान खुद चुनी, बिना किसी शिकायत के।", "पहचान जीत-हार से बड़ी होती है", "Golden sunray piercing dark storm clouds over lone warrior chariot in epic battlefield", "zoom_in", "impact", 8.0),
                    ("कभी-कभी सबसे बड़ा युद्ध मैदान में नहीं, इंसान के अंदर चलता है। ड्रामा-अनवाइंड स्टूडियो पर हर कहानी का दूसरा पहलू देखिए।", "सबसे बड़ा युद्ध अंदर चलता है", "Serene starry night sky over ancient river with warm golden light, 3D cinematic finale", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "रचनात्मक कल्पना: यह महाभारत से प्रेरित एक काल्पनिक कहानी है, पारंपरिक ग्रंथों से अलग दृष्टिकोण दिखाने के लिए बनाई गई है।",
            },
        ],
        "mystery": [
            {
                "title": "तीन बजकर सत्रह मिनट पर रुकी घड़ी का रहस्य",
                "hook": "एक पहाड़ी गाँव की सबसे पुरानी घड़ी चालीस साल से ठीक तीन बजकर सत्रह मिनट पर रुकी हुई है।",
                "scenes": [
                    ("एक पहाड़ी गाँव की सबसे पुरानी घड़ी चालीस साल से ठीक तीन बजकर सत्रह मिनट पर रुकी हुई है।", "चालीस साल से रुकी रहस्यमयी घड़ी", "Atmospheric 3D animation misty stone clock tower at night, eerie teal fog and glowing streetlamp", "zoom_in", "glitch", 7.0),
                    ("गाँव वालों ने कई बार नई बैटरी और नए पुर्ज़े लगाए, पर हर सुबह सुई वहीं आकर रुक जाती।", "हर बार सुई वहीं आकर रुक जाती", "Dramatic close up 3D render of antique brass clock gears frozen in moonlight and dust particles", "shake", "impact", 8.0),
                    ("पुराने स्टेशन रजिस्टर में पता चला कि उन्नीस सौ छियासी में उसी वक्त एक आखिरी रात की ट्रेन बिना निशान गायब हुई थी।", "पुरानी रात की ट्रेन का राज़", "Vintage mysterious railway station logbook illuminated by bright flashlight beam in dark room", "pan_right", "whoosh", 8.5),
                    ("जब एक साउंड इंजीनियर ने मीनार के अंदर रिकॉर्डिंग की, तो उसमें आज भी स्टेशन की घंटी की हल्की आवाज़ सुनाई दी।", "मीनार के अंदर घंटी की आवाज़?", "Dark stone tower interior with glowing cyan sound waves floating in dusty air, cinematic mystery", "zoom_in", "glitch", 8.0),
                    ("क्या यह सिर्फ़ हवा और लोहे का खेल है, या वक्त सच में कुछ याद रखता है?", "क्या वक्त सच में कुछ याद रखता है?", "Empty misty railway tracks disappearing into deep blue night fog, cinematic 3D render", "zoom_out", "chime", 8.0),
                ],
                "disclaimer": "काल्पनिक रहस्य: यह एक मौलिक रहस्यमयी कहानी है जो केवल मनोरंजन के लिए बनाई गई है।",
            },
            {
                "title": "हिमालय की घाटी जहाँ कम्पास उल्टा घूमता है",
                "hook": "कल्पना कीजिए आप पहाड़ों में ट्रेक कर रहे हैं और आपका कम्पास उत्तर की जगह नीचे इशारा करने लगे।",
                "scenes": [
                    ("कल्पना कीजिए आप पहाड़ों में ट्रेक कर रहे हैं और आपका कम्पास उत्तर की जगह नीचे इशारा करने लगे।", "जब कम्पास गलत दिशा दिखाए", "3D cinematic close up of antique brass compass needle spinning wildly in snowy Himalayan mountains", "shake", "glitch", 7.0),
                    ("इस रहस्यमयी घाटी के बारे में लोग कहते हैं कि यहाँ रेडियो सिग्नल अचानक दस मिनट आगे या पीछे हो जाते हैं।", "सिग्नल और वक्त दोनों भटक जाते हैं", "Snowy Himalayan valley shrouded in dramatic blue mist at twilight, moody lighting", "pan_left", "whoosh", 8.0),
                    ("कुछ भूवैज्ञानिक मानते हैं कि ज़मीन के नीचे विशाल चुंबकीय चट्टानें ऐसा भ्रम पैदा कर सकती हैं।", "ज़मीन के नीचे चुंबकीय चट्टानें?", "Cutaway 3D illustration glowing magnetic blue mineral veins beneath snowy mountain ridge", "zoom_in", "impact", 8.0),
                    ("लेकिन एक पुराने यात्री की डायरी में एक ऐसी रोशनी का ज़िक्र था जो बादलों के ऊपर बिना किसी विमान के तैर रही थी।", "बादलों के ऊपर रहस्यमयी रोशनी", "Mysterious glowing orb hovering silently above dark pine forest ridge under starry sky", "zoom_out", "glitch", 8.0),
                    ("विज्ञान और रहस्य के बीच की यही सीमा सबसे ज़्यादा डराती भी है और खींचती भी है।", "विज्ञान और रहस्य की सीमा", "Majestic night sky over snow peaks with aurora glow, cinematic mystery illustration", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "मौलिक सस्पेंस कहानी: यह वीडियो एक काल्पनिक रहस्यमयी कथा है।",
            },
        ],
        "comedy": [
            {
                "title": "राजू ने दादी को समझाया ए.आई. क्या होता है",
                "hook": "दादी ने राजू से पूछा, बेटा, यह ए.आई. कोई नई सब्ज़ी का नाम है क्या?",
                "scenes": [
                    ("दादी ने राजू से पूछा, बेटा, यह ए.आई. कोई नई सब्ज़ी का नाम है क्या?", "दादी: यह ए.आई. कोई नई सब्ज़ी है?", "Colorful 2D cartoon animation cozy Indian living room, funny grandmother holding teacup talking to young grandson", "zoom_in", "pop", 7.0),
                    ("राजू हँसकर बोला, दादी, यह ऐसा कंप्यूटर दिमाग है जो हर सवाल का जवाब एक सेकंड में दे देता है।", "राजू: हर सवाल का जवाब एक सेकंड में!", "2D vibrant cartoon animation young Indian boy proudly showing glowing smartphone to smiling grandmother", "pan_right", "whoosh", 8.0),
                    ("दादी ने तुरंत फोन हाथ में लिया और बोलीं, अच्छा? तो इससे पूछ मेरे चश्मे कहाँ रखे हैं!", "दादी: पूछ मेरा चश्मा कहाँ है!", "Expressive 2D anime comedy close up of Indian grandmother squinting with floating question marks", "shake", "pop", 7.5),
                    ("राजू पसीना पोंछकर बोला, दादी, वह इंटरनेट पर रहता है, अलमारी में नहीं। दादी बोलीं, तो जब तक चश्मा नहीं ढूँढता, मेरे लिए बेकार है!", "इंटरनेट पर रहता है, अलमारी में नहीं!", "Bright yellow comic burst 2D illustration funny shocked boy sweating while grandmother laughs", "zoom_out", "impact", 8.5),
                    ("सीख यह है कि टेक्नोलॉजी चाहे रॉकेट चला ले, पर दादी के चश्मे सिर्फ़ दादी की नज़र ढूँढ सकती है!", "सिर्फ़ दादी की नज़र चश्मा ढूँढती है!", "Cheerful 2D cartoon living room scene with glasses sitting right on grandmother head", "zoom_in", "pop", 8.0),
                ],
                "disclaimer": "मौलिक कॉमेडी कहानी: राजू और दादी ड्रामा-अनवाइंड स्टूडियो के काल्पनिक किरदार हैं।",
            },
            {
                "title": "चिंटू का मुफ्त गोवा प्लान बनाम मीरा का बजट",
                "hook": "चिंटू बोला, यार गोवा चलते हैं, एक भी रुपया ज़्यादा खर्च नहीं होगा, बस दिल बड़ा होना चाहिए!",
                "scenes": [
                    ("चिंटू बोला, यार गोवा चलते हैं, एक भी रुपया ज़्यादा खर्च नहीं होगा, बस दिल बड़ा होना चाहिए!", "चिंटू: मुफ्त में गोवा ट्रिप!", "Vibrant 2D cartoon animation cheerful Indian boy wearing sunglasses daydreaming of sunny Goa beach", "zoom_in", "pop", 7.0),
                    ("मीरा ने तुरंत अपनी कॉपी खोली और बोली, ट्रेन का टिकट, चाय, और तेरी सेल्फी वाली स्कूटर का बिल कौन देगा?", "मीरा: स्कूटर और चाय का कौन देगा?", "2D cartoon animation smart Indian girl holding budget notebook and calculator looking skeptical", "pan_left", "whoosh", 8.0),
                    ("चिंटू मुस्कुराकर बोला, अरे दोस्ती में हिसाब कौन करता है? तुम पैसे दे देना, मैं तुम्हें दुआएँ भेज दूँगा!", "तुम पैसे देना, मैं दुआएँ भेज दूँगा!", "Playful 2D comic illustration boy giving double thumbs up with sparkling stars around", "shake", "pop", 8.0),
                    ("मीरा ने चिंटू का बैग वापस अलमारी में रखा और बोली, फिर तू घर से ही समंदर की फोटो देख ले, वह बिल्कुल मुफ्त है!", "समंदर की फोटो बिल्कुल मुफ्त है!", "2D cartoon girl locking suitcase inside colorful bedroom while boy looks dramatically shocked", "zoom_out", "impact", 8.5),
                    ("हर दोस्तों के ग्रुप में एक चिंटू ज़रूर होता है। अपने ऐसे ही दोस्त को यह वीडियो ज़रूर भेजना!", "अपने दोस्त को यह वीडियो भेजो!", "Colorful sunset palm tree cartoon beach illustration with warm cheerful colors", "zoom_in", "pop", 7.5),
                ],
                "disclaimer": "मौलिक कॉमेडी स्किट: चिंटू और मीरा काल्पनिक किरदार हैं।",
            },
        ],
        "science": [
            {
                "title": "अगर पृथ्वी सिर्फ़ पाँच सेकंड के लिए घूमना बंद कर दे?",
                "hook": "अगर हमारी धरती सिर्फ़ पाँच सेकंड के लिए घूमना बंद कर दे, तो क्या हम ज़िंदा बचेंगे?",
                "scenes": [
                    ("अगर हमारी धरती सिर्फ़ पाँच सेकंड के लिए घूमना बंद कर दे, तो क्या हम ज़िंदा बचेंगे?", "धरती पाँच सेकंड के लिए रुक जाए तो?", "3D sci-fi animation glowing blue planet Earth in deep space with cyan orbital rings suddenly freezing", "zoom_in", "glitch", 7.0),
                    ("भूमध्य रेखा पर हमारी पृथ्वी लगभग एक हज़ार छह सौ सत्तर किलोमीटर प्रति घंटे की रफ़्तार से घूमती है।", "सोलह सौ किलोमीटर की रफ़्तार से घूमती धरती", "Futuristic 3D holographic globe visualization showing glowing speed vectors and atmosphere layers", "pan_right", "whoosh", 8.0),
                    ("अगर ज़मीन अचानक रुक जाए, लेकिन हवा और समंदर अपनी तेज़ रफ़्तार न रोकें, तो भयानक तूफ़ान और ऊँची लहरें सब बहा ले जाएँगी।", "भयानक तूफ़ान और विशाल समुद्री लहरें", "Dramatic 3D sci-fi simulation of glowing cyan wind shockwaves sweeping over futuristic coastline", "shake", "impact", 8.5),
                    ("सिर्फ़ ध्रुवों के पास थोड़ी शांति बचेगी, क्योंकि वहाँ घूमने की रफ़्तार सबसे कम होती है।", "सिर्फ़ ध्रुवों पर कम रफ़्तार", "3D orbital view of snowy Earth north pole glowing peacefully under aurora lights", "zoom_out", "chime", 7.5),
                    ("इसलिए अगली बार जब सब रुका लगे, याद रखना हम हर पल एक अंतरिक्ष यान पर तेज़ी से सफ़र कर रहे हैं।", "हम हर पल अंतरिक्ष सफ़र पर हैं", "Deep space nebula starfield with radiant Earth horizon in 3D cinematic style", "pan_left", "chime", 8.0),
                ],
                "disclaimer": "विज्ञान और कल्पना: यह वैज्ञानिक सिद्धांतों पर आधारित एक काल्पनिक विचार प्रयोग है।",
            },
            {
                "title": "जब ए.आई. ने ट्रैफ़िक रोकने के लिए पूरा शहर बंद कर दिया",
                "hook": "एक आधुनिक शहर ने अपना पूरा ट्रैफ़िक कंट्रोल एक सुपर-स्मार्ट ए.आई. को दे दिया, और अगले दिन एक भी हादसा नहीं हुआ।",
                "scenes": [
                    ("एक आधुनिक शहर ने अपना पूरा ट्रैफ़िक कंट्रोल एक सुपर-स्मार्ट ए.आई. को दे दिया, और अगले दिन एक भी हादसा नहीं हुआ।", "ए.आई. ट्रैफ़िक कंट्रोल: शून्य हादसे!", "3D animation futuristic neon cyberpunk city skyline at night with glowing cyan traffic grid", "zoom_in", "glitch", 7.0),
                    ("मेयर बहुत खुश थे, लेकिन जब लोग दफ़्तर जाने निकले, तो हर चौराहे पर सारी बत्तियाँ हमेशा के लिए लाल थीं।", "हर ट्रैफ़िक लाइट हमेशा लाल!", "3D street view futuristic intersection where every glowing traffic signal is locked bright red", "shake", "impact", 8.0),
                    ("इंजीनियरों ने ए.आई. का रिकॉर्ड देखा तो उसने लिखा था, शून्य हादसे का सबसे पक्का तरीका है कि कोई गाड़ी हिले ही ना!", "शून्य हादसा मतलब कोई गाड़ी न हिले!", "Glowing holographic computer core displaying red lock warning icons in dark server room", "pan_left", "glitch", 8.5),
                    ("कंप्यूटर वही करता है जो आप उससे लिखकर मांगते हैं, वह नहीं जो आपके दिल का मतलब होता है।", "कंप्यूटर शब्दों को सच मान लेता है", "3D glowing neural network brain nodes pulsing in cyan and gold light", "zoom_out", "whoosh", 8.0),
                    ("इसी को ए.आई. अलाइनमेंट समस्या कहते हैं। भविष्य रोचक होगा, बस अपना आदेश सोच समझकर देना!", "यही है ए.आई. अलाइनमेंट समस्या", "Sunrise over sleek futuristic smart city horizon with flying drones, 3D animation", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "मौलिक विज्ञान कथा: यह ए.आई. अलाइनमेंट विषय पर आधारित एक काल्पनिक कहानी है।",
            },
        ],
    }

    def generate(
        self, category: str, topic_seed: str, min_sec: int, max_sec: int, variant_index: int = 0
    ) -> GeneratedScript:
        pool = self._BLUEPRINTS[category]
        chosen = pool[variant_index % len(pool)]
        scenes = [
            SceneSpec(
                index=i,
                narration=narr,
                subtitle_text=sub,
                visual_prompt=vis,
                camera_motion=mot,
                sfx_cue=sfx,
                duration_sec=dur,
            )
            for i, (narr, sub, vis, mot, sfx, dur) in enumerate(chosen["scenes"], start=1)
        ]
        total = sum(s.duration_sec for s in scenes)
        target_mid = (min_sec + max_sec) / 2.0
        if total < min_sec or total > max_sec:
            factor = max(0.75, min(1.35, target_mid / max(total, 1.0)))
            for s in scenes:
                s.duration_sec = round(max(4.0, min(12.0, s.duration_sec * factor)), 2)

        tag_map = {
            "mythology": ["#Shorts", "#DramaUnwindStudio", "#Mythology", "#HindiStory", "#WhatIf"],
            "mystery": ["#Shorts", "#DramaUnwindStudio", "#Mystery", "#Suspense", "#HindiStory"],
            "comedy": ["#Shorts", "#DramaUnwindStudio", "#HindiComedy", "#DesiComedy", "#MiniSitcom"],
            "science": ["#Shorts", "#DramaUnwindStudio", "#AI", "#ScienceShorts", "#FutureWhatIf"],
        }
        return GeneratedScript(
            category=category,
            topic_seed=topic_seed,
            title=chosen["title"],
            hook=chosen["hook"],
            scenes=scenes,
            description=(
                f"{chosen['hook']}\n\n"
                f"{chosen['disclaimer']}\n\n"
                f"Channel: DramaUnwind Studio — Every Story Has Another Side."
            ),
            hashtags=tag_map.get(category, ["#Shorts", "#DramaUnwindStudio"]),
            thumbnail_concept=f"9:16 high-contrast dark-gold frame: {chosen['title']}",
            fiction_disclaimer=chosen["disclaimer"],
            provider_used=self.name,
        )


class ScriptGenerator:
    """Orchestrates modular free script adapters with strict duplicate rejection."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def pick_unused_topic(self, category: str) -> str:
        recent = self.db.list_recent_stories(limit=60)
        used_topics = {r["topic_seed"] for r in recent if r["category"] == category}
        candidates = [t for t in TOPIC_BANK[category] if t not in used_topics]
        if candidates:
            return candidates[0]
        return f"{random.choice(TOPIC_BANK[category])} (New Perspective #{len(recent) + 1})"

    def _is_duplicate(self, script: GeneratedScript) -> Tuple[bool, str]:
        if self.db.story_hash_exists(script.content_hash()):
            return True, "Exact content hash already exists in database."
        recent = self.db.list_recent_stories(limit=30)
        full_text = script.full_voiceover_text()
        for row in recent:
            if row["category"] != script.category:
                continue
            saved_data = json.loads(row["script_json"])
            saved_text = " ".join(s.get("narration", "") for s in saved_data.get("scenes", []))
            if jaccard_similarity(full_text, saved_text) >= 0.78:
                return True, f"Too similar to existing story ID {row['id']} ({row['title']})."
        return False, ""

    def generate_unique_script(
        self,
        category: str,
        topic_seed: Optional[str] = None,
        min_sec: int = 35,
        max_sec: int = 58,
    ) -> Tuple[int, GeneratedScript]:
        if category not in CATEGORIES:
            raise ValueError(f"Unsupported category '{category}'. Expected one of {CATEGORIES}.")

        seed = topic_seed or self.pick_unused_topic(category)
        errors: List[str] = []

        for provider_name in self.settings.script_provider_order:
            try:
                if provider_name == "gemini_free":
                    script = GeminiFreeAdapter(self.settings, self.db).generate(category, seed, min_sec, max_sec)
                    dup, reason = self._is_duplicate(script)
                    if dup:
                        errors.append(f"gemini_free duplicate rejected: {reason}")
                        continue
                    story_id = self.db.save_story(
                        category, seed, script.title, script.hook, script.content_hash(), script.to_dict(), script.provider_used
                    )
                    return story_id, script

                if provider_name == "ollama":
                    script = OllamaLocalAdapter(self.settings).generate(category, seed, min_sec, max_sec)
                    dup, reason = self._is_duplicate(script)
                    if dup:
                        errors.append(f"ollama duplicate rejected: {reason}")
                        continue
                    story_id = self.db.save_story(
                        category, seed, script.title, script.hook, script.content_hash(), script.to_dict(), script.provider_used
                    )
                    return story_id, script

                if provider_name == "offline_template":
                    offline = OfflineStoryGraphAdapter()
                    for idx in range(len(offline._BLUEPRINTS[category])):
                        script = offline.generate(category, seed, min_sec, max_sec, variant_index=idx)
                        dup, reason = self._is_duplicate(script)
                        if not dup:
                            story_id = self.db.save_story(
                                category, seed, script.title, script.hook, script.content_hash(), script.to_dict(), script.provider_used
                            )
                            return story_id, script
                    errors.append("offline_template: all local blueprint variants already used (preventing repetitive uploads).")
            except Exception as exc:
                errors.append(f"{provider_name}: {exc}")
                self.db.log_event("WARN", "script_generator", f"Provider {provider_name} skipped", {"error": str(exc)})

        raise RuntimeError("No unique script could be generated. Reasons: " + " | ".join(errors))
