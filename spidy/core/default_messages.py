"""Canonical Phase 2 Egyptian slang library and category metadata.

This module is the single source of truth for the built-in message library:

* ``CATEGORY_DEFINITIONS`` describes every built-in category (titles, helper
  text, whether it is the optional adult category and its default state).
* ``DEFAULT_MESSAGES`` holds the 166 original Egyptian Arabic messages.
* ``default_messages()`` and ``default_library_payload()`` build fresh copies
  for :class:`spidy.core.message_manager.MessageManager`.

``data/messages.json`` in the project is generated from this module (a test
asserts that the shipped JSON and this module stay in sync).  Keeping the
canonical copy in Python means "Restore default library" works even after the
user has edited or deleted their local JSON file, and it survives packaging.
"""

from __future__ import annotations

import copy
from typing import Any

DEFAULT_LIBRARY_VERSION = 2

# (category_id, English title, Arabic label, description, adult_only, enabled_by_default)
CATEGORY_DEFINITIONS: tuple[tuple[str, str, str, str, bool, bool], ...] = (
    (
        "tea_food",
        "Tea, Coffee & Food",
        "شاي وقهوة وأكل",
        "Tea, coffee, snacks and raiding the kitchen.",
        False,
        True,
    ),
    (
        "relax_break",
        "Relaxation & Breaks",
        "فك وارتاح",
        "Step away from the screen, stretch and walk around.",
        False,
        True,
    ),
    (
        "music_mood",
        "Music & Mood",
        "مزيكا ومود",
        "Play something, sing along and change the mood.",
        False,
        True,
    ),
    (
        "sarcasm_profanity",
        "Sarcasm & Profanity",
        "تهريج وشتايم",
        "Unfiltered Egyptian sarcasm and profanity. No filter, no mercy.",
        False,
        True,
    ),
    (
        "absurd",
        "Absurd & Unexpected",
        "حاجات غريبة",
        "Random, absurd and unexpected dares.",
        False,
        True,
    ),
    (
        "royal",
        "Royal Commands",
        "أوامر ملكية",
        "Royal decrees for His Majesty on the chair.",
        False,
        True,
    ),
    (
        "questions",
        "Provocative Questions",
        "أسئلة محرجة",
        "Uncomfortable questions that hit a little too close.",
        False,
        True,
    ),
    (
        "nonsense",
        "Random Nonsense",
        "كلام على الفاضي",
        "Useful nonsense and completely useless facts.",
        False,
        True,
    ),
    (
        "adult",
        "Adult Humor",
        "نكت للكبار",
        "18+ · Sexually suggestive, non-graphic crude jokes. Off by default and only shown when you enable it.",
        True,
        False,
    ),
    (
        "night_sleep",
        "Night & Sleep",
        "نام بقى",
        "Late-night orders to close the laptop and go to sleep.",
        False,
        True,
    ),
)

DEFAULT_CATEGORY_ORDER: tuple[str, ...] = tuple(item[0] for item in CATEGORY_DEFINITIONS)
ADULT_CATEGORY_ID = "adult"
ADULT_CATEGORY_IDS: frozenset[str] = frozenset({ADULT_CATEGORY_ID})
DEFAULT_CATEGORY_ENABLED: dict[str, bool] = {item[0]: item[5] for item in CATEGORY_DEFINITIONS}
DEFAULT_CATEGORY_TITLES: dict[str, str] = {item[0]: item[1] for item in CATEGORY_DEFINITIONS}

# (message_id, category_id, Egyptian Arabic text)
_DEFAULT_ENTRIES: tuple[tuple[str, str, str], ...] = (
    # ------------------------------------------------ A. Tea, Coffee & Food (17)
    ("tea_001", "tea_food", "قم اعمل شاي يا ملك."),
    ("tea_002", "tea_food", "ما تقوم تعملنا اتنين شاي؟"),
    ("tea_003", "tea_food", "قوم اشربلك حاجة بدل ما أنت ناشف كده."),
    ("tea_004", "tea_food", "الشاي مش هيعمل نفسه يا ابن اللذينة."),
    ("tea_005", "tea_food", "قوم كل أي حاجة بدل القعدة دي."),
    ("tea_006", "tea_food", "يا عم أنت لسه صاحي من غير فطار؟ قوم كل حاجة."),
    ("tea_007", "tea_food", "الطبق اللي جنبك ده فاضي من امتى؟"),
    ("tea_008", "tea_food", "قوم اعمل كوباية نسكافيه وارجع انتصر على الدنيا."),
    ("tea_009", "tea_food", "البسكوتة اللي في الدرج مش هتاكل نفسها."),
    ("tea_010", "tea_food", "ما تعملش نفسك مش جعان، بطني سامعاها بتزأر."),
    ("tea_011", "tea_food", "قوم سخّن الأكل ده، مش هيفيدك بارد."),
    ("tea_012", "tea_food", "أنت بقالك ساعة بتقول آخر لقمة، خلص بقى."),
    ("tea_013", "tea_food", "سيبك من الأكل القديم اللي في التلاجة، قوم اعمل حاجة سخنة."),
    ("tea_014", "tea_food", "عايز تغير مودك؟ حط لقمة في بقك الأول."),
    ("tea_015", "tea_food", "الجوع مش هيخلص لوحده يا نجم، قوم دور في المطبخ."),
    ("tea_016", "tea_food", "ما تقوم تعمل شاي وتفكر في حياتك شوية."),
    ("tea_017", "tea_food", "قوم اعمل قهوة سادة وقولي إيه اللي مضايقك."),
    # ------------------------------------------------- B. Relaxation & Breaks (17)
    ("relax_001", "relax_break", "قوم فك عن نفسك يا جدع."),
    ("relax_002", "relax_break", "افتح تيك توك شوية، مش هتضيع الشركة يعني."),
    ("relax_003", "relax_break", "يا عم سيب الكمبيوتر في حاله."),
    ("relax_004", "relax_break", "أنت والكرسي بقيتوا كيان واحد."),
    ("relax_005", "relax_break", "خدلك بريك يا حبيبي."),
    ("relax_006", "relax_break", "قوم اتمشى في الشقة، الجدران وحشتك."),
    ("relax_007", "relax_break", "بص من الشباك شوية، اتفرج على الناس اللي بتشتغل."),
    ("relax_008", "relax_break", "قوم اتمدد على السرير خمس دقايق بس وهترجع تنام ساعتين."),
    ("relax_009", "relax_break", "ابعد عن الشاشة، عينك بقالها شهرين بتشتغل من غير أجازة."),
    ("relax_010", "relax_break", "قوم اغسل وشك بميّة باردة، يمكن تصحى."),
    ("relax_011", "relax_break", "سيب الماوس، مالوش لازمة دلوقتي."),
    ("relax_012", "relax_break", "قوم اتكلم مع حد في البيت بدل ما تتكلم مع البوت."),
    ("relax_013", "relax_break", "بريك يا عم، الشغل مش هيطير."),
    ("relax_014", "relax_break", "افتح باب البلكونة وخد نفس هوا، الجو مستنيك."),
    ("relax_015", "relax_break", "مد إيديك فوق راسك، الاتنين، وقول آه كده."),
    ("relax_016", "relax_break", "قوم اعمل حاجة مش بتعملها كل يوم، زي إنك تقعد من غير موبايل خمس دقايق."),
    ("relax_017", "relax_break", "كفاية جلوس، قوم اتفسح في أوضة جنبك."),
    # ------------------------------------------------------ C. Music & Mood (16)
    ("mood_001", "music_mood", "شغل أغنية حلوة يا ملك."),
    ("mood_002", "music_mood", "قوم اسمعلك مهرجان."),
    ("mood_003", "music_mood", "حط سماعة وعيش الدور."),
    ("mood_004", "music_mood", "اعمل لنفسك مود بدل الخرا ده."),
    ("mood_005", "music_mood", "شغل حاجة تفرح، الأغاني الحزينة ليها وقت تاني."),
    ("mood_006", "music_mood", "افتح قائمة الأغاني القديمة وهنسترجّع الذكريات."),
    ("mood_007", "music_mood", "شغل حاجة تقوم ترقص عليها في الأوضة لوحدك."),
    ("mood_008", "music_mood", "يا عم شغل عبد الحليم واهدى."),
    ("mood_009", "music_mood", "غنّي مع الأغنية، ومتزعلش من الناس في الشارع."),
    ("mood_010", "music_mood", "شغل تراك بيحمسك وابدأ اشتغل عليه."),
    ("mood_011", "music_mood", "الزم أغنية واحدة وعيشها لآخرها."),
    ("mood_012", "music_mood", "اعمل نفسك بطل فيلم شوية، وشغل الموسيقى المناسبة."),
    ("mood_013", "music_mood", "مودك وحش؟ قوم غيّر الأغنية، مش كل حاجة في الدنيا خرا."),
    ("mood_014", "music_mood", "شغل حاجة إنجليزية كنت بتحبها زمان، بتبقى حلوة الصبح."),
    ("mood_015", "music_mood", "الأغنية اللي في دماغك دي تعبتنا، شغلها خلاص."),
    ("mood_016", "music_mood", "افتح يوتيوب وشوف فيديو كليب قديم، صدقني هتتبسط."),
    # ------------------------------------------------ D. Sarcasm & Profanity (18)
    ("sarcasm_001", "sarcasm_profanity", "أنت لسه قاعد يا ابن الكلب؟"),
    ("sarcasm_002", "sarcasm_profanity", "قوم اتحرك يا حمار."),
    ("sarcasm_003", "sarcasm_profanity", "كسم القعدة اللي أنت فيها دي، قوم."),
    ("sarcasm_004", "sarcasm_profanity", "يا عم أنت بتعمل إيه في حياتك؟"),
    ("sarcasm_005", "sarcasm_profanity", "الشاشة مش هتتجوزك."),
    ("sarcasm_006", "sarcasm_profanity", "قوم يا زفت، الكرسي تعب منك."),
    ("sarcasm_007", "sarcasm_profanity", "أنت بتشتغل ولا بتعمل نفسك بتشتغل؟"),
    ("sarcasm_008", "sarcasm_profanity", "يا خرا على الشغل ده، قوم اقعد على غيره."),
    ("sarcasm_009", "sarcasm_profanity", "أنت فاكر نفسك بتنجز؟ بص على الشاشة تاني."),
    ("sarcasm_010", "sarcasm_profanity", "ما تقوم يا ابن الشرموطة، اليوم خلص وأنت لسه بتفتح نفس التاب."),
    ("sarcasm_011", "sarcasm_profanity", "بجد يا أخي، إنت أكبر مشروع فشل في الإنتاجية."),
    ("sarcasm_012", "sarcasm_profanity", "قوم اتعدل يا قلبة، ضهرك هيشتكي عليك."),
    ("sarcasm_013", "sarcasm_profanity", "ما تشوفلك حاجة مفيدة تعملها بدل القرف ده."),
    ("sarcasm_014", "sarcasm_profanity", "أنت لسه بتقول آخر فيديو؟ آخر فيديو اللي قبله كان أهوه."),
    ("sarcasm_015", "sarcasm_profanity", "يا عم والله لو فتحت تاب جديد هكسر الشاشة في دماغك."),
    ("sarcasm_016", "sarcasm_profanity", "كفاية تبرير، قوم اشتغل يا حبيبي."),
    ("sarcasm_017", "sarcasm_profanity", "شكل الشغل ماشي معاك زي الطرنبيطة في الحديدة، قوم افصل."),
    ("sarcasm_018", "sarcasm_profanity", "أنت عارف إن اللي بتعمله ده ملوش أي لازمة، صح؟ طيب قوم."),
    # ------------------------------------------- E. Absurd & Unexpected (17)
    ("absurd_001", "absurd", "ما تقوم تضرب عشرة يا ملك؟"),
    ("absurd_002", "absurd", "تعرف إيلون ماسك؟ خليه ينيكك."),
    ("absurd_003", "absurd", "افتح جوجل وشوف أنت لسه عايش ولا لأ."),
    ("absurd_004", "absurd", "قوم اعمل حاجة ملهاش أي لازمة."),
    ("absurd_005", "absurd", "الكمبيوتر زهق منك وعايز يشتغل لوحده."),
    ("absurd_006", "absurd", "قوم اقلب جيوبك وشوف إيه اللي نسيتَه من سنة."),
    ("absurd_007", "absurd", "اكتب رسالة لمديرك وقوله أنا تعبت منك، وبعدين امسحها."),
    ("absurd_008", "absurd", "قوم امشي من هنا لآخر أوضة وقول في سرك إنك بطل."),
    ("absurd_009", "absurd", "افتح الثلاجة وبص جواها خمس دقايق، يمكن تلاقي إجابة لأسئلة حياتك."),
    ("absurd_010", "absurd", "قوم انده على القطة وقولها إنك آسف."),
    ("absurd_011", "absurd", "جرب تقعد على الكرسي بالعكس، يمكن يفتحلك مخك."),
    ("absurd_012", "absurd", "ابعت رسالة لصاحبك القديم وقوله وحشتني، وبعدين اقفل الموبايل."),
    ("absurd_013", "absurd", "قوم حط ميّة في كوباية واتفرج عليها كأنك مكتشف حاجة."),
    ("absurd_014", "absurd", "دوّر على «ليه الحمامة بتقف على سلك الكهربا» واقرأ لحد الآخر."),
    ("absurd_015", "absurd", "قوم غيّر مكان الكرسي، التغيير الحقيقي بيبدأ من هنا."),
    ("absurd_016", "absurd", "قوم اضحك على نفسك في المراية، الناس مبتعملش كده كتير."),
    ("absurd_017", "absurd", "اكتب على ورقة «أنا هقوم حالًا» وعلّقها على الشاشة وقوم فعلاً."),
    # --------------------------------------------------- F. Royal Commands (16)
    ("royal_001", "royal", "يا ملك، قوم شوف الشعب عايز إيه."),
    ("royal_002", "royal", "صدر قرار جمهوري بإيقاف الشغل."),
    ("royal_003", "royal", "فخامة حضرتك محتاجة بريك."),
    ("royal_004", "royal", "الشعب مستنيك تقوم من على الكرسي."),
    ("royal_005", "royal", "مرسوم ملكي: الراحة إجباري النهارده."),
    ("royal_006", "royal", "يا صاحب الجلالة، الشاي بتاعك برد."),
    ("royal_007", "royal", "رئيس الوزراء اتصل، بيقول البلد مش هتقوم بيك وأنت قاعد."),
    ("royal_008", "royal", "الحرس الملكي جه يقيلك من الكرسي."),
    ("royal_009", "royal", "مجلس الأمن القومي اجتمع وقرر إنك محتاج تقوم."),
    ("royal_010", "royal", "يا فندم، الوفد الأجنبي وصل وأنت لسه على البيجاما."),
    ("royal_011", "royal", "أوامر عليا: قوم اشرب حاجة وارجع يا نجم."),
    ("royal_012", "royal", "يا ملك زمانك، الشعب بيطالب برفع أسعار الشاي في التلاجة."),
    ("royal_013", "royal", "إعلان رسمي: مش مسموح تقعد أكتر من كده النهارده."),
    ("royal_014", "royal", "يا حضرة صاحب المعالي، الكرسي مش من ضمن الميراث."),
    ("royal_015", "royal", "كبير خدمك بيقول الشاي جاهز، قوم اقعد معلّي."),
    ("royal_016", "royal", "الملك قال: كفاية شغل، قوم اتفسح."),
    # ------------------------------------------- G. Provocative Questions (16)
    ("question_001", "questions", "أنت بتعمل إيه أصلًا؟"),
    ("question_002", "questions", "هو الكرسي خاطبك؟"),
    ("question_003", "questions", "مين زعلك يا نجم؟"),
    ("question_004", "questions", "أنت محتاج إجازة من نفسك؟"),
    ("question_005", "questions", "هو أنت لسه صاحي ليه؟"),
    ("question_006", "questions", "أنت فاكر إن الشاشة هتعملك شهادة تقدير؟"),
    ("question_007", "questions", "بقالك كام ساعة على الحال ده؟"),
    ("question_008", "questions", "هو التاب اللي فتحته من ساعة ده كان مهم؟"),
    ("question_009", "questions", "أنت مبسوط كده؟ بجد؟"),
    ("question_010", "questions", "هو حد قالك إنك لازم تخلص النهارده؟"),
    ("question_011", "questions", "بقالك قد إيه مشربتش ميّة؟"),
    ("question_012", "questions", "آخر مرة قعدت من غير موبايل كانت امتى؟"),
    ("question_013", "questions", "أنت بتشتغل عشان تعيش، ولا عايش عشان تشتغل؟"),
    ("question_014", "questions", "هو أنت مين أصلًا، وفي إيه؟"),
    ("question_015", "questions", "أنت صاحي بقالك كام ساعة يا بطل؟"),
    ("question_016", "questions", "هو ده فعلًا اللي نفسك تعمله في حياتك؟"),
    # ------------------------------------------------- H. Random Nonsense (17)
    ("nonsense_001", "nonsense", "معلومة مهمة: البطاطس ملهاش ذنب."),
    ("nonsense_002", "nonsense", "الكمبيوتر بيشتغل وأنت بتتفرج عليه."),
    ("nonsense_003", "nonsense", "متنساش إنك مش معالج Intel."),
    ("nonsense_004", "nonsense", "افتكر إنك مش هتاخد الكمبيوتر معاك القبر."),
    ("nonsense_005", "nonsense", "النملة أقوى منك نسبيًا، على الأقل فكر في ده."),
    ("nonsense_006", "nonsense", "الحمامة اللي فوق السطوح دي شايفة كل حاجة."),
    ("nonsense_007", "nonsense", "لو الكرسي كان بيتكلم كان قلك قوم."),
    ("nonsense_008", "nonsense", "في ناس بتفتح التلاجة وتقفلها وهي مش عايزة حاجة، أنت منهم."),
    ("nonsense_009", "nonsense", "الميّة بتتبخر عند 100 درجة، وأنت بتتبخر من غيرها."),
    ("nonsense_010", "nonsense", "في بلاد كتير النت مقطوع فيها، وأنت بتضيعه هنا."),
    ("nonsense_011", "nonsense", "الفيل مبيشربش قهوة، وأنت محتاج تشرب عشان تكمّل."),
    ("nonsense_012", "nonsense", "كل حاجة في الدنيا ليها سبب، إلا التاب التالت اللي فتحته ده."),
    ("nonsense_013", "nonsense", "الخيار أحلى من الشوكولاتة، دي معلومة غلط بس حبيت أقولها."),
    ("nonsense_014", "nonsense", "الحصان بينام واقف، وأنت مش قادر تقوم من الكرسي."),
    ("nonsense_015", "nonsense", "لو مسكت الهوا بإيدك هتخسر، زي ما هتخسر وقتك في التاب ده."),
    ("nonsense_016", "nonsense", "عدد شعر راسك أقل من عدد التابات اللي فتحتها النهارده."),
    ("nonsense_017", "nonsense", "متقلقش، الشمس هتطلع بكرة عادي من غير مساعدتك."),
    # ------------------------------------------------ I. Adult Humor (16) · 18+
    ("adult_001", "adult", "ما تقوم تتفرج على حاجة تفرحك يا ملك بدل القعدة دي."),
    ("adult_002", "adult", "قوم فك عن نفسك شوية، القعدة دي مش هتجيب نتيجة."),
    ("adult_003", "adult", "يا عم أنت محتاج تفصل دماغك شوية."),
    ("adult_004", "adult", "الشغل لو حبك كان ريحك، قوم بص على حاجة تانية."),
    ("adult_005", "adult", "متقوليش النت فصل، أنت قاصد تقعد لوحدك."),
    ("adult_006", "adult", "قوم اعمل دش، سخن أو بارد، المهم تفوق."),
    ("adult_007", "adult", "بقالك قد إيه قاعد لوحدك ومش بتعمل حاجة؟"),
    ("adult_008", "adult", "الليلة ليلتك يا فندم، بس اقفل اللاب توب الأول."),
    ("adult_009", "adult", "متفتحش تاريخ المتصفح قدام حد، ومتقولش النهارده مش وقته."),
    ("adult_010", "adult", "قوم انده على اللي نفسك فيه، أنا مش مسؤوليتي."),
    ("adult_011", "adult", "سيبك من الشغل، الحاجة الحلوة مستنياك في أوضة تانية."),
    ("adult_012", "adult", "أنت محتاج ليلة مفيهاش لاب توب، ومش هسألك ليه."),
    ("adult_013", "adult", "الصورة اللي في دماغك دي مش هتتحقق على الكرسي ده."),
    ("adult_014", "adult", "قوم فك الحزام… قصدي اقفل التاب واقعد براحتك."),
    ("adult_015", "adult", "لو عايز تدلع نفسك، متقوليش لحد، أنا مش عايز تفاصيل."),
    ("adult_016", "adult", "أنت قاعد لوحدك وحابب تاخد وقتك مع نفسك، متفهمكش غلط."),
    # ---------------------------------------------------- J. Night & Sleep (16)
    ("night_001", "night_sleep", "يا ملك، كفاية لحد كده."),
    ("night_002", "night_sleep", "الكمبيوتر مش هيهرب، نام."),
    ("night_003", "night_sleep", "عينك تعبت، ارحمها شوية."),
    ("night_004", "night_sleep", "روح نام بدل ما تصحى تلعن اليوم."),
    ("night_005", "night_sleep", "الليل اتأخر خالص، اقفل كل حاجة ونم."),
    ("night_006", "night_sleep", "النوم مش عيب، العيب تسهر لحد الفجر على فيديوهات."),
    ("night_007", "night_sleep", "قوم اغسل سنانك ونام، الصحاب قفلوا من زمان."),
    ("night_008", "night_sleep", "الساعة بقت واحدة، أنت بتعمل إيه لسه؟"),
    ("night_009", "night_sleep", "لو قعدت تاني هتصحى مكسر، اعرفها ومتزعلش."),
    ("night_010", "night_sleep", "الوسادة بتنده عليك، متخليهاش تستنى."),
    ("night_011", "night_sleep", "النهارده خلص وانتهى، روح نام بقى."),
    ("night_012", "night_sleep", "ضهرك هيدعيك، قوم على السرير."),
    ("night_013", "night_sleep", "مفيش حاجة تستاهل تسهر عشانها، ولا حتى التاب ده."),
    ("night_014", "night_sleep", "النوم متأخر مش هيجيبلك السعادة، هيجيبلك كرش."),
    ("night_015", "night_sleep", "اقفل اللاب وافصل الشاحن، كفاية لحد هنا."),
    ("night_016", "night_sleep", "الحلم أحلى من السهر، ثق فيا ونام."),
)


def default_category_states() -> dict[str, bool]:
    """Enabled/disabled preference for every built-in category."""
    return dict(DEFAULT_CATEGORY_ENABLED)


def default_messages() -> list[dict[str, Any]]:
    """Return fresh copies of every built-in message."""
    return [
        {
            "id": message_id,
            "text": text,
            "category": category,
            "enabled": True,
            "sound_id": None,
        }
        for message_id, category, text in _DEFAULT_ENTRIES
    ]


def default_library_payload() -> dict[str, Any]:
    """The canonical envelope written to ``data/messages.json``."""
    return {
        "version": DEFAULT_LIBRARY_VERSION,
        "categories": {
            category_id: {"enabled": enabled}
            for category_id, enabled in DEFAULT_CATEGORY_ENABLED.items()
        },
        "messages": copy.deepcopy(default_messages()),
    }
