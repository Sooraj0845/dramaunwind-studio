"""Special event comedy episodes (101+) kept outside the canonical 1-100 daily queue."""

from __future__ import annotations

from typing import Dict

from app.data import EpisodeSpec, _b


SPECIAL_EPISODES: Dict[int, EpisodeSpec] = {
    101: {
        "ep": 101,
        "arc": 0,
        "arc_title": "Doomsday Release Special",
        "title": "Special 1 – Doomsday Ki Ticket",
        "location": "living_room",
        "hook": "कल डूम्सडे आ रही है! पर टिकट देखकर रमेश बेहोश!",
        "beats": [
            _b(
                "Pintu",
                "ओए रिया! कल सतरह दिसंबर को एवेंजर्स डूम्सडे रिलीज़ हो रही है! फर्स्ट डे फर्स्ट शो बुक कर!",
                sfx="whoosh",
                reaction="smug",
            ),
            _b(
                "Ria",
                "अरे हाँ! आईमैक्स की टिकट बारह सौ की और पॉपकॉर्न सात सौ का! पापा को बोल दें?",
                sfx="ding_idea",
                reaction="smug",
            ),
            _b(
                "Dadi",
                "क्या?! कल डूम्सडे यानी दुनिया खत्म होने वाली है?! राशन और मोमबत्ती जमा करो!",
                sfx="vine_boom",
                reaction="shock",
            ),
            _b(
                "Ramesh",
                "दुनिया नहीं खत्म हो रही माँ, मेरी सैलरी खत्म हो रही है! तीन हज़ार की दो टिकट?!",
                sfx="sweat",
                reaction="shock",
            ),
            _b(
                "Tripathi",
                "रमेश जी! सुना है कोई डॉक्टर डूम बिल्डिंग खरीदने आ रहा है?! मीटिंग बुलाओ!",
                sfx="whistle_blow",
                reaction="steam",
            ),
            _b(
                "Golu",
                "अरे अंकल, वो पिक्चर है! मैं बन गया डॉक्टर डूम — पहले मुझे चाट खिलाओ!",
                sfx="ba_dum_tss",
                reaction="freeze",
            ),
        ],
        "next_hook": "Next Special: शो के बाद पिंटू और त्रिपाठी में महा-स्पॉइलर जंग!",
        "sign_off": "golu",
    },
    102: {
        "ep": 102,
        "arc": 0,
        "arc_title": "Doomsday Release Special",
        "title": "Special 2 – Doomsday Ka Spoiler",
        "location": "gate",
        "hook": "स्पॉइलर दिया तो फोन टंकी में फेंक दूँगी!",
        "beats": [
            _b(
                "Pintu",
                "सब हटो! मैं डूम्सडे का मॉर्निंग शो देखकर आ गया! क्लाइमैक्स सुनोगे तो दिमाग़ उड़ जाएगा!",
                sfx="whoosh",
                reaction="smug",
            ),
            _b(
                "Ria",
                "पिंटू भैया चुप! अगर एक भी स्पॉइलर बोला तो आपका फोन पानी की टंकी में फेंक दूँगी!",
                sfx="steam",
                reaction="shock",
            ),
            _b(
                "Iyer",
                "प्लीज़ ब्रो, मैं अभी वीकेंड तक इंटरनेट और व्हाट्सएप बंद कर रहा हूँ! नो स्पॉइलर्स!",
                sfx="sweat",
                reaction="shock",
            ),
            _b(
                "Pinky",
                "अरे इसमें क्या सस्पेंस है? मैंने तो ट्रेलर की रील देखकर ही पूरी कहानी अंदाज़ लगा ली!",
                sfx="ding_idea",
                reaction="smug",
            ),
            _b(
                "Moti",
                "भौं भौं! मोती पिंटू के हाथ से पॉपकॉर्न और पोस्ट-क्रेडिट वाली टिकट छीनकर भाग गया!",
                sfx="dog_bark",
                reaction="shock",
            ),
            _b(
                "Ramesh",
                "वाह! पिक्चर में तो डूम आया... और मेरे पर्स में सच में डूम्सडे आ गया!",
                sfx="sad_trombone",
                reaction="freeze",
            ),
        ],
        "next_hook": "Next: फिर से जुड़िए रोज़ाना दोपहर 1:15 बजे शर्मा निवास के साथ!",
        "sign_off": "moti",
    },
}
