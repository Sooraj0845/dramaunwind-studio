"""Export all 75 Secret Wars episodes into 10 movie-style 16:9 JSON manifests under episodes/."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data.secret_wars import get_prediction_episodes, get_saga_episodes  # noqa: E402

EPISODES_DIR = ROOT / "episodes"


def clean_for_longform(text: str) -> str:
    """Strip Shorts-only 'Part X' / comment / subscribe prompts so long-form flows like a movie."""
    t = text.strip()
    # Replace common Shorts outro tags cleanly
    t = re.sub(r"\s*ग्रैंड फिनाले पार्ट\s*\d+!?\s*$", "।", t)
    t = re.sub(r"\s*कहानी कैसी लगी\?.*$", "।", t)
    t = re.sub(r"\s*इन दोनों में से आपकी फेवरेट Secret Wars कौन सी है\?.*$", "।", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*में\s*(?:देखिए|जानो|मिलिए|देखो|खुलेगा|चमत्कार\s*देखो|जादू\s*देखो|सबसे\s*बड़ा\s*मोड़|नया\s*बैटलवर्ल्ड|आज\s*का\s*हाल|आखिरी\s*भिड़ंत|इनकर्ज़न\s*शुरू|आखिरी\s*रात|डूम\s*का\s*सबसे\s*डरावना\s*सीन|दो\s*स्पाइडर-मैन|मेफिस्टो\s*की\s*एंट्री)[^।!?]*[!।?]*", "।", t)
    t = re.sub(r"\s*[—–-]\s*पार्ट\s*\d+[^।!?]*[!।?]*", "।", t)
    t = re.sub(r"\s*पहले देखो पार्ट\s*\d+[^।!?]*[!।?]*", "।", t)
    t = re.sub(r"\s*अगले पार्ट में आ रहा है\s*", " यहीं आता है ", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*से\s*", " अब से ", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*देखो[!।?]*", "।", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*में\s*", " आगे चलकर ", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*[!।?]*\s*$", "।", t)
    t = re.sub(r"\s*पार्ट\s*\d+\s*", " ", t)
    t = re.sub(r"\s*सिर्फ़ 60 सेकंड में[!।]*", "!", t)
    t = re.sub(r"\s*Part\s*\d+[^।!?]*[!।?]*", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"\s+([।!?])", r"\1", t)
    t = re.sub(r"[।]{2,}", "।", t)
    t = re.sub(r"\s*[—–-]\s*।$", "।", t)
    return t

SPECS: List[Dict] = [
    {
        "id": "ep01",
        "range": (1, 7),
        "title": "Secret Wars Ep 1: Jab Villain Jeet Gaya — God Emperor Doom | Hindi Story",
        "cold_open": "धुआँ, टूटे हुए तारे... और एक चीख़, जो पूरे ब्रह्मांड में गूँज उठी। उस रात न कोई अवेंजर बचा, न कोई उम्मीद। जब आखिरी रौशनी बुझी, तो सिंहासन पर सिर्फ़ एक साया बैठा था — गॉड एम्परर डूम।",
        "outro": "आसमान गरज उठा... दूर से गिरता हुआ वो भारी हथौड़ा मदद नहीं, मौत की आहट था। क्या स्टीव इस जाल से बच पाएगा? अगले अध्याय में शुरू होगा असली युद्ध।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, shattering multiverse sky fracturing into emerald and gold rifts above a towering gothic obsidian citadel, dramatic volumetric rim lighting, drifting embers, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, stormy sky splitting open as a glowing metallic war hammer crashes onto fractured stone, emerald lightning cliffhanger, no text",
    },
    {
        "id": "ep02",
        "range": (8, 15),
        "title": "Secret Wars Ep 2: Aakhiri Bagawat Aur Doom Ka Patan | Hindi Story",
        "cold_open": "बर्फीली ज़मीन काँप रही थी। हज़ारों बिजली के बादलों के बीच, एक अकेला योद्धा उस राजा की सेना के सामने खड़ा था जिसने पूरे मल्टीवर्स को गुलाम बना रखा था।",
        "outro": "सफेद रौशनी थमी, और सदियों की कैद टूट गई। डूम का ताज राख में मिल चुका था... पर असली शुरुआत 1984 के एक रहस्यमयी अरीना से हुई थी।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, lone hooded warrior silhouette on cracked icy plain before an endless storm army under emerald-gold lightning, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, brilliant white-gold dawn breaking across a shattered dark iron crown lying in drifting ashes, no text",
    },
    {
        "id": "ep03",
        "range": (16, 22),
        "title": "Secret Wars Ep 3: 1984 — Jis Raat Saare Heroes Gayab Hue | Hindi Story",
        "cold_open": "अप्रैल 1984... न्यूयॉर्क के सेंट्रल पार्क में रात अचानक दिन जैसी सफेद हो गई। एक पल में धरती के सबसे ताकतवर योद्धा एक अनजान ग्रह पर पहुँच गए।",
        "outro": "पहाड़ों के ऊपर दो महाशक्तियाँ आमने-सामने आ खड़ी हुई थीं। अब यह जंग सिर्फ़ ताकत की नहीं, अहंकार और छल की थी।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, 1980s city park blasted by towering white-cyan teleportation beam pulling silhouettes upward, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, two colossal cosmic armored silhouettes facing across a volcanic chasm beneath purple lightning, no text",
    },
    {
        "id": "ep04",
        "range": (23, 29),
        "title": "Secret Wars Ep 4: Battleworld Ka Sabse Bada Dhokha | Hindi Story",
        "cold_open": "जंग के मैदान में सबसे गहरा घाव दुश्मन की तलवार से नहीं... अपने ही कैंप की गद्दारी से लगता है। दूर से एक ग्रह खाने वाली छाया उतर रही थी।",
        "outro": "उस आग और राख के बीच एक ऐसी दोस्ती जन्म ले चुकी थी, जो आने वाली सबसे बड़ी कुर्बानी की नींव बनेगी।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, shadowed canyon camp lit by war fires as a colossal alien starship eclipse descends overhead, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, ember-lit ridge with two weary silhouettes overlooking a burning alien horizon, no text",
    },
    {
        "id": "ep05",
        "range": (30, 37),
        "title": "Secret Wars Ep 5: Black Suit, Tower Of Doom Aur Kurbani | Hindi Story",
        "cold_open": "अंधेरे तहखाने की एक टूटी मशीन... और उसके अंदर छुपे एक जीवित काले साए ने हमेशा के लिए इतिहास बदल दिया।",
        "outro": "जहाज़ घर तो लौट आया, पर बैटलवर्ल्ड की कहानी खत्म नहीं हुई थी... क्योंकि द बियॉन्डर खुद धरती पर उतरने वाला था।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, dark alien laboratory chamber with a glowing sphere releasing rippling liquid obsidian tendrils, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, gleaming starship streaking toward blue Earth while a white rift opens in its wake, no text",
    },
    {
        "id": "ep06",
        "range": (38, 45),
        "title": "Secret Wars Ep 6: Secret Wars II — Beyonder Dharti Par | Hindi Story",
        "cold_open": "जिसके एक इशारे पर आकाशगंगाएँ झुकती थीं, वो सर्वशक्तिमान आज एक भीड़ भरी सड़क पर इंसान बनकर खड़ा था।",
        "outro": "टाइम लूप टूटा, विस्फोट थमा — पर दशकों बाद आसमान में एक दूसरी पृथ्वी उतरने वाली थी।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, luminous white-suited silhouette standing alone in rain-soaked neon city street at midnight, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, blinding golden-blue time vortex collapsing into darkness above floating debris, no text",
    },
    {
        "id": "ep07",
        "range": (46, 53),
        "title": "Secret Wars Ep 7: Incursions — Do Prithviyon Ki Takkar | Hindi Story",
        "cold_open": "अगर आसमान लाल हो जाए, और ठीक तुम्हारे सिर के ऊपर एक बिल्कुल दूसरी पृथ्वी उतर आए... तो तुम क्या करोगे?",
        "outro": "घड़ी पर आखिरी सेकंड टिक रहा था। जब दोनों बची हुई पृथ्वियाँ टकराईं, तो हर कहानी सफेद राख में बदल गई।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, crimson eclipse sky with a massive second Earth descending above a futuristic skyline, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, twin glowing blue worlds inches apart erupting in blinding white cosmic lightning, no text",
    },
    {
        "id": "ep08",
        "range": (54, 61),
        "title": "Secret Wars Ep 8: 2015 Battleworld Aur Secret Ship | Hindi Story",
        "cold_open": "कोई तारा नहीं। कोई समय नहीं। बस अनंत सफेदी... और उस सन्नाटे के बीच एक ही आवाज़ गूँजी — मैं डूम हूँ।",
        "outro": "ज़मीन के नीचे से निकला वो जहाज़, और स्ट्रेंज का छिपा राज़... अब डूम का सबसे बड़ा दुश्मन उसी की दुनिया में था।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, infinite white cosmic void parting to reveal a metallic silver mask glowing emerald, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, cracked earth opening around a buried futuristic silver life-raft glowing faint blue, no text",
    },
    {
        "id": "ep09",
        "range": (62, 69),
        "title": "Secret Wars Ep 9: Do Spider-Man, Zombie Sena Aur Thanos | Hindi Story",
        "cold_open": "एक ही गलती... और डूम ने अपने इकलौते दोस्त को राख कर दिया। उधर द शील्ड के नीचे ज़ॉम्बीज़ की दहाड़ गूँज रही थी।",
        "outro": "थानोस की हड्डियाँ धूल बनकर उड़ गईं... पर ठीक उसी पल इन्फिनिटी गौंटलेट की चमक से पूरा कैसल डूम काँप उठा।",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, colossal dark fortress wall shattering as flaming hordes clash beneath red lightning, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, armored silhouette raising a glowing multicolored gauntlet before a castle courtyard, no text",
    },
    {
        "id": "ep10",
        "range": (70, 75),
        "title": "Secret Wars Ep 10: Ek Sach Se Haar — Naya Multiverse | Hindi Story",
        "cold_open": "लाखों सेनाएँ, अनगिनत शक्तियाँ और भगवान का ताज भी उस एक सच के सामने झुक गया — जिसे डूम ने खुद से छुपाया था।",
        "outro": "1984 के पहले पोर्टल से 2027 की दहलीज़ तक — हर दुनिया टूटी और फिर से उठी। अगला महायुद्ध आप कौन सा देखना चाहते हो? कमेंट में बताओ!",
        "open_prompt": "Wide 16:9 cel-shaded 3D anime frame, two rival silhouettes facing inside a glowing cosmic core with swirling golden dust, no text",
        "outro_prompt": "Wide 16:9 cel-shaded 3D anime frame, panoramic multiverse galaxy blooming with new golden-blue stars above citadel ruins, no text",
    },
]


def main() -> int:
    all_orig = list(get_prediction_episodes()) + list(get_saga_episodes())
    assert len(all_orig) == 75, f"Expected 75 episodes, got {len(all_orig)}"

    EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    for sp in SPECS:
        a, b = sp["range"]
        slice_eps = all_orig[a - 1 : b]
        scenes: List[Dict[str, str]] = [
            {
                "chapter_title": "प्रारंभ (Cold Open)",
                "narration": sp["cold_open"],
                "visual_prompt": sp["open_prompt"],
                "background_file": f"{sp['id']}_scene_000.png",
                "mood": "epic",
            }
        ]
        for orig in slice_eps:
            ch_title = orig["title"].split("–", 1)[-1].strip() if "–" in orig["title"] else orig["title"]
            for bt in orig["beats"]:
                nar = clean_for_longform(bt["hindi"])
                if not nar or len(nar.strip("।!? .,-–—")) < 6:
                    continue
                scenes.append(
                    {
                        "chapter_title": ch_title,
                        "narration": nar,
                        "visual_prompt": (
                            f"Wide 16:9 cel-shaded 3D anime frame, cinematic lighting, dynamic camera angle, "
                            f"{bt['visual_cue']}, zero text, zero logos"
                        ),
                        "background_file": f"{sp['id']}_scene_{len(scenes):03d}.png",
                        "mood": bt.get("emotion", "dramatic"),
                    }
                )
        scenes.append(
            {
                "chapter_title": "अगला अध्याय",
                "narration": sp["outro"],
                "visual_prompt": sp["outro_prompt"],
                "background_file": f"{sp['id']}_scene_{len(scenes):03d}.png",
                "mood": "cliffhanger",
            }
        )

        manifest = {
            "id": sp["id"],
            "title": sp["title"],
            "description": (
                f"{sp['title']}\n\n"
                "Secret Wars full cinematic Hindi movie narration by DramaUnwind Studio.\n"
                "Disclaimer: Unofficial fan-story / comic-lore adaptation created with AI-assisted visuals & voiceover.\n\n"
                "#SecretWars #GodEmperorDoom #MarvelHindi #HindiStory #DramaUnwindStudio"
            ),
            "tags": [
                "Secret Wars",
                "Secret Wars Hindi",
                "God Emperor Doom",
                "Avengers Secret Wars 2027",
                "Hindi Movie Story",
                "DramaUnwind Studio",
            ],
            "aspect_ratio": "16:9",
            "voice": "hi-IN-MadhurNeural",
            "voice_rate": "-4%",
            "voice_pitch": "-5Hz",
            "style": "anime-3d",
            "category_id": "24",
            "scenes": scenes,
        }
        out_path = EPISODES_DIR / f"{sp['id']}.json"
        out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        words = sum(len(s["narration"].split()) for s in scenes)
        print(f"Wrote {out_path.name}: {len(scenes)} scenes | ~{words} words | ~{words/135:.1f} min")

    # Also write a tiny 9:16 smoke test manifest for fast CPU verification
    smoke = {
        "id": "smoke_test",
        "title": "Secret Wars Smoke Test",
        "description": "Automated CI smoke test for DramaUnwind Secret Wars pipeline. #SecretWars #Shorts",
        "tags": ["Secret Wars", "Shorts", "DramaUnwind Studio"],
        "aspect_ratio": "9:16",
        "voice": "hi-IN-MadhurNeural",
        "style": "anime-3d",
        "category_id": "24",
        "scenes": [
            {
                "chapter_title": "Smoke Test",
                "narration": "आसमान चटक रहा था। उस रात डॉक्टर डूम ने पूरा मल्टीवर्स बदल दिया!",
                "visual_prompt": "Dynamic vertical cel-shaded 3D anime frame of a fracturing golden-emerald sky above an obsidian citadel, cinematic rim lighting",
                "background_file": "smoke_000.png",
                "mood": "epic",
            }
        ],
    }
    (EPISODES_DIR / "smoke_test.json").write_text(json.dumps(smoke, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Wrote episodes/smoke_test.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
