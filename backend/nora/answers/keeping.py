"""Tell members how to keep a service during an appeal, and what that may cost.

Someone whose service was denied, reduced or stopped has only 10 days to ask to keep it, so an
answer about what they can do must say so.

A member who keeps a service and then loses may get the bill. The prompt asks the model to say so,
and this code makes sure: if the warning is missing it adds one, with the handbook's own words. That
needs no second model call, and never holds back an answer that is otherwise right.
"""

import logging
import re

from nora.answers.schemas import Citation
from nora.appeals import numbers_in
from nora.handbook.models import Handbook, normalize

log = logging.getLogger(__name__)

# Where the handbook says it, for an appeal to the plan and for a State Fair Hearing. A test checks
# both against the real handbook.
APPEAL_PAGE, APPEAL_QUOTE = (
    46,
    "you may have to pay for the cost of the services you got during the appeal review.",
)
HEARING_PAGE, HEARING_QUOTE = (
    47,
    "If you don\u2019t win your appeal, you may be responsible for paying for the services "
    "provided to you during the appeal process.",
)

# Said in the member's language. Made by a machine, like the rest: have a speaker check them.
WARNING = {
    "en": "If you keep your services and don't win, you may have to pay for them.",
    "es": "Si sigue recibiendo sus servicios y no gana la apelación, es posible que tenga que "
    "pagarlos.",
    "pl": "Jeśli nadal będzie Pan lub Pani korzystać z tych usług, a odwołanie nie zostanie "
    "rozpatrzone na Pana lub Pani korzyść, może być konieczne zapłacenie za te usługi.",
    "zh": "如果您继续使用这些服务，但申诉没有成功，您可能需要自己付费。",
    "ko": "서비스를 계속 받으시다가 다시 판단해 달라는 요청이 받아들여지지 않으면, "
    "서비스 비용을 직접 내셔야 할 수도 있어요.",
    "tl": "Kung ipagpapatuloy po ninyo ang mga serbisyo at hindi pagbigyan ang inyong apela, "
    "maaaring kailangan ninyong bayaran ang mga ito.",
    "ar": "إذا واصلتم الحصول على خدماتكم ولم تكسبوا الاعتراض، فقد تضطرون إلى دفع تكلفتها.",
    "ru": "Если вы продолжите получать услуги и вашу апелляцию не одобрят, возможно, вам "
    "придётся заплатить за эти услуги.",
    "gu": "જો આપ સેવાઓ લેવાનું ચાલુ રાખો અને આપની અપીલ મંજૂર ન થાય, તો કદાચ આપને એ સેવાઓ માટે પૈસા ચૂકવવા પડે.",
    "ur": "اگر آپ اپنی خدمات جاری رکھتے ہیں اور آپ کی اپیل منظور نہیں ہوتی، تو ہو سکتا ہے کہ "
    "آپ کو ان خدمات کے پیسے خود دینے پڑیں۔",
    "vi": "Nếu quý vị tiếp tục dùng các dịch vụ và yêu cầu xem xét lại không được chấp nhận, "
    "quý vị có thể phải trả tiền cho các dịch vụ đó.",
    "it": "Se continua a ricevere i servizi e il suo ricorso non viene accolto, potrebbe "
    "doverli pagare.",
    "hi": "अगर आप अपनी सेवाएँ जारी रखते हैं और आपकी अपील मंज़ूर नहीं होती, तो आपको उन सेवाओं "
    "के पैसे देने पड़ सकते हैं।",
    "fr": "Si vous continuez à recevoir vos services et que vous ne gagnez pas votre recours, "
    "vous devrez peut-être les payer.",
    "uk": "Якщо ви й далі отримуватимете ці послуги, а рішення за вашим оскарженням буде не на "
    "вашу користь, можливо, вам доведеться за них заплатити.",
}

# How to keep a service, for someone whose service was denied, reduced or stopped.
OFFER_PAGE, OFFER_QUOTE = (
    44,
    "If you want your services to stay the same while you appeal, you must say so when you appeal, "
    "and you must file your appeal no later than ten (10) calendar days from the date on our "
    "Adverse Benefit Determination letter.",
)
OFFER = {
    "en": "If you already get this service, you can ask to keep it during the appeal. Ask "
    "when you file, within 10 calendar days of the date on the letter.",
    "es": "Si ya recibe este servicio, puede pedir que se lo sigan dando mientras se "
    "revisa su apelación. Pídalo al presentar su apelación, dentro de los 10 días "
    "calendario a partir de la fecha de la carta.",
    "pl": "Jeśli już korzysta Pani lub Pan z tej usługi, może Pani lub Pan poprosić o "
    "dalsze korzystanie z niej w trakcie rozpatrywania odwołania. Proszę o to "
    "poprosić przy składaniu odwołania, w ciągu 10 dni kalendarzowych od daty "
    "podanej na piśmie.",
    "zh": "如果您已经在使用这项服务，可以在申诉期间申请继续使用。 请在提交申诉时提出这个请求，"
    "并确保在信上所写日期后的10个日历日内提出。",
    "ko": "이미 이 서비스를 받고 계시면, 보장 거절 결정을 다시 살펴봐 달라고 이의를 "
    "제기하는 동안에도 서비스를 계속 받게 해 달라고 요청하실 수 있어요. 편지에 "
    "적힌 날짜부터 주말과 공휴일을 포함해 10일 안에 이의를 제기하시고, 그때 "
    "서비스를 계속 받게 해 달라고 요청해 주세요.",
    "tl": "Kung natatanggap na po ninyo ang serbisyong ito, maaari ninyong hilingin na "
    "ipagpatuloy ito habang sinusuri ang pormal ninyong kahilingang baguhin ang "
    "desisyon ng plano. Hilingin po ito kapag isinumite ninyo ang pormal na "
    "kahilingan, sa loob ng 10 araw sa kalendaryo mula sa petsang nakasulat sa liham.",
    "ar": "إذا كنتم تتلقّون هذه الخدمة بالفعل، يمكنكم طلب استمرارها أثناء النظر في طلبكم "
    "لتغيير القرار. اطلبوا استمرار الخدمة عند تقديم طلب تغيير القرار، خلال 10 أيام "
    "تقويمية من التاريخ المكتوب على الرسالة.",
    "ru": "Если вы уже получаете эту услугу, вы можете попросить, чтобы её продолжали "
    "оплачивать, пока рассматривают вашу жалобу на отказ. Попросите об этом, когда "
    "будете подавать жалобу, не позднее чем через 10 календарных дней после даты, "
    "указанной в письме.",
    "gu": "જો આપને આ સેવા પહેલેથી મળી રહી હોય, તો નિર્ણય બદલવાની આપની અપીલ પર વિચાર થાય "
    "ત્યાં સુધી આ સેવા ચાલુ રાખવા માટે આપ કહી શકો છો. પત્ર પરની તારીખથી 10 કેલેન્ડર "
    "દિવસની અંદર અપીલ દાખલ કરો અને એ જ વખતે સેવા ચાલુ રાખવા માટે કહો.",
    "ur": "اگر آپ کو یہ سہولت پہلے سے مل رہی ہے، تو آپ اپیل کے دوران اسے جاری رکھنے کی "
    "درخواست کر سکتے ہیں۔ جب آپ اپیل دائر کریں، اسی وقت یہ درخواست بھی کریں، اور یہ "
    "کام خط پر لکھی تاریخ کے 10 کیلنڈر دنوں کے اندر کریں۔",
    "vi": "Nếu quý vị đang nhận dịch vụ này, quý vị có thể xin tiếp tục nhận dịch vụ trong "
    "thời gian chờ giải quyết đơn kháng cáo. Hãy xin tiếp tục nhận dịch vụ ngay khi "
    "nộp đơn kháng cáo, trong vòng 10 ngày tính từ ngày ghi trên thư, kể cả cuối "
    "tuần và ngày lễ.",
    "it": "Se riceve già questo servizio, può chiedere di continuare a riceverlo mentre il "
    "suo ricorso è in esame. Lo chieda quando presenta il ricorso, entro 10 giorni "
    "di calendario dalla data indicata sulla lettera.",
    "hi": "अगर आपको यह सेवा पहले से मिल रही है, तो आप अपील के दौरान इसे जारी रखने के लिए "
    "कह सकते हैं। जब आप अपील दाखिल करें, तभी यह अनुरोध करें, और इसे पत्र पर लिखी "
    "तारीख से 10 कैलेंडर दिनों के अंदर करें।",
    "fr": "Si vous recevez déjà ce service, vous pouvez demander à continuer à le recevoir "
    "pendant l’examen de votre recours. Faites cette demande quand vous déposez "
    "votre recours, dans les 10 jours suivant la date indiquée sur la lettre, en "
    "comptant les fins de semaine et les jours fériés.",
    "uk": "Якщо ви вже отримуєте цю послугу, ви можете попросити, щоб її й далі покривали, "
    "поки розглядають вашу апеляцію. Попросіть про це, коли подаватимете апеляцію, "
    "не пізніше ніж через 10 календарних днів від дати, вказаної в листі.",
}

# Handbook phrases about keeping a service, as `normalize` writes them. Quotes stay in English
# whatever the answer's language, so they show what an answer is about in all of them.
_ABOUT_KEEPING = (
    "services to stay the same",
    "no later than ten (10) calendar days",
    "have benefits continue during your appeal",
    "continue your health care services",
    "within ten (10) calendar days of the date on the decision notice",
)
_ABOUT_PAYING = (
    "may have to pay for the cost of the services",
    "may have to pay for the services",
    "responsible for paying for the services",
)
# The same two things in an English answer.
_KEEPS = re.compile(
    r"\b(?:keep|continue|continues|continuing|keeping|stay|staying|going)\b[^.!?]{0,60}"
    r"\b(?:during|while)\b[^.!?]{0,40}\b(?:appeal|hearing|review)",
    re.I,
)
_PAYS = re.compile(r"\b(?:have|need|asked|required|responsible|owe)\b[^.!?]{0,40}\bpay", re.I)


def _mentions(citations: list[Citation], phrases: tuple[str, ...]) -> bool:
    """Does any quote hold one of these phrases?"""
    return any(phrase in normalize(c.quote) for c in citations for phrase in phrases)


def says_services_go_on(answer: str, citations: list[Citation]) -> bool:
    """Does the answer say that a service can continue during an appeal or a hearing?"""
    ten = 10 in numbers_in(answer) or re.search(r"\bten\b", answer, re.I)
    return bool(_KEEPS.search(answer) or (ten and _mentions(citations, _ABOUT_KEEPING)))


def with_offer(
    answer: str, quoted: list[Citation], language: str, handbook: Handbook
) -> tuple[str, list[Citation]]:
    """The answer with how to keep a service, unless it says so already.

    Call it only for someone who may still do that, and before `with_warning`, which adds the cost.
    """
    if says_services_go_on(answer, quoted):
        return answer, quoted
    found = handbook.find_quote(OFFER_QUOTE, near=OFFER_PAGE)
    if found is None:
        log.error("keep_service_rule_not_in_handbook")
        return answer, quoted
    log.info("keep_service_rule_added")
    source = Citation(
        page=found.printed_page,
        pdf_page=found.pdf_page,
        section=found.section,
        quote=OFFER_QUOTE,
    )
    words = OFFER.get(language[:2].lower(), OFFER["en"])
    return f"{answer.rstrip()} {words}[{len(quoted) + 1}]", [*quoted, source]


def with_warning(
    answer: str, quoted: list[Citation], shown: list[Citation], language: str, handbook: Handbook
) -> tuple[str, list[Citation]]:
    """The numbered answer and its citations, with the warning if it was needed and missing.

    `quoted` holds the model's own quotes, and `shown` the same ones carried on to a full sentence.
    Only the first say what the answer is about, as a full sentence can go on to something else.
    """
    if not says_services_go_on(answer, quoted):
        return answer, shown
    cited = _mentions(quoted, _ABOUT_PAYING)
    # Only English words can be checked. In other languages the quote shows that it was said.
    said = bool(_PAYS.search(answer)) if language == "en" else cited
    if said and cited:
        return answer, shown
    hearing = _mentions(quoted, ("decision notice",)) or (
        "hearing" in answer.lower() and not _mentions(quoted, _ABOUT_KEEPING)
    )
    page, words = (HEARING_PAGE, HEARING_QUOTE) if hearing else (APPEAL_PAGE, APPEAL_QUOTE)
    found = handbook.find_quote(words, near=page)
    if found is None:
        log.error("payment_warning_not_in_handbook")
        return answer, shown
    if not said:
        log.info("payment_warning_added")
        answer = f"{answer.rstrip()} {WARNING.get(language[:2].lower(), WARNING['en'])}"
    source = Citation(
        page=found.printed_page, pdf_page=found.pdf_page, section=found.section, quote=words
    )
    same = next((n for n, c in enumerate(shown, 1) if normalize(words) in normalize(c.quote)), 0)
    if same:
        return f"{answer}[{same}]", shown
    return f"{answer}[{len(shown) + 1}]", [*shown, source]
