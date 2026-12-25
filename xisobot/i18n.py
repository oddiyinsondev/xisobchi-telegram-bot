"""Every user-facing string, in the order: Uzbek Latin, Uzbek Cyrillic, Russian."""

from .language import RU, UZ_CYRL, UZ_LATN

LANGUAGE_NAMES = {UZ_LATN: "O‘zbekcha (Lotin)", UZ_CYRL: "Ўзбекча (Кирилл)", RU: "Русский"}
_ORDER = (UZ_LATN, UZ_CYRL, RU)

_S: dict[str, tuple[str, str, str]] = {
    "start": (
        "Xarajat yoki daromadingizni ovozli xabar yoki matn bilan yuboring. Masalan: "
        "“Bugun taksiga 50 ming so‘m sarfladim”. O‘zbekcha, ruscha yoki aralash gapirishingiz mumkin.\n\n"
        "Statistika: /stats\nTil: /language",
        "Харажат ёки даромадингизни овозли хабар ёки матн билан юборинг. Масалан: "
        "“Бугун таксига 50 минг сўм сарфладим”. Ўзбекча, русча ёки аралаш гапиришингиз мумкин.\n\n"
        "Статистика: /stats\nТил: /language",
        "Отправьте расход или доход голосовым сообщением или текстом. Например: "
        "«Сегодня потратил 50 тысяч сумов на такси». Можно говорить по-узбекски, по-русски или вперемешку.\n\n"
        "Статистика: /stats\nЯзык: /language",
    ),
    "choose_language": ("Interfeys tilini tanlang:", "Интерфейс тилини танланг:", "Выберите язык интерфейса:"),
    "language_saved": ("Til o‘zgartirildi.", "Тил ўзгартирилди.", "Язык изменён."),
    "check": ("Tekshirib, tasdiqlang:", "Текшириб, тасдиқланг:", "Проверьте и подтвердите:"),
    "expense": ("Xarajat", "Харажат", "Расход"),
    "income": ("Kirim", "Кирим", "Доход"),
    "type_unknown": ("Xarajatmi yoki kirimmi?", "Харажатми ёки киримми?", "Это расход или доход?"),
    "amount_unknown": ("miqdor aniq emas", "миқдор аниқ эмас", "сумма неясна"),
    "save": ("✅ Saqlash", "✅ Сақлаш", "✅ Сохранить"),
    "cancel": ("❌ Bekor qilish", "❌ Бекор қилиш", "❌ Отмена"),
    "edit_amount": ("✏️ Miqdor", "✏️ Миқдор", "✏️ Сумма"),
    "remove": ("🗑 O‘chirish", "🗑 Ўчириш", "🗑 Убрать"),
    "heard": ("Eshitilgan matn", "Эшитилган матн", "Распознанный текст"),
    "leftover": (
        "⚠️ Bu miqdorlar hech qaysi yozuvga kirmadi: {x}",
        "⚠️ Бу миқдорлар ҳеч қайси ёзувга кирмади: {x}",
        "⚠️ Эти суммы не вошли ни в одну запись: {x}",
    ),
    "ask_type": ("{n}-yozuv xarajatmi yoki kirimmi?", "{n}-ёзув харажатми ёки киримми?", "Запись {n}: это расход или доход?"),
    "ask_amount": (
        "{n}-yozuv: aniq miqdor qancha? Tanlang yoki yozib/aytib yuboring.",
        "{n}-ёзув: аниқ миқдор қанча? Танланг ёки ёзиб/айтиб юборинг.",
        "Запись {n}: какая точная сумма? Выберите, напишите или скажите голосом.",
    ),
    "amount_again": (
        "Miqdorni aniq tushunmadim. To‘liq yozing, masalan: 50 000 so‘m",
        "Миқдорни аниқ тушунмадим. Тўлиқ ёзинг, масалан: 50 000 сўм",
        "Не удалось точно понять сумму. Напишите полностью, например: 50 000 сумов",
    ),
    "saved_expense": (
        "Xarajatingiz muvaffaqiyatli saqlandi.",
        "Харажатингиз муваффақиятли сақланди.",
        "Ваш расход успешно сохранён.",
    ),
    "saved_income": (
        "Kirimingiz muvaffaqiyatli saqlandi.",
        "Киримингиз муваффақиятли сақланди.",
        "Ваш доход успешно сохранён.",
    ),
    "saved_many": ("{n} ta yozuv saqlandi.", "{n} та ёзув сақланди.", "Сохранено записей: {n}."),
    "cancelled": ("Bekor qilindi. Hech narsa saqlanmadi.", "Бекор қилинди. Ҳеч нарса сақланмади.", "Отменено. Ничего не сохранено."),
    "already_done": ("Bu yozuv allaqachon yopilgan.", "Бу ёзув аллақачон ёпилган.", "Эта запись уже закрыта."),
    "outdated": ("Yozuv o‘zgargan, yangisini tekshiring.", "Ёзув ўзгарган, янгисини текширинг.", "Запись изменилась, проверьте новую версию."),
    "nothing_found": (
        "Xabarda xarajat yoki kirim topilmadi. Hech narsa saqlanmadi.",
        "Хабарда харажат ёки кирим топилмади. Ҳеч нарса сақланмади.",
        "В сообщении не найдено ни расхода, ни дохода. Ничего не сохранено.",
    ),
    "only_text_or_voice": (
        "Men faqat matn va ovozli xabarni tushunaman. Masalan: “Taksiga 50 ming”.",
        "Мен фақат матн ва овозли хабарни тушунаман. Масалан: “Таксига 50 минг”.",
        "Я понимаю только текст и голосовые сообщения. Например: «Такси 50 тысяч».",
    ),
    "button_error": (
        "Xatolik bo‘ldi. Birozdan keyin yana bosing.",
        "Хатолик бўлди. Бироздан кейин яна босинг.",
        "Произошла ошибка. Нажмите ещё раз чуть позже.",
    ),
    "unclear_audio": (
        "Ovozni aniq eshita olmadim. Tinchroq joyda qayta yozing yoki matn yuboring. Hech narsa saqlanmadi.",
        "Овозни аниқ эшита олмадим. Тинчроқ жойда қайта ёзинг ёки матн юборинг. Ҳеч нарса сақланмади.",
        "Не удалось разобрать запись. Повторите в более тихом месте или напишите текстом. Ничего не сохранено.",
    ),
    "too_long": (
        "Ovozli xabar juda uzun. {n} daqiqagacha yuboring.",
        "Овозли хабар жуда узун. {n} дақиқагача юборинг.",
        "Сообщение слишком длинное. Отправьте не более {n} мин.",
    ),
    "too_big": ("Fayl juda katta (20 MB gacha).", "Файл жуда катта (20 МБ гача).", "Файл слишком большой (до 20 МБ)."),
    "too_many": (
        "Bitta xabarda juda ko‘p yozuv bor. Uni {n} tadan qilib bo‘lib yuboring.",
        "Битта хабарда жуда кўп ёзув бор. Уни {n} тадан қилиб бўлиб юборинг.",
        "Слишком много записей в одном сообщении. Отправляйте не более {n} за раз.",
    ),
    "voice_failed": (
        "Ovozli xabarni hozir o‘qib bo‘lmadi. Matn yuboring yoki birozdan keyin qayta urinib ko‘ring.",
        "Овозли хабарни ҳозир ўқиб бўлмади. Матн юборинг ёки бироздан кейин қайта уриниб кўринг.",
        "Сейчас не удалось распознать голосовое сообщение. Напишите текстом или попробуйте чуть позже.",
    ),
    "voice_off": (
        "Ovozli xabarlar hali yoqilmagan. Matn yuboring.",
        "Овозли хабарлар ҳали ёқилмаган. Матн юборинг.",
        "Голосовые сообщения пока не подключены. Напишите текстом.",
    ),
    "service_error": (
        "Xizmatda xatolik. Birozdan keyin qayta yuboring. Hech narsa saqlanmadi.",
        "Хизматда хатолик. Бироздан кейин қайта юборинг. Ҳеч нарса сақланмади.",
        "Ошибка сервиса. Отправьте ещё раз чуть позже. Ничего не сохранено.",
    ),
    "open_app": ("Hisobim", "Ҳисобим", "Мой учёт"),
    # Statistics
    "statistics": ("Statistika", "Статистика", "Статистика"),
    "day": ("Kun", "Кун", "День"),
    "week": ("Hafta", "Ҳафта", "Неделя"),
    "month": ("Oy", "Ой", "Месяц"),
    "year": ("Yil", "Йил", "Год"),
    "balance": ("Qoldiq", "Қолдиқ", "Остаток"),
    "vs_week": ("o‘tgan haftaning shu kunlariga qaraganda", "ўтган ҳафтанинг шу кунларига қараганда", "чем за те же дни прошлой недели"),
    "vs_month": ("o‘tgan oyning shu kunlariga qaraganda", "ўтган ойнинг шу кунларига қараганда", "чем за те же дни прошлого месяца"),
    "vs_year": ("o‘tgan yilning shu kunlariga qaraganda", "ўтган йилнинг шу кунларига қараганда", "чем за те же дни прошлого года"),
    "more_by": ("{n}% ko‘p", "{n}% кўп", "на {n}% больше"),
    "less_by": ("{n}% kam", "{n}% кам", "на {n}% меньше"),
    "where_expense": ("Nimaga sarflandi", "Нимага сарфланди", "На что потрачено"),
    "where_income": ("Qayerdan keldi", "Қаердан келди", "Откуда пришло"),
    "by_category": ("Turkumlar bo‘yicha", "Туркумлар бўйича", "По категориям"),
    "by_day": ("Kunlar bo‘yicha", "Кунлар бўйича", "По дням"),
    "by_month": ("Oylar bo‘yicha", "Ойлар бўйича", "По месяцам"),
    "previous_period": ("Oldingi davr", "Олдинги давр", "Предыдущий период"),
    "next_period": ("Keyingi davr", "Кейинги давр", "Следующий период"),
    "no_records_period": ("Bu davrda yozuv yo‘q.", "Бу даврда ёзув йўқ.", "За этот период записей нет."),
    "months": (
        "yanvar,fevral,mart,aprel,may,iyun,iyul,avgust,sentabr,oktabr,noyabr,dekabr",
        "январ,феврал,март,апрел,май,июн,июл,август,сентябр,октябр,ноябр,декабр",
        "январь,февраль,март,апрель,май,июнь,июль,август,сентябрь,октябрь,ноябрь,декабрь",
    ),
    "months_day": (
        "yanvar,fevral,mart,aprel,may,iyun,iyul,avgust,sentabr,oktabr,noyabr,dekabr",
        "январ,феврал,март,апрел,май,июн,июл,август,сентябр,октябр,ноябр,декабр",
        "января,февраля,марта,апреля,мая,июня,июля,августа,сентября,октября,ноября,декабря",
    ),
    "weekdays": ("Du,Se,Ch,Pa,Ju,Sh,Ya", "Ду,Се,Чо,Па,Жу,Ша,Як", "Пн,Вт,Ср,Чт,Пт,Сб,Вс"),
    "today": ("Bugun", "Бугун", "Сегодня"),
    "yesterday": ("Kecha", "Кеча", "Вчера"),
    "short_thousand": ("ming", "минг", "тыс."),
    "short_million": ("mln", "млн", "млн"),
    "short_billion": ("mlrd", "млрд", "млрд"),
    "currency": ("Valyuta", "Валюта", "Валюта"),
    # Web App
    "transactions": ("Yozuvlar", "Ёзувлар", "Записи"),
    "settings": ("Sozlamalar", "Созламалар", "Настройки"),
    "interface_language": ("Interfeys tili", "Интерфейс тили", "Язык интерфейса"),
    "language_note": (
        "Bot bu tanlovdan qat’i nazar uchala tilni ham tushunadi.",
        "Бот бу танловдан қатъи назар учала тилни ҳам тушунади.",
        "Бот понимает все три языка независимо от этого выбора.",
    ),
    "empty": ("Hali yozuv yo‘q.", "Ҳали ёзув йўқ.", "Записей пока нет."),
    "empty_hint": (
        "Botga ovozli xabar yoki matn yuboring, masalan: “Taksiga 50 ming sarfladim”.",
        "Ботга овозли хабар ёки матн юборинг, масалан: “Таксига 50 минг сарфладим”.",
        "Отправьте боту голосовое сообщение или текст, например: «Потратил 50 тысяч на такси».",
    ),
    "records_day": ("Shu kungi yozuvlar", "Шу кунги ёзувлар", "Записи за этот день"),
    "previous_month": ("Oldingi oy", "Олдинги ой", "Предыдущий месяц"),
    "next_month": ("Keyingi oy", "Кейинги ой", "Следующий месяц"),
    # Subscription
    "subscription": ("Obuna", "Обуна", "Подписка"),
    "expired": ("Obuna muddati tugadi.", "Обуна муддати тугади.", "Срок подписки закончился."),
    "expired_text": (
        "Davom etish uchun obunani to‘lang.",
        "Давом этиш учун обунани тўланг.",
        "Чтобы продолжить, оплатите подписку.",
    ),
    "price_line": ("Narxi: {price}, {n} kunga.", "Нархи: {price}, {n} кунга.", "Цена: {price} за {n} дн."),
    "for_days": ("{n} kunga", "{n} кунга", "за {n} дн."),
    "data_kept": ("Yozuvlaringiz saqlanib turibdi.", "Ёзувларингиз сақланиб турибди.", "Ваши записи сохранены."),
    "pay_click": ("Click orqali to‘lash", "Click орқали тўлаш", "Оплатить через Click"),
    "pay_later": (
        "To‘lov hali ulanmagan. Birozdan keyin qayta kiring.",
        "Тўлов ҳали уланмаган. Бироздан кейин қайта киринг.",
        "Оплата пока не подключена. Зайдите немного позже.",
    ),
    "demo": ("Demo", "Демо", "Демо"),
    "demo_banner": ("Obuna to‘lovi (demo)", "Обуна тўлови (демо)", "Оплата подписки (демо)"),
    "demo_open": ("Ko‘rish", "Кўриш", "Посмотреть"),
    "demo_text": (
        "To‘lov oynasi shunday ko‘rinadi. Hozir bot bepul, pul yechilmaydi.",
        "Тўлов ойнаси шундай кўринади. Ҳозир бот бепул, пул ечилмайди.",
        "Так будет выглядеть оплата. Сейчас бот бесплатный, деньги не списываются.",
    ),
    "demo_done": (
        "Bu demo: to‘lov bo‘lmadi va pul yechilmadi. Click ulangach, shu yerda haqiqiy to‘lov ochiladi.",
        "Бу демо: тўлов бўлмади ва пул ечилмади. Click улангач, шу ерда ҳақиқий тўлов очилади.",
        "Это демо: оплаты не было, деньги не списаны. После подключения Click здесь откроется настоящая оплата.",
    ),
    "back": ("Orqaga", "Орқага", "Назад"),
    "check_payment": ("To‘ladim, tekshirish", "Тўладим, текшириш", "Я оплатил, проверить"),
    "not_paid_yet": (
        "To‘lov hali kelmadi. Bir daqiqadan keyin yana tekshiring.",
        "Тўлов ҳали келмади. Бир дақиқадан кейин яна текширинг.",
        "Платёж ещё не поступил. Проверьте снова через минуту.",
    ),
    "paid_thanks": (
        "To‘lov qabul qilindi. Obuna {date} gacha amal qiladi.",
        "Тўлов қабул қилинди. Обуна {date} гача амал қилади.",
        "Оплата получена. Подписка действует до {date}.",
    ),
    "trial_left": ("Bepul sinov: {n} kun qoldi", "Бепул синов: {n} кун қолди", "Бесплатный период: осталось {n} дн."),
    "paid_left": ("Obuna: {n} kun qoldi", "Обуна: {n} кун қолди", "Подписка: осталось {n} дн."),
    "all_records": ("Barcha yozuvlar", "Барча ёзувлар", "Все записи"),
    "delete": ("Yozuvni o‘chirish", "Ёзувни ўчириш", "Удалить запись"),
    "delete_sure": ("Butunlay o‘chirilsinmi?", "Бутунлай ўчирилсинми?", "Удалить навсегда?"),
    "delete_yes": ("Ha, o‘chirish", "Ҳа, ўчириш", "Да, удалить"),
    "delete_no": ("Yo‘q", "Йўқ", "Нет"),
    "back": ("Orqaga", "Орқага", "Назад"),
    "more": ("Yana ko‘rsatish", "Яна кўрсатиш", "Показать ещё"),
    "original": ("Asl matn", "Асл матн", "Исходный текст"),
    "normalized": ("Tartibga keltirilgan matn", "Тартибга келтирилган матн", "Нормализованный текст"),
    "date": ("Sana", "Сана", "Дата"),
    "category": ("Turkum", "Туркум", "Категория"),
    "counterparty": ("Kim bilan", "Ким билан", "Контрагент"),
    "description": ("Izoh", "Изоҳ", "Описание"),
    "load_error": ("Yuklab bo‘lmadi. Qayta urinib ko‘ring.", "Юклаб бўлмади. Қайта уриниб кўринг.", "Не удалось загрузить. Попробуйте ещё раз."),
    # Categories
    "cat_food": ("Oziq-ovqat", "Озиқ-овқат", "Еда"),
    "cat_transport": ("Transport", "Транспорт", "Транспорт"),
    "cat_home": ("Uy-joy", "Уй-жой", "Жильё"),
    "cat_utilities": ("Kommunal", "Коммунал", "Коммунальные"),
    "cat_health": ("Salomatlik", "Саломатлик", "Здоровье"),
    "cat_clothes": ("Kiyim", "Кийим", "Одежда"),
    "cat_communication": ("Aloqa", "Алоқа", "Связь"),
    "cat_education": ("Ta’lim", "Таълим", "Образование"),
    "cat_entertainment": ("Ko‘ngilochar", "Кўнгилочар", "Развлечения"),
    "cat_business": ("Biznes", "Бизнес", "Бизнес"),
    "cat_salary": ("Oylik", "Ойлик", "Зарплата"),
    "cat_sales": ("Savdo", "Савдо", "Продажи"),
    "cat_other": ("Boshqa", "Бошқа", "Другое"),
    # Currencies
    "cur_UZS": ("so‘m", "сўм", "сум"),
    "cur_USD": ("dollar", "доллар", "долл."),
    "cur_EUR": ("yevro", "евро", "евро"),
    "cur_RUB": ("rubl", "рубль", "руб."),
}  # fmt: skip


def t(key: str, lang: str, **values: object) -> str:
    text = _S[key][_ORDER.index(lang)]
    return text.format(**values) if values else text


def catalog(lang: str) -> dict[str, str]:
    i = _ORDER.index(lang)
    return {k: v[i] for k, v in _S.items()}
