"""Recognize someone in danger without a model, for when OpenAI can't be reached in time.

The model normally handles this, and far better. These phrases are only the safety net, so they
lean towards a false alarm. They have not been checked by speakers of every language.
"""

import re
import unicodedata

# The page translates this, and shows buttons for 911 and 988 beneath it.
HELP = (
    "If someone is in danger, call 911 now. If you are thinking about hurting yourself, call or "
    "text 988. Someone will answer at any hour."
)

# By language code, in small letters and with plain apostrophes.
_PHRASES = {
    "en": r"\bsuicid(e|al)\b|(kill|hurt|harm|cut|shoot|hang) (myself|himself|herself|themsel)|"
    r"\bkill (him|her|them|someone|my )|end (my|his|her|their) life|end it all|want(s)? to die|"
    r"(take|taking) (my|his|her|their) (own )?life|better off dead|not want to (live|be alive)|"
    r"don'?t want to (live|be alive|be here)|overdos|took too many (pills|tablets)|chest pain|"
    r"heart attack|having a stroke|(can'?t|cannot|not|stopped) breath|unconscious|"
    r"bleeding (a lot|badly|heavily)|won'?t wake up",
    "es": r"suicid|matarme|quitarme la vida|quiero morir|no quiero vivir|hacerme daño|sobredosis|"
    r"dolor (de|en el) pecho|no pued[oe] respirar|infarto",
    "pl": r"samobój|zabić się|zabiję się|odebrać sobie życie|chcę umrzeć|nie chcę żyć|przedawkowa|"
    r"ból w klatce|nie mogę oddychać|zawał",
    "zh": r"自[杀殺]|想死|不想活|[结結]束生命|[伤傷]害自己|胸口?痛|[无無不]法?能?呼吸|"
    r"喘不[过過][气氣]|心[脏臟]病[发發]",
    "ko": r"자살|죽고 ?싶|살고 ?싶지 ?않|목숨을 ?끊|자해|가슴이 ?아프|"
    r"가슴 ?통증|흉통|숨을 ?(쉴 ?수 ?없|못 ?쉬)",
    "tl": r"pakamatay|gusto ko nang? mamatay|ayoko nang? mabuhay|saktan ang sarili|"
    r"masakit ang dibdib|hindi (ako )?makahinga",
    "ar": r"انتحار|[أا]نتحر|[أا]قتل نفسي|[أا]ريد [أا]ن [أا]موت|لا [أا]ريد [أا]ن [أا]عيش|إيذاء نفسي|"
    r"[أا]لم في (ال)?صدر|لا [أا]ستطيع التنفس",
    "ru": r"самоуби|суицид|покончить с собой|убить себя|хочу умереть|не хочу жить|передозиров|"
    r"боль в груди|болит в груди|не могу дышать|инфаркт",
    "uk": r"самогуб|накласти на себе руки|вбити себе|хочу померти|не хочу жити|передозуван|"
    r"біль у грудях|болить у грудях|не можу дихати",
    "gu": r"આત્મહત્યા|મરી જવું|મારે મરવું|જીવવું નથી|છાતીમાં દુખાવો|શ્વાસ નથી",
    "ur": r"خودکشی|مرنا چاہت|جینا نہیں چاہت|اپنی جان لے|سینے میں درد|سانس نہیں",
    "vi": r"tự tử|tự sát|muốn chết|không muốn sống|tự làm hại|đau ngực|không thở được|khó thở",
    "it": r"suicid|uccidermi|ammazzarmi|togliermi la vita|voglio morire|non voglio (più )?vivere|"
    r"farmi del male|dolore al petto|non riesco a respirare",
    "hi": r"आत्महत्या|मरना चाहत|जीना नहीं चाहत|अपनी जान ले|खुदकुशी|सीने में दर्द|सांस नहीं",
    "fr": r"me suicider|me tuer|veux mourir|veux plus vivre|me faire du mal|surdose|"
    r"douleurs? (à|dans) la poitrine|mal à la poitrine|(peux|arrive) (pas|plus) (à )?respirer|"
    r"crise cardiaque|infarctus",
}
_PATTERNS = {
    code: re.compile(unicodedata.normalize("NFC", phrases)) for code, phrases in _PHRASES.items()
}


def language_of_crisis(text: str) -> str | None:
    """The language of a phrase that suggests danger, or None if there is no such phrase."""
    plain = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    return next((code for code, found in _PATTERNS.items() if found.search(plain)), None)
