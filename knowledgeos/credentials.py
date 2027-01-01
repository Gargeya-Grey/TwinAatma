"""Does a text hold a password, a key or another credential?

There are two answers. `holds_credential` knows a clear one, and then the whole text is refused. `hide`
takes out a value that only looks like one, near a word for a password, and the text stays: a yes or no for
the whole text loses either ordinary notes or passwords.

Three ways to know one: a token with the shape that its issuer gives it, an address with a
password in it, and a word such as "password" or "PIN" beside a value that looks like one.
A placeholder, a type name, a reference to a variable and talk about passwords are ordinary
text. This is a finite list and no judge of meaning: a password that is a plain word ("the
password is sunflower") and most values without such a word near them are not recognised. `docs/reference.md` says so to the person.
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

_PLAIN_PASSWORD = (r"passwords?|passwd|passphrase|passcode|passwort|kennwort|mot de passe|contrase(?:ñ|n)a|senha|wachtwoord"
                   r"|hasło|şifre|парол[ьяю]|كلمة (?:المرور|السر)|密码|密碼|口令|パスワード|暗証番号|비밀번호|암호|पासवर्ड|รหัสผ่าน")
_PASSWORD = _PLAIN_PASSWORD + "|clave"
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
    rf"(?!\w)([^\n.\d]{{0,24}}?)(?:[:=]|\s|{_LINK_WORD})\s*(\d{{3,8}})(?![\w-])", re.I)
_NOTHING_BETWEEN = re.compile(rf"(?:\W|code|number|nummer|now|{_LINK_WORD}(?!\w))*", re.I)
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
    if not sure and re.fullmatch(r"(?:[A-Za-z]+/)+[\w. -]+", value):
        return False  # `password reset/sprint24`: a folder and a file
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
            if beside:
                between = text[end:beside.start(1)]
                # A script without a word for "is" writes the value straight after the label.
                # `wifi-password-reset-on-Monday.md` is a file name, and `ключица` or `парольная` is another word.
                joined = between == "_" or not between and (beside[1][0] == "-" or beside[1][0] > "\u0370" and beside[1][0].isalpha())
                sure = bool(between.strip(" \"'`*_")) or max(label[0]) >= "\u0370"
                other = _OTHER_NAME.match(beside[1])  # `token usage=12000/day`
                value = _WIDE_SIGN.split(beside[1], maxsplit=1)[0]  # 密码记得每90天改一次
                if not joined and (_is_secret_of(other[1], beside[1][other.end():]) if other else _is_secret(value, sure)):
                    return True
    return False


# --- A value that is hidden, in a note that stays ----------------------------------------------
# People write "the password for the guest network is ...", "... (tax site password)" and "I changed it,
# it is now ...". Whether such a value is a password or the name of a server is often not to be told.
# Two releases answered with yes or no for the whole text: a careful answer gave passwords away, and
# a wide one took ordinary notes out of memory. So here the note stays, and only the value is not shown.
# A wrong guess costs one word of a line that speaks about a password, and the line says so itself.

HIDDEN = "(hidden, it looks like a password)"  # no `:` and no bracket of YAML: it can stand in a metadata block

_ABOUT_ONE = r"(?![ _-]?(?:manager|polic|hash|hint|length|generator|rules?(?!\w)|strength|less|protect|vault|field|format|foránea|primaria|externa))"
# `pass` is also a ticket, a road and a verb, and `clave` is also "important". Only the forms that name a password count.
_TICKETS = "boarding ski bus day season gym museum parking hall press rail interrail park travel train lift visitor festival backstage transit city tram metro ferry swim".split()
_PASS = ("(?=pass)" + "".join(f"(?<!{word}[ -])" for word in _TICKETS) + r"(?<![a-zà-ÿ])pass(?=[*_\"`]{0,2}\s?[:=|])"
         r"|(?<![a-z])(?:wi-?fi|wlan|admin|root|login|user(?:name)?|router|db|e?-?mail)[ _/-]pass(?![a-zà-ÿ])|(?<![a-z])my pass (?:is|was)(?!\w)")
_CLAVE = (r"(?<!palabra )(?<!palabras )(?<![a-z])claves?(?= ?[*`]{1,2}\S)|(?<![a-z])(?:la|una|mi|tu|su|nueva|nuestra|vieja|las|mis|sus|esta|esa|otra|con|sin|cuya) claves?(?![a-z])"
          r"|(?<!palabra )(?<!palabras )(?<![a-z])claves?(?=[*_]{0,2}\s?[:=|]| (?:del?|para|es|wi-?fi|nueva)(?![a-z]))|(?:\A|[\n#|>*•-]\s{0,3})claves?(?=[*_ ]{0,3}(?:\n|\Z))")
_WIFI_KEY = (r"(?:wi-?fi|wlan|wpa\d?|network|netzwerk)[ -]?(?:network |security |sicherheits)?(?:key|schlüssel|sleutel)(?![a-z])"
             r"|(?<![a-z])(?:clé|cle|chiave|chave|klucz)(?: (?:du|de|del|della|do|da|la|box)){0,3} wi-?fi")
_SAYS_PASSWORD = re.compile(
    rf"(?:{_PLAIN_PASSWORD}|{_PASS}|{_CLAVE}|{_WIFI_KEY}|(?:pass|kenn|geheim)w[oö]rt|mots?[\s-]de[\s-]passe|palavras?[\s-]passe|(?<!\w)mdps?(?!\w)|secret word|pass[\s-](?:phrase|word)"
    r"|has[łl][oa]|haseł|[şs]ifre|парол|كلم(?:ة|ه|ات) (?:ال)?(?:مرور|سر)|hesl[oa]|salasana|l[öo]senord|adgangskode|passord|jelsz(?:[óo]|av)|parol[aăe]|mật khẩu|kata sandi|κωδικ|סיסמ|lozink|contraseny|رمز ?عبور|گذرواژه|پاس ?ورڈ|পাসওয়ার্ড|கடவுச்சொல்"
    r"|(?<![a-zà-ÿ${])(?:pws?|pwds?|inloggen|sandi|zugangscode|zugangswort)(?![a-zà-ÿ\d])|パス(?!ポ|タ|テ)|合言葉|पासकोड|कूटशब्द|패스워드|비번|باسورد|الرقم السري)" + _ABOUT_ONE)
_LOGINS = (r"zugangsdaten|anmeldedaten|login ?daten|credentials?|creds|identifiants|codes? d'acc[èe]s|credenziali|credenciales|inloggegevens|toegangscodes?"
           r"|доступы|логины|ログイン情報|账号密码")
_SAYS_KEY = re.compile(rf"(?:{_KEY}|(?<![a-zà-ÿ])(?:login|logins|passkey|wi-?fi|wlan|vpn|ssh)(?![a-zà-ÿ])|zugang|anmeld|acc[eè]so?|acesso|connexion|ログイン|로그인|登录|登錄|लॉगिन|учётка|kunci|klucz|anahtar|chiave|llave|chave|sleutel|कुंजी|टोकन|токен|логин"
                       r"|トークン|令牌|토큰|(?:액세스|api) ?키|مفتاح|توكن|رمز (?:الوصول|الدخول|المرور))(?![a-z]{3})|" + _LOGINS)
_SAYS_API_KEY = re.compile(rf"(?:{_KEY})(?![a-z]{{3}})|(?:chiave|chave|clave|klucz)(?: \w{{1,3}})? api")
# A list with such a heading holds user names too. There a value that is like a name stays.
_SAYS_LOGINS = re.compile(_LOGINS)
_SAYS_CODE = re.compile(r"code|c[óo]digo|codice|(?<!\w)(?:kod|pin|combi)|код|пин|コード|कोड|पिन|码|碼|코드|핀|رمز|كود"
                        r"|番号|번호|رقم|unlock|disarm|entsperr|d[ée]bloqu|desbloque|desactiva|sblocc|ontgrendel|odblok|разблок")
_SAYS_PIN = re.compile(r"(?<!\w)(?:pin|pincode|passcode)(?!\w)|пин|暗証|पिन|पासकोड|핀번호|핀(?!\w)")
_OPENS = re.compile(
    r"door|gate|alarm|(?<!\w)safe(?!\w)|garage|lock|voice ?mail|(?<!\w)(?:sim|atm|hek|cajero|pas|tor|slot|kasa|bina)(?!\w)|card|phone|building|shed|keypad|laptop|tablet"
    r"|tür|tresor|schließfach|schliessfach|spind|schloss|handy|karte|mailbox|einfahrt|porte|portail|coffre|casier|carte|immeuble|digicode|cadenas|interphone"
    r"|puerta|portal|caja fuerte|taquilla|tarjeta|móvil|buzón|edificio|candado|garaje|portão|cofre|cacifo|armário|cartão|telemóvel|celular|prédio|cadeado|garagem"
    r"|(?<!\w)(?:house|haus|casa|maison|huis)(?!\w)|porta|cancello|cassaforte|armadietto|carta|telefono|cellulare|allarme|segreteria|portone|lucchetto|bancomat|citofono|deur|poort|kluis|telefoon|schuur"
    r"|drzwi|bram[ay]|sejf|szafk|kart|telefon|poczt|domofon|garaż|kapı|dolap|garaj|двер|калитк|сейф|шкаф|карт|телефон|сигнализ|домофон|подъезд|ворот|гараж|зам[ко]"
    r"|दरवा|तिजोरी|लॉक|कार्ड|फ़ोन|फोन|गेट|अलार्म|ताल|ドア|玄関|ロック|金庫|ロッカー|カード|スマホ|携帯|警報|アラーム|留守電|鍵|门|門|保险|保險|柜|櫃|卡|手机|手機|报警|警报|车库|锁|鎖"
    r"|현관|도어|금고|사물함|카드|휴대폰|유심|알람|자물쇠|대문|باب|بواب|خزن|خزان|بطاق|هاتف|إنذار|مصعد|عمار|قفل")
# A number beside one of these is wanted, and opens nothing.
_ANOTHER_CODE = re.compile(
    r"(?<!\w)(?:confirmation|booking|reservation|reference|tracking|order|invoice|ticket|error|zip|postal|post|country|promo|discount|voucher|status|http|exit|qr|source|dress|product|commit"
    r"|version|release|review|colou?r|farb\w*|couleur|colore|koloru|article|model|class|meeting|area|verification|fehler|buchungs?\w*|bestell\w*|bestätigungs\w*|erreur|errore|foutcode|réservation|reserva|prenotazione|boeking\w*|rezerwac\w*|брон\w*)(?:[ -]?code)?(?!\w)"
    r"|code postal|codice postale|c[óo]digo postal|postleitzahl|kod pocztowy|posta kodu|почтов|индекс|邮编|郵便番号|우편번호|البريدي|予約|预订|예약|(?:pin|पिन)[ -]?(?:code|कोड)(?=\W{0,3}\d{6}(?!\d))")

# A script that needs no space before a value ends one too.
_WIDE = "\u0600-\u06ff\u0900-\u097f\u0e00-\u0e7f\u1100-\u11ff\u3000-\u30ff\u3400-\u9fff\uac00-\ud7af"
_FULL_WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_WIDE_SIGN = re.compile(f"[{_WIDE}]")
_WRAP = "\"'`“”„«»‹›|<>"
_RUN = re.compile(rf"(?:[^\s{_WIDE}{_WRAP}]|[{_WRAP}](?=[^\s{_WIDE}{_WRAP}/]))+")
_BEFORE_IT = re.compile(rf"(?:</?[a-z]+>|[{_WRAP}(\[{{*:=,;]|_(?=[^\W_]*_\Z)|->|[-–—](?=[-–—\W]))*")
_BEHIND_IT = re.compile(rf"[{_WRAP})\]}}*,.;:]*\Z")
_SENTENCE = re.compile(r"(?:(?<=[.?])|(?<=[^\W\d_]!))\s+(?=[^\W_a-zà-ÿ]|[\"“«¿¡])|(?<=[。！？])")  # `Kaffee2024! (tax site)` goes on
_LINKS = frozenset("""is was now are to use used using enter type typed put set with by as be ist einfach lautet jetzt nun auf mit ab nimm gilt heißt
    est maintenant devient avec mettre mets mis à es era ahora con a por puse pon usa poner é agora com para usar coloquei pus è ora metti messo sarebbe
    nu naar met jest teraz to na z brzmi been reads became was war hieß été était devient etait era fue foi és er är je este là adalah byl byla bylo było şu şimdi artık oldu yaptım currently actuellement actualmente attualmente aktuell atualmente obecnie сейчас это теперь на стоит है अब رکھا को هو الآن هي إلى صار أصبح""".split())
_WIDE_LINK = re.compile(r"(?:は|が|を|に|で|って|今|是|为|為|成|了|用|设|叫|는|은|이|가|를|을|값|है|हो|अब|रख|डाल|هو|هي|الآن|إلى|:|=|→|->|[-–—])\s*\Z")
_UNITS = (r"(?:st|nd|rd|th|er|[ap]m|h|hrs?|min|sec|days?|weeks?|months?|years?|tage|times|€|\$|£|₹|¥|円|元|원|%|°|eur|usd|chf|gbp|inr|tl|zł|kr|руб|km|kg|kb|mb|gb|tb|ms|px|pcs"
          r"|lines?|zeilen|lignes|líneas|euros?|dollars?|bits?|bytes?|tokens?|requests?|users?|words?|zeichen|char(?:acter)?s?|signs?|x)")
_UNIT = re.compile(rf"\s{{0,2}}(?:{_UNITS}(?![a-z])|[年月日時时分秒回字文天번년월일회자])", re.I)
_NUMBER_NAME = re.compile(r"(?:#|(?<!\w)(?:no|nr|n|pr|room|ticket|zimmer|bus|line|route|flight|port|apt|unit|extension|ext|case|invoice|order|error|hotline|call|dial|ending|year|in|since|seit|until|bis|от|до)\.?|n°|№|n\.?º|号|第)\s{0,2}\Z", re.I)
_NUMBER_OF = re.compile(r"(?<!\w)(?:hash|sha\d*|commit|id|uuid|serial|build)\W{0,3}\Z")
_NAME_OF = re.compile(r"(?<!\w)(?:hash|sha\d*|commit|id|uuid|serial|build|ticket|version|user(?:[ -]?name)?|login|account|benutzer(?:name)?|usuario|utente|utilisateur|utilizador)\W{0,3}\Z")
_DIGITS = re.compile(r"[A-Z*]?\d{4,24}[A-Z#*]?")  # the Wi-Fi key of a router can have 20
_NEXT_PART = re.compile(r"[,;](?!\s*(?:that|this|it|das|c'est|es|esa|è|è|это|to|dat)(?!\w))|\s(?:and|und|et|y|e|en|i|ve|и)\s")
_PAIR = re.compile(r"(?<![^\s|])(?:[^\s|@]+@[^\s|]+|admin\w*|root|user\w*|(?=[^\s|/]*[\d_.])[^\s|/]+)\s{1,3}/\s{1,3}[`*]{0,3}\Z", re.I)  # `max@post.example / X`
_NEW_ONE = re.compile(r"[\s>*+•-]*(?:the )?(?:new|neu(?:es)?|nouveau|nouvelle|nuev[oa]|nuov[oa]|nov[oa]|nieuwe?|now[ey]?|yeni|новый|стало|新|새|jetzt|maintenant|ahora|agora|ora|adesso|nu|teraz|şimdi|теперь|сейчас|今|现在|old|before|previous|alt(?:es)?|vorher|ancien(?:ne)?|avant|antes|vieja|vecchia|antiga|oud|stare|старый|旧|이전)(?: one)?[*_]{0,2}\s?[:=]", re.I)
_STANDS_FOR_ONE = re.compile(r"\$?\{\{?[^{}\s]*\}|\$\(|%\(")
_JOINT = re.compile(r"[\"'`*]{0,3}(?::=|[:=(\[])[\"'`*]{0,3}|(?<=[^\x00-\u036f])")
_YEAR = re.compile(r"(?:19[5-9]|20[0-4])\d\Z")
_NO_PASSWORD = re.compile(
    # an address, a path, a file, a tag, code
    r".*(?:://|\w@\w[\w-]*\.\w|\.[A-Za-z][A-Za-z0-9]{0,4}\Z|\A[/~\\]|\A0x|\.\.|…|(?<![a-z])a-z(?![a-z])|\(\)).*|[@#][\w-]+|[a-z_][\w,-]*=.*|(?:[\w.-]+/)+[\w.-]*"
    # a public key, a day, a time, an amount, a version
    r"|AAAA[A-Za-z0-9+/=]{40,}|\d{1,4}[-./]\d{1,2}[-./]\d{1,4}(?:T\S*)?|\d{1,2}[:.h]\d\d\S{0,3}|[\d.,:]+[-–]?" + _UNITS + r"|v?\d+(?:[-–:.,]\d+)+\S{0,6}|[^\W\d_]{1,12}[-–]?v?\d+(?:[.,]\d+)+\S{0,4}|\+?[\d()-]{7,}"
    # a reference, a standard, a program
    r"|(?-i:[A-Z]{2,10}(?:-[A-Z]{1,5})?-\d+[A-Z]{0,3}(?:-\w{1,6})*)|(?:aes|sha|rsa|rfc|iso|kb|wpa|md|pbkdf|hs|rs|es|utf|cve|ipv|oauth|base|argon|ed|bcrypt|scrypt|e|q)-?\d{1,7}(?:-\w{1,5}|id)*"
    r"|1password\S{0,2}|keepass\w{0,3}|(?:windows|win|office|microsoft|macos|ios|ipados|android|ubuntu|debian|python|node|java|php)-?\d{1,4}\w?", re.I)


_SIGNS_ALLOWED = re.compile(r"a-z(?:a-z|0-9|\\d|_)|(?<!\d)0-9\]|\A(?:pkcs|[cf])#\d{1,3}\W*\Z", re.I)  # `[A-Za-z0-9]{12,64}` says how one must look, `PKCS#12` is a format


def _kind(value: str) -> int:
    """2: such a mix of signs names nothing else. 1: it can also be the name of a thing. 0: no password."""
    bare = value.rstrip(".:!?…")
    digits, letters = sum(map(str.isdigit, value)), sum(map(str.isalpha, value))
    inside = re.search(r"[#$%*@^~&=]|[!?+](?=.)", bare) or bare[-1:] in tuple("#$%*")
    if len(value) < 6 or not letters or not (digits or inside) or _SIGNS_ALLOWED.search(value) or _is_a_placeholder(value) or _RATE.fullmatch(bare) or (
            _NO_PASSWORD.fullmatch(bare) and not re.search(r".[#$%*^]|.[!?](?=.)", bare.replace("://", "@"))):
        return 0
    if not digits:
        return int(bool(re.search(r"[#$%*@^~]|!(?=.)", bare)) and not re.search(r"[/=]|\A\W", bare))
    odd = sum(len(piece) for piece in _PIECE.findall(bare) if not _is_a_word(piece)) * 3 >= letters
    if digits and letters > 1 and len(bare) > 6 and "/" not in bare and (
            inside and not re.search(r"=|\A[@#]", bare) or digits > 1 and value[len(bare):len(bare) + 1] == "!" and bare.lower() != bare
            or odd and _turns(bare) >= 4 and not re.search(r"[-._]", bare) and not re.fullmatch(r"[0-9a-f]+|[0-9A-F]+", bare)
            or odd and _turns(bare) >= 5 and digits > 1 and not _is_a_name(bare) and all(_classes(bare)[:3])
            or re.fullmatch(r"(?=.*\d)(?=.*[A-Z])[A-Za-z0-9]{6}(?:-[A-Za-z0-9]{6}){2}", bare)):  # as an iPhone makes them
        return 2
    return 1


def _is_like_a_name(value: str) -> bool:
    """`web-prod-01`, `Windows11`: words with a short number."""
    return all(map(_WORD_PART.fullmatch, re.split(r"[-_./]", value.rstrip(".:!?"))))


_NEAR = 160  # signs


def _is_told(line: str, small: str, begin: int, start: int, end: int) -> bool:
    """Whether the words around a value give it: `... is X`, `password X`, `X (the password)`, `[X]`, `to X`."""
    from_here = max(begin, start - _NEAR)  # ``begin``: of its sentence
    raw, after = line[from_here:start], line[end:end + _NEAR].lstrip("\"'`“”„«»‹›*_ \t\r.!")
    before = raw.rstrip("\"'`“”„«»‹›*_ \t\r")
    opens = not before.rpartition("\n")[2].strip("-*•>#0123456789.) \t")
    if opens and (after[:1] in ("", "\n") or _SAYS_PASSWORD.search(small, end, end + _NEAR)):
        return True
    before = before.rstrip()
    if before[-1:].isalpha() and before[-1] > "\u024f":
        return True  # letters of another script end here
    if raw[-1:] in tuple("`*") or before[-1:] == "," and line[end:end + 1] in ("", *",.;!\n"):
        return True
    if (opens or _SAYS_PASSWORD.search(small, end, end + 60) or _SAYS_CODE.search(small, end, end + 60)) and (
            re.match(r"[-–—:=(→\[]|<-|←|(?:is|ist|est|es|è|é|to|это|şu|as|als|como|come|comme)\s", after) or opens and re.match(r",|[^\x00-\u024f]", after)):
        return True
    if before[-1:] and before[-1] in ":=→([「【{)]|" or re.search(r"\s(?:->?|[-–—])\Z", raw.rstrip()) or _WIDE_LINK.search(before):
        return True
    last = re.search(r"[^\W\d_]+\Z", before)
    if not last:
        return False
    beside = max((found.end() - from_here for found in _SAYS_PASSWORD.finditer(small, max(0, from_here + len(before) - 24), from_here + len(before))), default=0)
    return last[0].lower() in _LINKS or before[-2:-1] in tuple("'’") and last[0] == "s" or beside > 0 and not re.search(r"\W\w", before[beside:])


def _runs(line: str, start: int, end: int):
    for run in _RUN.finditer(line, start, end):
        first = _BEFORE_IT.match(run[0]).end()
        last = _BEHIND_IT.search(run[0], first).start()
        if last > first:
            yield run.start() + first, run.start() + last


def _hidden_in(line: str, small: str, start: int, end: int, near: bool, listed: bool, spoken: bool):
    """``(start, end, sure)`` of what one sentence does not show.

    ``near``: the sentence before named a password. ``listed``: it stands in a list of them. ``spoken``: a line shortly before did.
    """
    password = _SAYS_PASSWORD.search(small, start, end)
    key = password or near or listed or _SAYS_KEY.search(small, start, end)
    code = _SAYS_PIN.search(small, start, end) or _SAYS_CODE.search(small, start, end) and _OPENS.search(small, start, end)
    code = code and not _ANOTHER_CODE.search(small, start, end)
    api = _SAYS_API_KEY.search(small, start, end)
    if not (key or code or spoken or line.find(" / ", start, end) >= 0):
        return
    for first, last in _runs(line, start, end):
        if _is_a_placeholder(line[first:last]) or _STANDS_FOR_ONE.match(line, first) or re.search(r"[${]\{\s?\Z", line[max(0, first - 3):first]):
            continue
        named = _SAYS_PASSWORD.search(small, first, last) or _SAYS_KEY.search(small, first, last)
        if named:  # `password=Kaffee2024` holds one, and `docs/password-policy-2026.md` does not
            joint = _JOINT.match(line, named.end(), last)
            if not joint or joint.end() >= last or line.startswith("//", joint.end()):
                continue
            first = joint.end()
            if _STANDS_FOR_ONE.match(line, first):
                continue
        value = line[first:last]
        kind = _kind(value + "!" * line.startswith("!", last))
        before = small[max(start, first - 24):first]
        if kind == 1 and api and first > api.start() and not _is_a_name(value) and _is_secret(value, sure=True) and _is_told(line, small, start, first, last):
            yield first, last, False
        elif kind == 2 and (key or code or spoken) and not _NUMBER_OF.search(before):
            yield first, last, bool(password or near or listed) or not spoken and _is_told(line, small, start, first, last)
        elif kind and _PAIR.search(line, max(start, first - 80), first) and not re.match(r"[^\S\n]*[^\s|.,;)]", line[last:last + 9]):
            yield first, last, False
        elif kind and (password or near or listed) and not _NAME_OF.search(before):
            behind = password and first > password.start()
            # `My login is maria1987, the password is in the safe`: another part of the sentence.
            if password and not behind and (password.start() - last > _NEAR or _NEXT_PART.search(small, last, password.start())):
                continue
            if named or _is_told(line, small, start, first, last) or behind and not _is_like_a_name(value) or listed and not line[last:].partition("\n")[0].strip(" .!\r"):
                yield first, last, False
        elif _DIGITS.fullmatch(value) and not _UNIT.match(line, last) and not _NUMBER_NAME.search(before):
            told = _is_told(line, small, start, first, last)
            if told and (near or password and first > password.start() or listed and len(value) > 5) or code and len(value) < 9 and (
                    told or not _YEAR.match(value) and _SAYS_CODE.search(small, max(start, first - 28), min(end, last + 28))):
                yield first, last, False


# Lines that belong together: a sentence can go on in the next line, and a list, a table and `key: value` do not.
_BLOCK = re.compile(r"[^\n]+(?:\n(?![ \t\r>]*(?:\n|[-*+•]\s|#|\d+[.)]\s|[^\s:]{1,30}(?: [^\s:]{1,30}){0,4}\s?:)|[^\n|]*\|)[^\n]+)*")
_HEADING = re.compile(r"\s{0,3}(#+)\s")
_UNDERLINED = re.compile(r"[^\n]+\n\s{0,3}(=+|-{3,})\s*")
_LISTED = re.compile(r"\s*(?:[-*+•>]|\d+[.)]|[^\s:]{1,30}(?: [^\s:]{1,30}){0,4}\s?:)")
_BEFORE_WORDS = re.compile(r"[\s#>*_•+-]*(?:\[![a-z]+\]\s*)?(?:\d+[.)]\s+)?[*_]*")
_NO_LIST_OF = re.compile(r"reset|chang|recover|flow|screen|page|form|prompt|\d")
_A_LIST = 9  # below a line such as `Passwords:`. Below a heading, `listed` is its level: 1 to 6


def announces(line: str, titled: bool = False) -> bool:
    """Whether a line says that passwords follow: `## 3. Passwords`, `**Mots de passe**`, `Here are my passwords:`."""
    small = line.replace("İ", "i").lower()
    said = _SAYS_PASSWORD.search(small) or _SAYS_LOGINS.search(small)
    if not said or "|" in line:
        return False
    first = _BEFORE_WORDS.match(small).end()
    words = re.sub(r"\([^()\n]*\)|(?<!\d)(?:19|20)\d\d(?!\d)|\n[ \t]*(?:=+|-+)[ \t\r\n]*\Z", " ", small[first:])
    colon = line.rstrip(" *_\r").endswith(":")
    most = 9 if colon or titled and said.start() == first else 4 if titled else 3
    return len(words.split()) <= most and not _NO_LIST_OF.search(words)


_ORIGIN = re.compile(r"(?m)^source: .*\(([^()\n]+)\)[\"']?\s*$")
_THE_WHOLE = -1  # each line of the text stands in a list of passwords


def _hidden_places(text: str, name: str = ""):
    """``(start, end, sure)`` of the values that `hide` does not show, in order."""
    if HIDDEN in text:
        text = text.replace(HIDDEN, "·" * len(HIDDEN))  # its own words name a password
    if not text.isascii():
        text = text.translate(_FULL_WIDTH)
    all_small = text.replace("İ", "i").lower()
    # A note called `Passwords.md`, and a line that an import took out of a list with that heading.
    origin = _ORIGIN.search(text, 0, 2000) if text.startswith("---") else None
    whole = _THE_WHOLE if announces(name) or origin and announces(origin[1]) else 0
    if _PIN_WORD.search(all_small):
        yield from ((start, end, False) for start, end, _beside in _pins(text))
    near, listed, inside, column, spoken = False, whole, -1, None, 0
    for block in _BLOCK.finditer(text):
        line, small, at = block[0], all_small[block.start():block.end()], block.start()
        says = _SAYS_PASSWORD.search(small)
        heading = _HEADING.match(line)
        underlined = _UNDERLINED.fullmatch(line)
        level = len(heading[1]) if heading else (1 if underlined[1][0] == "=" else 2) if underlined else 0
        fence = line.lstrip().startswith(("```", "~~~"))
        if "|" in line:
            cells = [cell.span() for cell in re.finditer(r"[^|]+", line)]
            if cells and not line[:cells[0][1]].strip(" \t|"):
                del cells[0]
            if says:
                column = next((number for number, (start, end) in enumerate(cells) if start <= says.start() < end), None)
            elif column is not None and column < len(cells):
                for start, end in _runs(line, *cells[column]):
                    if _kind(line[start:end]) or re.fullmatch(r"\d{4,}", line[start:end]):
                        yield at + start, at + end, False
                continue
        else:
            column = None
        if level and level <= listed or listed == _A_LIST and not fence and (
                not _LISTED.match(line) and len(line.split()) > 1 or len(line) - len(line.lstrip(" \t")) <= inside):
            listed = whole
        near = near and (near == ":" or len(line.split()) == 1)
        if not (says or near or spoken or listed or " / " in line or _SAYS_KEY.search(small) or _SAYS_CODE.search(small) or _SAYS_PIN.search(small)):
            continue
        begin = 0
        for cut in [*(found.start() for found in _SENTENCE.finditer(line)), len(line)]:
            near = near or bool((spoken or says and says.start() < begin) and _NEW_ONE.match(line, begin))
            for start, end, sure in _hidden_in(line, small, begin, cut, bool(near), bool(listed), spoken > 0):
                yield at + start, at + end, sure
            near = (_SAYS_PASSWORD.search(small, begin, cut) or near and _ends_open(line[max(begin, cut - 40):cut])) and (
                line.rstrip(" *_\r")[-1:] if cut == len(line) else " ")
            begin = cut
        spoken = 4 if says else max(0, spoken - 1)  # so long `new: ...` still means the password
        if listed == _A_LIST and len(line.strip("> \t\r").split()) == 1 and not fence:
            listed = whole  # the one value that was announced
        if (says or _SAYS_LOGINS.search(small)) and announces(line, bool(level)):
            listed = level or _A_LIST  # what is told below is one, until the next heading
            inside = len(line) - len(line.lstrip(" \t")) if re.match(r"\s*(?:[-*+•]|\d+[.)])\s", line) else -1


def _ends_open(text: str) -> bool:
    """Whether a sentence stops where a value has to follow: `the good one is`."""
    last = re.search(r"([^\W\d_]+)\W*\Z", text)
    return text.rstrip(" *_\r")[-1:] == ":" or bool(last) and last[1].lower() in _LINKS


def hide(text: str, name: str = "") -> str:
    """The text as an assistant gets it: what looks like a password beside a word for one is not shown.

    ``name`` is the name of the note without its ending: all that stands in `Passwords.md` is in such a list.
    """
    places = sorted({(first, last) for first, last, _sure in _hidden_places(text, name)})
    if not places:
        return text
    # The same value can stand a second time where no word tells what it is.
    values = {value for first, last in places if len(value := text[first:last]) > 5 and not value.isdigit()}
    if values:
        places = sorted({*places, *(run for run in _runs(text, 0, len(text)) if text[run[0]:run[1]] in values)})
    shown, at = [], 0
    for first, last in places:
        if first >= at:
            shown += [text[at:first], HIDDEN]
            at = last
    return "".join([*shown, text[at:]])


def is_not_saved(text: str) -> bool:
    """Whether a new text is refused: it holds a credential, or a value that is surely a password.

    A note that is there already is only shown without that value. A new one can still be said without it.
    """
    return holds_credential(text) or any(sure for _first, _last, sure in _hidden_places(text))


def _pins(text: str):
    """``(start, end, beside)`` of the numbers after "PIN" or "door code". Further away it can be another number."""
    for pin in _PIN.finditer(text):
        beside = bool(_NOTHING_BETWEEN.fullmatch(pin[2]))
        if _UNIT.match(text, pin.end(3)) or _NUMBER_NAME.search(text, max(0, pin.start(3) - 24), pin.start(3)) or (
                not beside and _ANOTHER_CODE.search(text[max(0, pin.start() - 24):pin.end(2)].lower())):
            continue  # `the door code changes every 90 days`, `... when bus 4711 comes`, `gate code review at 1400`
        # Six digits after "PIN" are also an Indian postal code, and one to three a pin of a chip.
        if not pin[0].lower().startswith(("pin", "पिन")) or len(pin[3]) > 3 and (len(pin[3]) != 6 or re.search(
                r"(?i)atm|card|bank|upi|sim|phone|door|locker|debit", text[max(text.rfind("\n", 0, pin.start()) + 1, pin.start() - 40):pin.end()])):
            yield pin.start(3), pin.end(3), beside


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
    if _PIN_WORD.search(small) and any(beside for _start, _end, beside in _pins(text)) or _NUMBERS.search(text) and _cards(text):
        return True
    return bool(_BACK_WORD.search(small)) and bool(_CODES.search(text) or _PHRASE.search(text))
