"""Does a text hold a password, a key or another credential?

Three ways to know one: a token with the shape that its issuer gives it, an address with a
password in it, and a word such as "password" or "PIN" beside a value that looks like one.
A placeholder, a type name, a reference to a variable and talk about passwords are ordinary
text. This is a finite list and no judge of meaning: a password that is a plain word ("the
password is sunflower") and a key of an unknown issuer without a word beside it are not
recognised. `docs/reference.md` says so to the person.
"""
from __future__ import annotations

import re
import unicodedata

_PLACEHOLDER = re.compile(
    r"your|example|placeholder|change[-_ ]?me|replace|insert|dummy|sample|redact|xxx|\.\.\.|…|\*\*\*|[<{]|\$[({]|\A\$"
    r"|%\(|\benv\b|process\.|fake|\bnot[-_ ]a|1234567890|abcdef|(?-i:\A[A-Z]+(?:_[A-Z]+)+\Z)", re.I)

# Tokens as their issuers write them.
_ISSUED = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"sk-[\w-]{16,}|(?:sk|rk)_(?:live|test)_\w{16,}|whsec_\w{16,}"
    r"|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{20,}|glpat-[\w-]{16,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])|AIza[\w-]{30,}|ya29\.[\w-]{20,}|GOCSPX-[\w-]{20,}"
    r"|xox[a-z]-[\w-]{16,}|xapp-[\w-]{16,}|SG\.[\w-]{16,}\.[\w-]{16,}|key-[0-9a-f]{32}|SK[0-9a-f]{32}"
    r"|npm_\w{30,}|pypi-[\w-]{20,}|dop_v1_\w{32,}|ntn_\w{20,}|secret_\w{32,}|hvs\.[\w-]{16,}|hf_\w{20,}"
    r"|shp(?:at|ss|ca|pa)_\w{24,}|pat\w{14}\.\w{32,}|lin_api_\w{20,}|figd_[\w-]{20,}|sb(?:p|_secret)_\w{20,}"
    r"|gsk_\w{30,}|xai-\w{30,}|pplx-\w{30,}|nvapi-[\w-]{30,}|r8_\w{30,}|dapi[0-9a-f]{32}|tskey-[\w-]{20,}"
    r"|sq0[a-z]{3}-[\w-]{20,}|AGE-SECRET-KEY-1\w{40,}|[MNO][\w-]{22,27}\.[\w-]{6}\.[\w-]{27,}|\d{8,10}:AA[\w-]{30,}"
    r"|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}|sk\.eyJ[\w-]{16,}\.[\w-]{16,}|AccountKey=[A-Za-z0-9+/=]{40,}"
    r"|hooks\.slack\.com/services/\w+/\w+/\w{16,}|discord(?:app)?\.com/api/webhooks/\d+/[\w-]{40,})")
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----\s*(?:[\w-]+: [^\n]*\n\s*)*[A-Za-z0-9+/=]{16}", re.I)
_ADDRESS = re.compile(r"[a-z][a-z0-9+.-]{1,20}://[^\s/:@]{0,80}:([^\s/@]{3,200})@", re.I)

_PASSWORD = (r"passwords?|passwd|passphrase|passcode|passwort|kennwort|mot de passe|contrase(?:ñ|n)a|clave|senha|wachtwoord"
             r"|hasło|şifre|парол[ьяю]|كلمة (?:المرور|السر)|密码|密碼|口令|パスワード|暗証番号|비밀번호|암호|पासवर्ड|รหัสผ่าน")
_KEY = (r"(?:api|access|account|auth|secret|private|signing|encryption|license|master|client|app)[ _-]?(?:key|token|secret|code)"
        r"|(?:bearer|refresh|personal|session|bot|oauth)[ _-]?token|credentials?|clientsecret|secret|token|pwd|schlüssel|clé|ключ|密钥|キー")
_LABEL = re.compile(rf"{_PASSWORD}|{_KEY}")  # on a text in small letters
_STEMS = ("pass", "pwd", "token", "secret", "key", "credential", "contrase", "clave", "senha", "kennwort", "wachtwoord", "hasło",
          "şifre", "парол", "كلمة", "密", "口令", "パス", "暗証", "キー", "비밀", "암호", "पास", "รหัส", "schlüssel", "clé", "ключ", "code")
_NAME = re.compile(r"_*[a-z]*(?:[A-Z][a-z]{2,}|[A-Z]{2,4}(?![a-z]))*[A-Z]?")  # userPasswordHash
_LINK_WORD = r"(?:is|was|are|ist|lautet|war|est|es|era|è|é|jest|это|هي|هو|是|为|為|は|が|는|은|है|คือ)"
_BESIDE = re.compile(rf"[\"'`*_]{{0,9}}\s{{0,40}}(?::=|[:=→]|(?<=\s)-{{1,2}}>?|->|\s{_LINK_WORD}(?!\w)|{_LINK_WORD}(?=\s))?[:=]?\s{{0,40}}[\"'`*]{{0,9}}([^\s\"'`]{{4,300}})", re.I)
# What follows a label inside one name: `_PROD` in `PASSWORD_PROD=`, `Count` in `tokenCount:`.
_WORD_GOES_ON = re.compile(r"(?:(?<=[a-z])(?=[a-z])|(?<=[A-Z])(?=[A-Z]))([a-z]+|[A-Z]+)")
_REST_OF_NAME = re.compile(r"([\w-]{1,60})[\"'`*]{0,3}\s{0,3}(?::=|[:=])[:=]?\s{0,40}[\"'`*]{0,9}([^\s\"'`]{1,300})", re.ASCII)
_OTHER_NAME = re.compile(r"([A-Za-z][\w-]*)[:=]")
_NAME_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
# The last word of a name says what the value is. These are about a secret, and are none.
_ABOUT = frozenset("""count counts counter limit limits length len size budget version ttl retry retries expiry expires expiration
    in at by age policy type kind name field url uri endpoint path file folder dir id ids min max format algo algorithm usage used
    cost price window rate per threshold quota status enabled required strength rotation""".split())
# These say which one it is, so the value is a secret also when it is made of words.
_WHICH = frozenset("""prod production dev development test testing staging stage live local admin root user guest db database old new value val
    base main primary secondary backup default current temp tmp wifi v""".split())
_STRONG = re.compile(r"[!#$%&*@^?+~=]")
_BEARER = re.compile(r"\bbearer\s+([\w.~+/=-]{12,})", re.I)
_PIN = re.compile(
    r"(?<!\w)(?:(pin)|pin(?:[ -]?code)?|cvv2?|cvc|security code|geheimzahl|code secret|código secreto|暗証番号|पिन"
    r"|(?:door|gate|alarm|safe|garage|unlock|entry|lock)(?: \w+)? code)"
    rf"(?!\w)[^\n.\d]{{0,24}}?(?:[:=]|\s|{_LINK_WORD})\s*(\d{{3,8}})(?![\w-])", re.I)
_CARD = re.compile(r"(?<![\w-])(?:\d{4}([ -])\d{4}\1\d{4}\1\d{4}|3\d{3}([ -])\d{6}\2\d{5}|[3-6]\d{14,15})(?![\w-])")
_CARD_WORD = re.compile(r"card|visa|amex|karte|carte|tarjeta|cartão|карт|卡|カード|카드|कार्ड|บัตร", re.I)
_CODES = re.compile(r"(?:recovery|backup|2fa|two-factor|rescue|wiederherstellungs|récupération|recuperación)[ -]?(?:2fa )?(?:codes?|keys?|schlüssel)"
                    r"[^\n\d]{0,30}?[:=]?\s*((?=[a-z0-9-]*\d)[a-z0-9]{4,}(?:[- ](?=[a-z0-9]*\d)[a-z0-9]{4,}|[a-z0-9]{4,}))", re.I)
_PHRASE = re.compile(r"(?:(?:seed|mnemonic)(?:[ -]?(?:phrase|words))?|(?:recovery|backup|secret)[ -]?(?:phrase|words)|wallet\W{1,3}(?:\w+ ){0,3}words)[^\n:=]{0,30}(?:[:=]|is|are)\s*[\"']?(?:\d*[. ]*[a-z]{3,8}[ \n]+){11,}[a-z]{3,8}", re.I)

_NUMBERS = re.compile(r"\d{4}[ -]\d{4,6}[ -]|\d{14}")
_PIN_WORD = re.compile(r"pin|cv[vc]|code|暗証番号|पिन|geheimzahl|código")
_BACK_WORD = re.compile(r"recovery|backup|2fa|two-factor|rescue|wiederherst|récup|recuper|seed|mnemonic|phrase|secret|wallet")


_DIGIT = re.compile(r"\d")
_RATE = re.compile(r"\d[\d.,_]*[a-zA-Z]{0,2}/(?:m?s|sec(?:ond)?|min(?:ute)?|h|hr|hour|d|day|w|week|mo|month|y|yr|year|req(?:uest)?|user|call|token|login"
                   r"|chat|session|message|run|query|page|key|seat|person)")  # 128000/day
_WORD_PART = re.compile(r"[A-Za-z]*\d{0,3}[a-z]{0,2}")


def _classes(value: str) -> tuple[bool, bool, bool, bool]:
    return (any(c.isdigit() for c in value), any(c.isupper() for c in value),
            any(c.islower() for c in value), any(c in "!#$%&*@^?+~=/" for c in value))


def _turns(value: str) -> int:
    """How often the kind of sign changes: a random text turns often, a name seldom."""
    kinds = ["0" if c.isdigit() else "A" if c.isupper() else "a" if c.islower() else "-" for c in value]
    return sum(a != b for a, b in zip(kinds, kinds[1:]))


_REFERENCE = re.compile(r"\$\{\{?[^{}]*\}\}?|\{\{[^{}]*\}\}|\$\([^()]*\)|(?-i:\$[A-Z_][A-Z0-9_]*|\$[a-z_][a-z0-9_]*)|%\([^()]*\)s|<[a-z _.:-]*>|.*(?:\.\.\.|…|\*\*\*|\[[A-Za-z0-9_^-]*[Aa]-[Zz]).*", re.I | re.S)
_PIECE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[A-Z]")
_SHORT_WORDS = frozenset("a an as at by db go id in is it jwt key my no of on or pw sk so the to uk us v wtf".split())


def _is_a_word(piece: str) -> bool:
    small = piece.lower()
    vowels = sum(small.count(sign) for sign in "aeiouy")
    return small in _SHORT_WORDS or len(small) >= 3 and vowels * 5 >= len(small) and not re.search(r"[^aeiouy]{5}", small)


def _is_a_placeholder(value: str) -> bool:
    """Whether a value only stands for a secret: `your-api-key`, `xxxxxxxx`, `<token>`.

    A random key can hold `xxx` or `your` by chance. So such a word excuses a value only when
    the rest is made of words too, or when the whole value is a reference (`${DB_PASSWORD}`).
    """
    if not _PLACEHOLDER.search(value):
        return False
    closers = "\"'`,;:.)]" + "*!" * (value[:2] in ("${", "{{"))  # `*` and `!` can be signs of a password in `$Gold!`
    if _REFERENCE.fullmatch(value.strip("\"'`,;")) or _REFERENCE.fullmatch(value.strip(closers)):
        return True
    if value.startswith("eyJ") and value.count(".") == 2:
        value = value.rpartition(".")[2]  # the first two parts of a web token are no secret
    if value.startswith(("AKIA", "ASIA")):  # letters of one kind only, in which a word shows badly
        return value.endswith("EXAMPLE") or "XXXXXX" in value
    rest = _PLACEHOLDER.sub(" ", re.sub(r"\A[a-z]{2,6}[-_]", "", value))  # `ghp_` names the issuer
    numbers = re.findall(r"\d+", rest)
    odd = sum(len(piece) for piece in _PIECE.findall(rest) if not _is_a_word(piece)) + (sum(map(len, numbers)) if len(numbers) > 3 else 0)
    if _STRONG.search(rest):  # `$Gold779!Mine`: nobody writes such signs into the name of a thing
        return not numbers and all(len(piece) > 2 and _is_a_word(piece) for piece in _PIECE.findall(rest))
    return odd <= max(1, len(value) * 0.15)


def _is_secret(value: str, sure: bool) -> bool:
    """Whether a value beside a word such as "password" is one. ``sure``: `:`, `=` or "is" stands between."""
    written = value
    value = value.strip(".,;:!)]}(。、\"'`*").rstrip("です입니다है")
    if len(value) < 6 or not _DIGIT.search(value) and (value.islower() or value.isupper()):
        return False  # the cheap question first: no rule below takes a word in one case for a secret
    if _RATE.fullmatch(value) or value[0] in "@#" or _is_a_placeholder(written) or not re.search(r"[A-Za-z0-9]", value):
        return False
    if re.match(r"[A-Za-z][\w]*(?:\(|\.[A-Za-z_]+\(?)|https?:|/|[A-Za-z]:\\|\d{4}-\d\d-\d\d(?:T[\d:.Z+-]+)?\Z", value) and not re.match(r"\D*\d.*[!#$%&*@^]", value):
        return False  # a call, a field of an object, an address, a path, a date
    digit, upper, lower, sign = _classes(value)
    if digit and (upper or lower) and sign and len(value) >= 8:
        return True
    if sure:
        return bool(digit and (upper or lower) and (len(value) >= 8 or sign)) or bool(
            upper and lower and len(value) >= 8 and (sign or not _NAME.fullmatch(value))) or bool(digit and len(value) >= 10)
    # Words and numbers with a sign between them are the name of a file, or of a thing in code.
    parts = [part for part in re.split(r"[-_./]+", value) if part]
    if len(parts) >= 4 and not re.search(r"[!#$%&*@^]", written) and sum(any(map(str.isdigit, part)) and not part.isdigit() for part in parts) < 2:
        return False
    return len(value) >= 10 and digit and (upper or lower) and _turns(value) >= 5


def _luhn(digits: str) -> bool:
    total = 0
    for place, sign in enumerate(reversed(digits)):
        number = int(sign) * (2 if place % 2 else 1)
        total += number - 9 if number > 9 else number
    return total % 10 == 0


def _is_a_name(value: str) -> bool:
    """Whether a value is made of words, as `gpt-4o-mini`, `X-Auth-Token` and `argon2id` are."""
    parts = re.split(r"[-_./]", value.strip(".,;:?)]}(\"'`*"))
    return all(map(_WORD_PART.fullmatch, parts)) and (len(parts) > 1 or sum(map(str.isdigit, value)) < 2)


def _is_secret_of(name: str, value: str) -> bool:
    """Whether ``value`` is a secret when the label goes on as ``name``: `_PROD`, `Count`, `s`."""
    parts = _NAME_PART.findall(name)
    last = parts[-1].lower() if parts else ""
    if last in _ABOUT:  # a number or a name. Only what cannot be one is a secret.
        digit, upper, lower, _sign = _classes(value)
        return digit and upper and lower and (bool(_STRONG.search(value)) or _turns(value) >= 5) and _is_secret(value, sure=True)
    return _is_secret(value, sure=True) and (last in _WHICH or last.isdigit() or not _is_a_name(value))


def _labelled(text: str, small: str) -> bool:
    for label in _LABEL.finditer(small):
        end = label.end()
        word_goes_on = _WORD_GOES_ON.match(text, end)
        if word_goes_on and word_goes_on[1] not in ("s", "S"):
            continue  # `tokenized`, `secretary`: another word
        longer = _REST_OF_NAME.match(text, end)
        if longer:
            if _is_secret_of(longer[1], longer[2]):
                return True
        else:
            beside = _BESIDE.match(text, end)
            if beside and _TOKEN.match(beside[1]):
                between = text[end:beside.start(1)]
                # A script without a word for "is" writes the value straight after the label.
                joined = between == "_" or not between and beside[1][0] == "-"  # a file name: `wifi-password-reset-on-Monday.md`
                sure = bool(between.strip(" \"'`*_")) or max(label[0]) >= "\u0370"
                other = _OTHER_NAME.match(beside[1])  # `token usage=12000/day`
                if not joined and (_is_secret_of(other[1], beside[1][other.end():]) if other else _is_secret(_TOKEN.match(beside[1])[0] if beside[1][0] not in '${<%[(' else beside[1], sure)):
                    return True
    return False


# --- A value anywhere on the line -------------------------------------------------------------
# People write "the password for the guest network is ...", "... (tax site password)" and "I changed
# the PIN of the card, it is now ...". So the word and the value are looked for on one line, in either
# order. What is taken for a password then depends on its form and on what stands beside it.

_SAID = re.compile(rf"(?:{_PASSWORD}|{_KEY}|heslo|salasana|l[öo]senord|adgangskode|passord|jelsz[óo]|parol[aă]|parole|пин|mật khẩu|kata sandi|κωδικ|סיסמ"
                   r"|(?<![a-zà-ÿ])(?:pass|pw|login|logins|passkey|inloggen|pincode|pin|sandi)(?![a-zà-ÿ])|zugangs|kunci|klucz|anahtar|chiave|llave|chave|sleutel|कुंजी|टोकन"
                   r"|токен|パス|トークン|令牌|토큰|패스워드|비번|(?:액세스|api) ?키|مفتاح|توكن|باسورد|الرقم السري|رمز (?:الوصول|الدخول|المرور))(?![a-z]{3})")  # not in `secretary`
_SAID_BEFORE = re.compile(rf"(?:{_SAID.pattern})\W{{0,3}}\Z")
_CODE_SAID = re.compile(r"code|c[óo]digo|codice|(?<!\w)(?:kod|pin|combi)|код|пин|コード|कोड|पिन|码|碼|코드|핀|رمز|كود"
                        r"|番号|번호|رقم|unlock|disarm|entsperr|d[ée]bloqu|desbloque|desactiva|sblocc|ontgrendel|odblok|разблок")
_PIN_SAID = re.compile(r"(?<!\w)(?:pin|pincode|passcode)(?!\w)|пин|暗証|पिन|पासकोड|핀번호|핀(?!\w)")
_CODE_NEAR = re.compile(r"code|c[óo]digo|codice|(?<!\w)(?:kod|pin|combi)|код|пин")
_PLACE = re.compile(
    r"door|gate|alarm|(?<!\w)safe(?!\w)|garage|lock|voice ?mail|(?<!\w)(?:sim|atm|hek|cajero|pas|tor|slot|kasa|bina)(?!\w)|card|phone|building|entrance|entry|shed|keypad|laptop|tablet"
    r"|tür|tresor|schließfach|schliessfach|spind|schloss|handy|karte|mailbox|eingang|einfahrt|porte|portail|coffre|casier|carte|immeuble|digicode|cadenas|interphone"
    r"|puerta|portal|caja fuerte|taquilla|tarjeta|móvil|buzón|edificio|candado|garaje|portão|cofre|cacifo|armário|cartão|telemóvel|celular|prédio|cadeado|garagem"
    r"|(?<!\w)(?:house|haus|casa|maison|huis)(?!\w)|porta|cancello|cassaforte|armadietto|carta|telefono|cellulare|allarme|segreteria|portone|lucchetto|bancomat|citofono|deur|poort|kluis|telefoon|schuur"
    r"|drzwi|bram[ay]|sejf|szafk|kart|telefon|poczt|domofon|garaż|kapı|dolap|garaj|двер|калитк|сейф|шкаф|карт|телефон|сигнализ|домофон|подъезд|ворот|гараж|зам[ко]"
    r"|दरवा|तिजोरी|लॉक|कार्ड|फ़ोन|फोन|गेट|अलार्म|ताल|ドア|玄関|ロック|金庫|ロッカー|カード|スマホ|携帯|警報|アラーム|留守電|鍵|门|門|保险|保險|柜|櫃|卡|手机|手機|报警|警报|车库|锁|鎖"
    r"|현관|도어|금고|사물함|카드|휴대폰|유심|알람|자물쇠|대문|باب|بواب|خزن|خزان|بطاق|هاتف|إنذار|مصعد|عمار|قفل")
# These make another thing of the word before or behind them: a price of a token, a manager of passwords.
_NOT_THE_VALUE = re.compile(
    r"(?<!\w)(?:error|zip|postal|post|country|area|promo|discount|status|http|exit|qr|source|dress|product|tracking|order|invoice|ticket|commit|version|release|fehler|erreur|errore|foutcode)(?:[ -]?code)?(?!\w)"
    r"|code postal|codice postale|c[óo]digo postal|postleitzahl|kod pocztowy|posta kodu|почтов|индекс|邮编|郵便番号|우편번호|البريدي|(?:pin|पिन)[ -]?(?:code|कोड)(?=\W{0,3}\d{6}(?!\d))"
    r"|(?:pass(?:word|wort)|token|key|secret|wachtwoord|kennwort)[ -]?(?:manager|provider|generator|limit|count|price|cost|budget|hash|policy|vault|usage|rotation|length|reset)")
# The signs of a script that needs no space before a value end one too.
_WIDE = "\u0600-\u06ff\u0900-\u097f\u0e00-\u0e7f\u1100-\u11ff\u3000-\u30ff\u3400-\u9fff\uac00-\ud7af\uff00-\uff0f\uff1a-\uff20"
_TOKEN = re.compile(rf"[^\s\"'`“”„«»‹›()\[\]{{}}<>|,;{_WIDE}]+")
_LINKS = frozenset("""is was now are to use used using enter type typed put set with by as be ist lautet jetzt nun auf mit ab nimm gilt heißt
    est maintenant devient avec mettre mets mis es era ahora con a por puse pon usa poner é agora com para usar coloquei pus è ora metti messo sarebbe
    nu naar met jest teraz to na z brzmi şu şimdi artık oldu yaptım это теперь на стоит है अब رکھا को هو الآن هي إلى صار أصبح""".split())
_WIDE_LINK = re.compile(r"(?:は|が|を|に|で|って|今|是|为|為|成|了|用|设|叫|는|은|이|가|를|을|값|है|हो|अब|रख|डाल|هو|هي|الآن|إلى|:|：|=|→|->|[-–—])\s*\Z")
_UNIT = re.compile(r"\s{0,2}(?:€|\$|£|₹|¥|円|元|원|%|°|eur|usd|chf|gbp|inr|tl|zł|kr|руб|km|kg|kb|mb|gb|tb|ms|mb/s|px|pcs|tokens?|requests?|times|days?|tage|users?|words?|zeichen|characters?)(?![a-z])", re.I)
_NUMBER_NAME = re.compile(r"(?:#|(?<!\w)(?:no|nr|n|room|ticket|zimmer|bus|line|route|flight|port|apt|unit|extension|ext|case|invoice|order|error|year|in|since|seit|until|bis|от|до|от)\.?|n°|№|n\.?º|号|第)\s{0,2}\Z", re.I)
_YEAR = re.compile(r"(?:19[5-9]|20[0-4])\d\Z")


def _form(value: str) -> int:
    """2: nobody writes such a sign for anything else. 1: it can also be the name of a thing. 0: no password."""
    bare = value.rstrip(".:!?…")
    digits = sum(map(str.isdigit, value))
    letters = sum(map(str.isalpha, value))
    if len(bare) < 7 or len(value) < 8 or not digits or letters < 2 or _is_a_placeholder(value) or _RATE.fullmatch(bare):
        return 0
    odd = sum(len(piece) for piece in _PIECE.findall(bare) if not _is_a_word(piece)) * 3 >= letters
    if (all(_classes(bare)) and (odd or re.search(r"[!#$%&*@^?+~]", bare)) and not re.search(r"://|=|\A[#@$]|[Aa]-[Zz]", bare)
            and not _is_a_name(bare) and _is_secret(bare, sure=False)):
        return 2  # small and large letters, a number and a sign, without the look of a name
    if re.search(r"://|[/\\=]|\A[@#$]|\w@\w[\w-]*\.\w|\.[A-Za-z]{1,5}\Z|:.*:|\A0x|…|\.\.|[Aa]-[Zz]", bare) or "_" in bare and not re.search(r"[!#$%&*@^?+~]", bare):
        return 0  # an address, a path, code, a file, a name in code
    if re.fullmatch(r"\d[\d.,:]*[-–]?[^\W\d_]{1,12}|[^\W\d_]{1,12}[-–]?\d+(?:[.,:]\d+)+[a-z]?|\d{1,2}[A-Za-z][a-z]+|[A-Z]{1,10}[-–]?\d+(?:[-–]\d+)*[A-Z]?|\d+(?:[-–:.]\d+)+\S{0,6}|\+?[\d-]+", bare):
        return 0  # `128000tokens`, `iOS18.1`, `1Password`, `INC-48213`, `2026-12-30T10`
    if re.search(r"[#$%&*@^+~]|[!?](?=.)", bare) or bare[-1:] in "#$%&*":
        return 2
    if odd and _turns(bare) >= 4 and not re.search(r"[-.]", bare) and not re.fullmatch(r"[0-9a-f]+|[0-9A-F]+", bare):
        return 2
    return int(digits > 1)


def _is_told(line: str, start: int, end: int) -> bool:
    """Whether the words around a value give it: `... is X`, `password X`, `X (the password)`, `[X]`, `to X`."""
    before, after = line[:start].rstrip("\"'`“”„«»*_ \t"), line[end:].lstrip("\"'`“”„«»*_ \t")
    opens = not before.strip("-*•># \t")
    if opens and not after or re.match(r"[-–—:=(→]|(?:is|ist|est|es|è|é|to|это|şu)\s" + r"|,|[^\x00-\u024f]" * opens, after) and (
            opens or _SAID.search(after[:60].lower())):
        return True
    if before[-1:] in ":=→(（[「【:)）]" or re.search(r"\s(?:->?|[-–—])\Z", line[:start].rstrip()) or _WIDE_LINK.search(before):
        return True
    last = re.search(r"[^\W\d_]+\Z", before)
    if not last:
        return False
    word = last[0].lower()
    return word in _LINKS or before[-2:-1] in "'’" and word == "s" or bool(_SAID_BEFORE.search(before.lower(), max(0, len(before) - 24)))


def _said_on_the_line(line: str, small: str) -> bool:
    """Whether a line names a password, a key or a code, and holds a value that looks like one."""
    word = _SAID.search(small)
    code = _CODE_SAID.search(small)
    pin = _PIN_SAID.search(small)
    place = pin or (word or code) and _PLACE.search(small)
    if not word and not (code and place):
        return False
    other = _NOT_THE_VALUE.search(small)
    for token in _TOKEN.finditer(line):
        value = token[0].strip(".:-–")
        if not _DIGIT.search(value) or re.search(r"(?:\$\{|\{\{|<|%\()\s*\Z", line[:token.start()]):
            continue  # `${NAME}` stands for a value
        if re.search(r"[-_/]", value) and (_SAID.search(value.lower()) or _CODE_SAID.search(value.lower())):
            continue  # the word is a part of it: `Inbox/2026-12-28-new-wifi-password.md`
        end = token.start() + len(token[0].rstrip(".:"))
        form = _form(value)
        if form and re.search(r"(?:hash|sha\d*|commit|ticket|version|build|id|uuid|serial|user(?:name)?|benutzer|usuario|utente)\W{0,3}\Z", small[:token.start()]):
            continue
        if form == 2 or form == 1 and not other and _is_told(line, token.start(), end):
            return True
        if place and not other and re.fullmatch(r"\d{4,8}", value) and not _UNIT.match(line, end) and not _NUMBER_NAME.search(line[:token.start()]):
            near = small[max(0, token.start() - 28):end + 28]
            if _is_told(line, token.start(), end) or not _YEAR.match(value) and (
                    _CODE_NEAR.search(near) or _PIN_SAID.search(small, max(0, token.start() - 9), end + 9)):
                return True
    return False


_LINE = 400  # signs that are looked at together


def _said(text: str, small: str) -> bool:
    lines = text.split("\n")
    at = 0
    for number, line in enumerate(lines):
        low = small[at:at + len(line)]
        at += len(line) + 1
        if number + 1 < len(lines) and len(line) < _LINE:
            # The value can stand alone on the next line: "Token for the server:".
            below = next((row.strip() for row in lines[number + 1:number + 3] if row.strip()), "")
            if below and " " not in below and len(below) < 80 and _DIGIT.search(below):
                line, low = f"{line} : {below}", f"{low} : {below.lower()}"
        if not _DIGIT.search(line):
            continue
        for start in range(0, max(1, len(line) - _LINE // 2), _LINE // 2):
            if _said_on_the_line(line[start:start + _LINE], low[start:start + _LINE]):
                return True
    return False


def _pins(text: str) -> bool:
    for pin in _PIN.finditer(text):
        # Six digits after "PIN" are also an Indian postal code, and one to three a pin of a chip.
        if not pin[0].lower().startswith(("pin", "पिन")) or len(pin[2]) > 3 and (len(pin[2]) != 6 or re.search(
                r"(?i)atm|card|bank|upi|sim|phone|door|locker|debit", text[max(text.rfind("\n", 0, pin.start()) + 1, pin.start() - 40):pin.end()])):
            return True
    return False


def _cards(text: str) -> bool:
    for card in _CARD.finditer(text):
        near = _CARD_WORD.search(text, max(0, card.start() - 60), card.end() + 60)
        valid = _luhn(re.sub(r"\D", "", card[0]))
        grouped = card[1] or card[2]
        if near and (valid or grouped) or valid and grouped:
            return True
    return False


_PICTURE = re.compile(r"data:image/[\w.+-]{1,40};base64,[A-Za-z0-9+/=]+")


def holds_credential(text: str) -> bool:
    if ";base64," in text:  # a picture inside a note: in so many random signs each form of a key comes up by chance
        text = _PICTURE.sub(" ", text)
    if not text.isascii():
        text = unicodedata.normalize("NFKC", text)
        if any(unicodedata.category(sign) == "Cf" for sign in set(text)):
            text = "".join(sign for sign in text if unicodedata.category(sign) != "Cf")
    small = text.replace("İ", "i").lower()  # the one letter that gets longer: the places in both texts must agree
    # Each question starts with a cheap one, because every request reads every note.
    if any(not _is_a_placeholder(found[0]) for found in _ISSUED.finditer(text)):
        return True
    if "private key" in small and _PRIVATE_KEY.search(text):
        return True
    if "://" in text and any(not _is_a_placeholder(found[1]) and not re.fullmatch(r"[a-z_]+", found[1])
                             for found in _ADDRESS.finditer(text)):
        return True
    if "bearer" in small and any(not _is_a_placeholder(found[1]) and any(c.isdigit() for c in found[1])
                                 for found in _BEARER.finditer(text)):
        return True
    if any(stem in small for stem in _STEMS) and _labelled(text, small):
        return True
    if _said(text, small):
        return True
    if _PIN_WORD.search(small) and _pins(text) or _NUMBERS.search(text) and _cards(text):
        return True
    return bool(_BACK_WORD.search(small)) and bool(_CODES.search(text) or _PHRASE.search(text))
