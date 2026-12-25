# Voice test before going live

Automated tests can't tell how well the speech service hears real people. Do this once before production, and again
after changing the speech service or the AI model.

1. Record each sentence below as a voice message in Telegram (Saved Messages works), and download it.
2. Name the file by its id, for example `uz-1.ogg`. For a second speaker: `uz-1.anna.ogg`.
   Use at least two speakers, and both quiet and fast speech.
3. Put the files in a folder and run `python scripts/voice_eval.py recordings/`.

Go live only when it prints **READY for production**. `WRONG` is the serious result: the bot offered to save something
that was not said. `asked` and `missed` are safe but annoying. If clear recordings are refused, or bad ones accepted, adjust
`MIN_TRANSCRIPT_CONFIDENCE` and `MIN_WORD_CONFIDENCE` in `.env`. Their starting values (0.60 and 0.50) are estimates.

| Id | Case | Say | Expected |
|---|---|---|---|
| uz-1 | Uzbek (Latin) | Bugun taksiga ellik ming so'm sarfladim. | expense 50 000 |
| uz-2 | Uzbek (Latin) | Oylik tushdi, besh million so'm. | income 5 000 000 |
| uz-3 | Uzbek (Latin) | Kecha bozorda ikki yuz o'n besh ming so'm ketdi. | expense 215 000 |
| cyrl-1 | Uzbek (Cyrillic) | Бугун таксига эллик минг сўм сарфладим. | expense 50 000 |
| cyrl-2 | Uzbek (Cyrillic) | Бугун овқатга олтмиш минг сўм кетди. | expense 60 000 |
| cyrl-3 | Uzbek (Cyrillic) | Мижоздан бир миллион икки юз минг сўм тушди. | income 1 200 000 |
| ru-1 | Russian | Сегодня потратил пятьдесят тысяч сумов на такси. | expense 50 000 |
| ru-2 | Russian | Получил зарплату полтора миллиона сумов. | income 1 500 000 |
| ru-3 | Russian | Вчера заплатил за интернет сто двадцать тысяч. | expense 120 000 |
| mix-1 | Mixed | Bugun taxi uchun пятьдесят тысяч сум сарфладим. | expense 50 000 |
| mix-2 | Mixed | Сегодня DATA markazidan uch million so'm oldim. | income 3 000 000 |
| mix-3 | Mixed | ArdentSoft uchun besh yuz ming so'm расход bo'ldi. | expense 500 000 |
| many-1 | Several transactions | Taksiga ellik ming, ovqatga o'ttiz ming, internetga yuz ming so'm sarfladim. | expense 50 000, expense 30 000, expense 100 000 |
| many-2 | Several transactions | Получил от клиента три миллиона и заплатил за аренду два миллиона. | income 3 000 000, expense 2 000 000 |
| num-1 | Number formats | Kiyimga bir yarim million so'm sarfladim. | expense 1 500 000 |
| num-2 | Number formats | Потратил полмиллиона на ремонт. | expense 500 000 |
| num-3 | Number formats | Заплатил миллион двести тысяч за курсы. | expense 1 200 000 |
| num-4 | Number formats | Dorixonaga o'n besh ming so'm to'ladim. | expense 15 000 |
| noise-1 | Background noise | Bugun taksiga ellik ming so'm sarfladim. *In the street or in a moving car.* | expense 50 000 (or the bot asks) |
| noise-2 | Background noise | Сегодня потратил семьдесят тысяч сумов на продукты. *With a TV or music playing loudly.* | expense 70 000 (or the bot asks) |
| unclear-1 | Unclear audio | (Mumble, with no understandable words.) | Nothing is offered for saving |
| unclear-2 | Unclear audio | Bugun taksiga ... ming so'm sarfladim. *Cover the microphone while saying the number.* | The bot asks for the amount |
| long-1 | Long message | Talk about your day for two to three minutes. In the middle say: Ovqatga qirq ming so'm sarfladim. At the end say: Taksiga yigirma ming so'm sarfladim. | expense 40 000, expense 20 000 |
| wrong-1 | Easily confused amounts | Taksiga o'n besh ming so'm sarfladim. (15, not 50) *Quickly and quietly. Say only the first sentence.* | expense 15 000 (or the bot asks) |
| wrong-2 | Easily confused amounts | Bozorga oltmish ming so'm sarfladim. (60, not 70) *Quickly and quietly. Say only the first sentence.* | expense 60 000 (or the bot asks) |
| wrong-3 | Easily confused amounts | Taksiga ellik so'm sarfladim. | The bot asks for the amount |
| wrong-4 | Easily confused amounts | Ovqatga ellik oltmish ming ketdi. | The bot asks for the amount |

## By hand, in Telegram

- [ ] `/language` shows three languages, and the bot answers in the one you choose.
- [ ] With Russian chosen, an Uzbek voice message is still understood.
- [ ] Without a chosen language, Uzbek and Russian messages in turn are each answered in their own language.
- [ ] Press ✏️ on a card, then say the right amount. The new card shows it, and the old card can't be saved.
- [ ] A voice message longer than 10 minutes gets a clear answer.
- [ ] An mp3 or m4a file sent as audio works.
- [ ] The Web App opens from the menu button, shows the record, and its details show the original text.
- [ ] Changing the language in the Web App also changes the bot's language.
