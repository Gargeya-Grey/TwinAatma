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
_PHRASE = re.compile(r"(?:(?:seed|mnemonic)(?:[ -]?(?:phrase|words))?|(?:recovery|backup|secret)[ -]?(?:phrase|words))[^\n:=]{0,30}(?:[:=]|is)\s*[\"']?(?:\d*[. ]*[a-z]{3,8}[ \n]+){11,}[a-z]{3,8}", re.I)

_NUMBERS = re.compile(r"\d{4}[ -]\d{4,6}[ -]|\d{14}")
_PIN_WORD = re.compile(r"pin|cv[vc]|code|暗証番号|पिन|geheimzahl|código")
_BACK_WORD = re.compile(r"recovery|backup|2fa|two-factor|rescue|wiederherst|récup|recuper|seed|mnemonic|phrase|secret")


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
            if beside:
                between = text[end:beside.start(1)]
                # A script without a word for "is" writes the value straight after the label.
                joined = between == "_" or not between and beside[1][0] == "-"  # a file name: `wifi-password-reset-on-Monday.md`
                sure = bool(between.strip(" \"'`*_")) or max(label[0]) >= "\u0370"
                other = _OTHER_NAME.match(beside[1])  # `token usage=12000/day`
                if not joined and (_is_secret_of(other[1], beside[1][other.end():]) if other else _is_secret(beside[1], sure)):
                    return True
        # The value can stand further on in the sentence: "the password for the router is ...".
        further = text[end:end + 90].split("\n", 1)[0]
        if not _DIGIT.search(further):
            continue
        for word in further.split()[:14]:
            digit, upper, lower, sign = _classes(word.strip(".,;:()\"'`"))
            if digit and upper and lower and sign and not re.search(r"://|=|\A[#@]", word) and not _is_a_name(word) and _is_secret(word, sure=False):
                return True
    return False


def _pins(text: str) -> bool:
    for pin in _PIN.finditer(text):
        # Six digits after "PIN" are also an Indian postal code, and one to three a pin of a chip.
        if not pin[0].lower().startswith("pin") or len(pin[2]) > 3 and (len(pin[2]) != 6 or re.search(
                r"(?i)atm|card|bank|upi|sim|phone|door|locker|debit", text[max(0, pin.start() - 40):pin.end()])):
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


def holds_credential(text: str) -> bool:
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
    if _PIN_WORD.search(small) and _pins(text) or _NUMBERS.search(text) and _cards(text):
        return True
    return bool(_BACK_WORD.search(small)) and bool(_CODES.search(text) or _PHRASE.search(text))
