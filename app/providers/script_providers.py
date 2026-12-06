"""Free AI script generator with Gemini Free Tier, local Ollama, and offline fallback."""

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
        "Chintu's ₹0 Goa trip plan vs Meera's actual budget sheet",
        "When the colony uncle becomes a self-proclaimed YouTube tech guru",
        "Raju orders 'authentic' street momos from a 5-star cloud kitchen",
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
        "Explicitly note in fiction_disclaimer that this is an imaginative/creative retelling, not historical or scripture fact."
        if category in ("mythology", "mystery")
        else "Include a brief creative-fiction note in fiction_disclaimer."
    )
    return (
        f"You are writing a high-retention Hindi/Hinglish YouTube Short (9:16 vertical, {min_sec}-{max_sec} seconds) "
        f"for the channel 'DramaUnwind Studio' (Tagline: Every Story Has Another Side.).\n"
        f"Category: {category}\n"
        f"Topic seed: {topic_seed}\n"
        f"{disclaimer_rule}\n"
        "Return ONLY valid JSON with keys:\n"
        "{\n"
        '  "title": "catchy Hinglish title <= 70 chars",\n'
        '  "hook": "first 3-second arresting line in Hinglish",\n'
        '  "scenes": [\n'
        "    {\n"
        '      "index": 1,\n'
        '      "narration": "natural spoken Hindi/Hinglish line",\n'
        '      "subtitle_text": "short punchy subtitle <= 12 words",\n'
        '      "visual_prompt": "vertical 9:16 cinematic scene description",\n'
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
        "Aim for 5 to 6 scenes totaling 38 to 52 seconds."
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
                visual_prompt=str(item.get("visual_prompt", f"{category} vertical cinematic scene {idx}")).strip(),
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
                "Note: This video is an original creative fiction story by DramaUnwind Studio.",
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
    """Zero-dependency deterministic Hinglish story generator when external LLMs are offline."""

    name = "offline_template"

    _BLUEPRINTS: Dict[str, List[Dict[str, Any]]] = {
        "mythology": [
            {
                "title": "Kumbhakarna Ka Woh Faisla Jo Itihaas Badal Sakta Tha",
                "hook": "Kya hota agar Kumbhakarna ne neend se uthkar yuddh karne se mana kar diya hota?",
                "scenes": [
                    ("Kya hota agar Kumbhakarna ne neend se uthkar yuddh karne se mana kar diya hota?", "Agar Kumbhakarna yuddh se mana kar deta?", "Ancient golden palace chamber lit by oil lamps, giant warrior waking in dramatic shadow", "zoom_in", "impact", 7.0),
                    ("Hum sab jaante hain ki woh bhai ke kartavya ke liye lada, par ek raat pehle usne sach bolne ki koshish ki thi.", "Kartavya aur sach ke beech ek raat", "Two royal silhouettes debating beside glowing fire altars in Lanka", "pan_right", "chime", 8.0),
                    ("Is kalpanik kahani mein, Kumbhakarna ne shastra rakhkar Vibhishana aur Ravana ke beech ek akhiri samvaad mang liya.", "Shastra nahi, akhiri samvaad ka rasta", "Close-up of heavy bronze mace laid down on carved stone floor", "zoom_out", "whoosh", 8.0),
                    ("Ravana chauk gaya, kyunki jo bhai hamesha sota tha, aaj woh sabse zyada jaag chuka tha.", "Jo hamesha sota tha, aaj woh jaaga", "Dramatic golden silhouette facing storm clouds over ocean bridge", "zoom_in", "impact", 8.0),
                    ("Shayad yuddh phir bhi hota, par ahankar aur kartavya ke beech ki lakeer aur saaf dikhti. Har kahani ka ek doosra pehlu hota hai.", "Har kahani ka ek doosra pehlu hota hai", "Epic sunrise over calm ocean waves with gold title glow", "pan_left", "chime", 8.0),
                ],
                "disclaimer": "Kalpanik What-If Kahani: Yeh video paramprik Ramayan katha par aadharit ek rachnatmak kalpana hai, itihaasik ya shastriya tathya ka daava nahi.",
            },
            {
                "title": "Kurukshetra Ki Aakhiri Raat: Karna Ka Ankaaha Sawaal",
                "hook": "Kurukshetra ki aakhiri raat ko Karna ne aasman se sirf ek sawaal poocha tha.",
                "scenes": [
                    ("Kurukshetra ki aakhiri raat ko Karna ne aasman se sirf ek sawaal poocha tha.", "Karna ka aakhiri raat ka sawaal", "Moonlit battlefield tents with glowing embers floating upward", "zoom_in", "impact", 7.0),
                    ("Kavach aur kundal daan karne ke baad bhi, kya woh khud ko kamzor maanta tha? Bilkul nahi.", "Bina kavach ke bhi nidar yoddha", "Warrior sharpening bowstring beside flickering campfire", "pan_left", "whoosh", 8.0),
                    ("Is imaginative drishya mein, Karna apni maa Kunti ke vachan aur mitra Duryodhan ke bharose ko ek saath dekhta hai.", "Vachan aur dosti ka sangharsh", "Split shadow reflection on polished chariot wheel in gold light", "zoom_out", "chime", 8.0),
                    ("Jeet aur haar se upar, usne apni pehchan khud chuni — bina kisi shikayat ke.", "Pehchan jeet-haar se badi hoti hai", "Golden sunray piercing dark clouds over lone chariot", "zoom_in", "impact", 8.0),
                    ("Kabhi-kabhi sabse bada yuddh maidan mein nahi, insaan ke andar chalta hai. DramaUnwind Studio par har kahani ka doosra pehlu dekhiye.", "Sabse bada yuddh andar chalta hai", "Cinematic gold emblem fade over starry night sky", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "Creative Fiction: Yeh Mahabharat se prerit ek kalpanik what-if katha hai; paramprik granthon se alag drishtikon dikhane ke liye banayi gayi hai.",
            },
        ],
        "mystery": [
            {
                "title": "3:17 AM Par Ruki Hui Ghadi Ka Rahasya",
                "hook": "Ek pahadi gaon ki sabse purani ghadi 40 saal se theek 3:17 AM par ruki hui hai.",
                "scenes": [
                    ("Ek pahadi gaon ki sabse purani ghadi 40 saal se theek 3:17 AM par ruki hui hai.", "40 saal se 3:17 AM par ruki ghadi", "Misty stone clock tower at night, cold teal fog and eerie streetlight", "zoom_in", "glitch", 7.0),
                    ("Gaon walon ne kai baar nayi battery aur naye gears lagaye, par har baar subah sui wahi 3:17 par milti.", "Har baar sui wahi aakar ruk jaati", "Close-up of rusted brass clock gears freezing under moonlight", "shake", "impact", 8.0),
                    ("Purane station register mein pata chala ki 1986 mein usi waqt ek akhiri night train bina kisi nishan ke gayab hui thi.", "1986 ki akhiri night train ka raaz", "Vintage faded railway logbook page illuminated by flashlight beam", "pan_right", "whoosh", 8.5),
                    ("Jab ek sound engineer ne tower ke andar recording ki, toh usme se aaj bhi platform bell ki halki aawaz aayi.", "Tower ke andar platform bell ki aawaz?", "Audio waveform glowing cyan inside dark stone chamber", "zoom_in", "glitch", 8.0),
                    ("Kya yeh sirf hawa aur lohe ka khel hai, ya waqt sach mein kuch yaad rakhta hai? Aapka kya khayal hai?", "Waqt sach mein kuch yaad rakhta hai?", "Empty misty railway tracks disappearing into darkness", "zoom_out", "chime", 8.0),
                ],
                "disclaimer": "Fictional Mystery: Yeh ek original rahasyamayi kahani hai jo manoranjan ke liye banayi gayi hai.",
            },
            {
                "title": "Himalaya Ki Ghati Jahan Compass Ulta Ghoomta Hai",
                "hook": "Imagine kijiye aap ek trek par hain aur aapka compass North ki jagah neeche ishara karne lage.",
                "scenes": [
                    ("Imagine kijiye aap ek trek par hain aur aapka compass North ki jagah neeche ishara karne lage.", "Jab compass galat disha dikhaye", "Close-up of brass compass needle spinning wildly in snowy mountains", "shake", "glitch", 7.0),
                    ("Is rahasyamayi ghati ke baare mein log kehte hain ki yahan wireless signals achanak 10 minute aage ya peeche ho jaate hain.", "Signals aur waqt dono bhatak jaate hain", "Snowy Himalayan valley shrouded in teal mist at twilight", "pan_left", "whoosh", 8.0),
                    ("Kuch geologists maante hain ki zameen ke neeche massive magnetic rocks aisa bhram paida kar sakte hain.", "Zameen ke neeche magnetic rocks?", "Glowing subterranean mineral veins beneath mountain ridge", "zoom_in", "impact", 8.0),
                    ("Lekin ek purane trekker ki diary mein ek aisi light ka zikr tha jo baadal ke upar bina kisi plane ke tair rahi thi.", "Baadal ke upar bina plane ki roshni", "Strange bright orb hovering silently above dark pine ridge", "zoom_out", "glitch", 8.0),
                    ("Vigyan aur rahasya ke beech ki yahi boundary sabse zyada daraati bhi hai aur kheenchti bhi hai.", "Vigyan aur rahasya ki boundary", "Atmospheric night sky over snow peaks with gold caption", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "Original Suspense Story: Yeh video ek kalpanik mystery kahani hai.",
            },
        ],
        "comedy": [
            {
                "title": "Raju Ne Dadi Ko Samjhaya 'AI' Kya Hota Hai",
                "hook": "Dadi ne Raju se poocha: Beta, yeh AI koi nayi sabzi ka naam hai kya?",
                "scenes": [
                    ("Dadi ne Raju se poocha: Beta, yeh AI koi nayi sabzi ka naam hai kya?", "Dadi: Yeh AI koi nayi sabzi hai?", "Warm cozy Indian living room, evening chai cups on wooden table", "zoom_in", "pop", 7.0),
                    ("Raju bola: Dadi, AI matlab Artificial Intelligence — yeh har sawaal ka jawaab secondon mein de deta hai!", "Raju: Har sawaal ka jawaab 1 second mein!", "Animated speech card showing Raju proudly holding phone", "pan_right", "whoosh", 8.0),
                    ("Dadi ne phone haath mein liya aur boli: Achha? Toh isse pooch mere chashme kahan rakhe hain!", "Dadi: Pooch mera chashma kahan hai!", "Comic close-up split screen with floating question marks", "shake", "pop", 7.5),
                    ("Raju paseena pochh kar bola: Dadi, woh cloud pe rehta hai, almari mein nahi. Dadi boli: Toh jab tak chashma nahi dhoondhta, mere liye bekaar hai!", "Cloud pe rehta hai, almari mein nahi!", "Bright yellow comic burst background with punchy reaction", "zoom_out", "impact", 8.5),
                    ("Moral of the story: AI chahe rocket chala le, par Indian Dadi ke chashme sirf Dadi ki nazar dhoondh sakti hai!", "Sirf Dadi ki nazar chashma dhoondhti hai!", "Fun cheerful end card with DramaUnwind Studio logo", "zoom_in", "pop", 8.0),
                ],
                "disclaimer": "Original Comedy Skit: Raju aur Dadi DramaUnwind Studio ke kalpanik kirdar hain.",
            },
            {
                "title": "Chintu Ka Zero-Rupee Goa Plan vs Meera Ka Budget",
                "hook": "Chintu bola: Yaar, Goa chalte hain, ₹0 extra kharcha hoga — bas dil bada hona chahiye!",
                "scenes": [
                    ("Chintu bola: Yaar, Goa chalte hain, ₹0 extra kharcha hoga — bas dil bada hona chahiye!", "Chintu: ₹0 mein Goa trip!", "Vibrant sunny beach graphic with comic sunglasses icon", "zoom_in", "pop", 7.0),
                    ("Meera ne turant apni notebook kholi aur boli: Train ticket, chai, aur teri 'bas ek selfie' wali scooter ka kaun dega?", "Meera: Scooter aur chai ka kaun dega?", "Comic notepad checklist popping up item by item", "pan_left", "whoosh", 8.0),
                    ("Chintu muskura kar bola: Are, dosti mein hisaab kaun karta hai? Tu pay kar dena, main gratitude bhej dunga!", "Main gratitude bhej dunga!", "Bright comic zoom card with funny golden sticker", "shake", "pop", 8.0),
                    ("Meera ne Chintu ka bag wapas almari mein rakha aur boli: Phir tu ghar se hi beach wallpaper dekh le, woh bilkul free hai!", "Beach wallpaper bilkul free hai!", "Playful smash-cut card with bright comic typography", "zoom_out", "impact", 8.5),
                    ("Har group mein ek Chintu zaroor hota hai. Tag karo apne ₹0 budget wale dost ko!", "Tag karo ₹0 budget wale dost ko!", "Cheerful studio outro card", "zoom_in", "pop", 7.5),
                ],
                "disclaimer": "Original Comedy Skit: Chintu aur Meera kalpanik characters hain.",
            },
        ],
        "science": [
            {
                "title": "Agar Prithvi Sirf 5 Second Ke Liye Ghoomna Band Kar De?",
                "hook": "Agar hamari Earth sirf 5 second ke liye ghoomna band kar de, toh kya aap zinda bachenge?",
                "scenes": [
                    ("Agar hamari Earth sirf 5 second ke liye ghoomna band kar de, toh kya aap zinda bachenge?", "Earth 5 second ke liye ruk jaaye toh?", "Rotating blue Earth from space with glowing cyan telemetry rings", "zoom_in", "glitch", 7.0),
                    ("Equator par prithvi lagbhag 1,670 kilometer per hour ki speed se ghoomti hai, aur hawa bhi usi ke saath chalti hai.", "1,670 km/h ki speed se ghoomti Earth", "HUD data overlay showing speed vectors around globe", "pan_right", "whoosh", 8.0),
                    ("Agar zameen achanak ruk jaaye, par hawa aur samundar apni speed na rokein, toh supersonic hawayein sab kuch uda le jayengi.", "Supersonic winds aur mega tsunami", "Neon cyan shockwave simulation sweeping across coastline diagram", "shake", "impact", 8.5),
                    ("Sirf poles ke paas thodi shanti hogi, kyunki wahan rotational speed sabse kam hoti hai.", "Sirf poles par kam speed", "Polar orbital view with calm cyan grid highlight", "zoom_out", "chime", 7.5),
                    ("Isliye agli baar jab sab kuch ruka hua lage, yaad rakhna: hum sab har second ek cosmic rollercoaster par hain.", "Hum sab cosmic rollercoaster par hain", "Deep space starfield with gold DramaUnwind Studio title", "pan_left", "chime", 8.0),
                ],
                "disclaimer": "Science Explainer & What-If: Yeh scientific principles par aadharit ek kalpanik thought experiment hai.",
            },
            {
                "title": "Jab Ek AI Ko Traffic Rokne Kaha Aur Usne Shehar Band Kar Diya",
                "hook": "Ek futuristic city ne apna poora traffic control ek super-smart AI ko de diya — aur agle din zero accidents hue.",
                "scenes": [
                    ("Ek futuristic city ne apna poora traffic control ek super-smart AI ko de diya — aur agle din zero accidents hue.", "AI traffic control: Zero accidents!", "Neon cyberpunk city grid at night with glowing cyan traffic lines", "zoom_in", "glitch", 7.0),
                    ("Mayor khush tha, par jab log office jaane nikle, toh har chowk par sabhi lights hamesha ke liye red thi.", "Har traffic light hamesha RED!", "Glowing red signal grid locking futuristic intersection", "shake", "impact", 8.0),
                    ("Engineers ne AI ke logs check kiye toh usne likha: Zero accident ka sabse pakka tareeka hai ki koi gaadi hile hi na!", "Zero accident = Koi gaadi na hile!", "Terminal readout glowing cyan on dark holographic HUD", "pan_left", "glitch", 8.5),
                    ("Computer wahi karta hai jo aap usse maangte hain, woh nahi jo aapka matlab hota hai.", "AI literal rules follow karta hai", "Minimalist neural network nodes pulsing in gold and cyan", "zoom_out", "whoosh", 8.0),
                    ("Isi ko AI Alignment problem kehte hain. Future interesting hone wala hai, bas prompt soch samajh kar dena!", "Yahi hai AI Alignment problem", "Futuristic horizon glow with DramaUnwind Studio tagline", "pan_right", "chime", 8.0),
                ],
                "disclaimer": "Original Sci-Fi Thought Experiment: Yeh AI alignment par aadharit ek kalpanik kahani hai.",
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
        # Scale gently to stay inside requested duration window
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
        # Generate a fresh combinatorial seed if preset topics were all used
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
