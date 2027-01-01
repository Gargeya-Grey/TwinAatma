"""Which metadata entries say "this note is private"?

People and note tools mark a note in many ways. A key about privacy keeps the note private
unless its value says that it is open, so a mark nobody foresaw errs to the safe side. A
general key such as `access` or `tags` does so only when its value holds a closed word.
`tags: [personal]` is no mark: people file ordinary notes about their own life under it.
"""
from __future__ import annotations

import re
import unicodedata


def plain(text) -> str:
    """Small letters, no accents on Latin letters, and one `_` for each run of space, `-` and `_`."""
    small = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", str(text)).strip().strip("\"'#").casefold())
    small = "".join(sign for sign in small if not 0x300 <= ord(sign) <= 0x36F and not 0x64B <= ord(sign) <= 0x652)  # `سرّي` is `سري`
    return "_".join(part for part in re.split(r"[\s\-_]+", unicodedata.normalize("NFC", small)) if part)


def _set(words: str) -> frozenset:
    return frozenset(plain(word) for word in words.split())


# A key that asks "how private?". Every value that is not open closes the note.
LEVELS = _set("""privacy memory_privacy privacy_level sensitivity sensitivity_level confidentiality confidentiality_level
    memory_policy visibility sharing privatsphäre datenschutz vertraulichkeit sichtbarkeit confidentialité visibilité privacidad
    confidencialidad visibilidad privacidade confidencialidade visibilidade riservatezza visibilità गोपनीयता दृश्यता 隐私 隱私 可见性 可見性 保密 密级 机密等级
    公開範囲 公開設定 可见范围 可見範圍 機密性 プライバシー 공개범위 공개_범위 보안등급 개인정보 الخصوصية السرية приватность конфиденциальность видимость
    ความเป็นส่วนตัว การมองเห็น การเปิดเผย ความลับ الظهور مستوى_الظهور विज़िबिलिटी""")
# A key that says "private" by itself. A clear no opens the note.
CLOSED_FLAGS = _set("""private is_private confidential is_confidential secret is_secret top_secret sensitive is_sensitive
    third_party_sensitive personal_private do_not_remember do_not_share do_not_index do_not_read dont_share no_share noshare
    no_sharing no_ai noai no_llm nollm no_memory exclude_ai exclude_llm exclude_from_ai exclude_from_llm exclude_from_memory
    ai_exclude ai_ignore ignore_ai hide_from_ai hidden_from_ai off_the_record nda private_note personal eyes_only
    vertraulich geheim privat streng_vertraulich nicht_teilen confidentiel secrete prive privee ne_pas_partager confidencial
    secreto privado privada no_compartir sigiloso riservato segreto privato निजी गोपनीय गुप्त 私密 机密 機密 秘密 绝密 非公開 社外秘 極秘
    비공개 기밀 비밀 خاص سري سرية лично личное приватно приватное секретно секрет конфиденциально ส่วนตัว ลับ""")
# The same in a form that also stands in ordinary notes: `personale: 12`, `Geheimnis: the salt`. Only a clear yes closes the note.
YES_FLAGS = _set("""persönlich persoenlich personnel personnelle perso pessoal personale شخصي شخصية व्यक्तिगत पर्सनल ส่วนบุคคล เรื่องส่วนตัว 个人 個人
    個人用 個人的 개인 개인용 개인적 geheimnis confidentielle secreta segredo segreta confidenziale privata سر خاصة प्राइवेट सीक्रेट
    приватная конфиденциальная личная личный приватный เป็นส่วนตัว เป็นความลับ ข้อมูลลับ 私人 私有 プライベート シークレット 프라이빗 시크릿 대외비""")
# A key about how delicate a note is, which can also be about a film or an allergy. Only a known closing word counts.
DEGREES = _set("""sensibilität sensibilitaet schutzbedarf sensibilité sensibilidad sensibilidade sensibilità чувствительность секретность
    الحساسية حساسية مستوى_الحساسية درجة_السرية संवेदनशीलता ความอ่อนไหว ระดับความอ่อนไหว ความละเอียดอ่อน ระดับความลับ
    敏感度 敏感性 敏感级别 敏感級別 敏感程度 機密度 機密レベル 민감도 기밀성""")
# A key that says "others may see it". A clear no closes the note. `publish: false` is only a draft.
OPEN_FLAGS = _set("""share shareable shared sharable public is_public ai ai_access allow_ai ai_allowed ai_readable ai_visible llm
    llm_access allow_llm index_for_ai teilen öffentlich partager partageable compartir compartible público sichtbar
    公开 公開 共有 공개 공유 सार्वजनिक साझा общедоступно публично สาธารณะ عام
    freigeben publique partage partagé compartido compartida pública compartilhar compartilhado compartilhada partilhar pubblico pubblica condividi
    condividere condivisione condiviso публичный публичная делиться поделиться общий_доступ عامة علني مشاركة المشاركة للمشاركة पब्लिक
    साझा_करें शेयर शेयर_करें แชร์ การแชร์ แบ่งปัน 分享 共享 是否公开 是否公開 是否分享 是否共享 공개여부 공개_여부""")
# A general key: only a closed word in its value counts.
GENERAL = _set("""access access_level classification security security_level clearance audience scope level status type kind
    category categories tag tags label labels keywords keyword group class cssclass cssclasses share_with shared_with
    zugriff zugang kategorie schlagwörter stichwörter accès catégorie étiquettes acceso clasificación categoría etiquetas
    acesso classificação タグ 分類 分类 标签 標籤 访问 태그 분류 접근 टैग श्रेणी الوصول التصنيف وسوم теги тег метки доступ категория гриф
    แท็ก หมวดหมู่ การเข้าถึง
    statut état estado estatus situação stato статус состояние الحالة حالة الوضع स्थिति स्टेटस สถานะ 状态 狀態 ステータス 状態 상태
    accesso доступ وصول صلاحية_الوصول पहुंच पहुँच एक्सेस สิทธิ์การเข้าถึง 访问权限 存取权限 存取權限 訪問權限 アクセス アクセス権 접근_권한 접근권한 액세스
    schlagworte mots-clés palabras_clave palavras-chave marcadores etichette parole_chiave ключевые_слова الوسوم علامات تاغات टैग्स ป้ายกำกับ
    关键词 關鍵詞 キーワード 키워드 الرؤية การแสดงผล 表示""")
# Words that open a note under LEVELS, and words that close it under GENERAL.
OPEN = _set("""ordinary public shared share open normal none low default standard everyone everybody all anyone world visible tutti все الجميع सभी ทุกคน 所有人 任何人 全員 모두 yes_share
    unclassified öffentlich offen geteilt keine niedrig alle publique partage ouvert aucune faible tous publico abierto
    compartido ninguna baja todos pubblico aperto सार्वजनिक खुला साझा सामान्य 公开 公開 共有 普通 无 無 低 전체공개 전체_공개 공개 공유 보통 없음
    عام عامة مفتوح مشترك публично публичный публичная открыто открытый общий общедоступно нет สาธารณะ เปิดเผย ทั่วไป""")
CLOSED = CLOSED_FLAGS - _set("personal nda secret_santa") | _set("""restricted private_only only_me me_only just_me myself owner_only owner
    internal_only need_to_know classified topsecret sensitive_data high_sensitivity eingeschränkt nur_ich nur_für_mich intern_vertraulich
    restreint moi_seul strictement_confidentiel restringido solo_yo protegido privé_e 仅自己 仅自己可见 仅限本人 自分のみ 部外秘 関係者外秘
    나만보기 나만_보기 대외비 только_я только_для_меня เฉพาะฉัน प्रतिबंधित केवल_मैं मेरे_लिए مقيد
    privata riservata segreta secreta confidenziale confidentielle restrito restrita приватный приватная личный личная конфиденциальный
    خاصة प्राइवेट เป็นส่วนตัว เรื่องส่วนตัว ไม่เผยแพร่ 私人 私有 プライベート 프라이빗""")
# Usual values of a level that close the note. `doctor` names a note with any other word.
KNOWN_LEVELS = OPEN | CLOSED | _set("""exclude excluded high higher highest medium moderate critical strict very_high max team
    family friends internal company unlisted hidden hoch mittel intern haute élevée moyenne interne alta media interno alto
    高 中 높음 중간 상 عالي عالية высокая средняя สูง ปานกลาง उच्च अधिक ज़्यादा élevé haut forte elevada elevado elevata elevato высокий
    nicht_öffentlich restreinte restringida true yes on 1""")
_CLOSING_LEVELS = KNOWN_LEVELS - OPEN
# In ordinary writing "Visibility: high" is about the weather.
_DEGREES = _set("""high higher highest medium moderate critical strict very_high max hoch mittel hohe haute élevée moyenne alta media alto
    高 中 높음 중간 عالي عالية высокая средняя สูง ปานกลาง उच्च""")
_SEEN = _set("visibility sichtbarkeit visibilité visibilidad visibilidade visibilità दृश्यता 可见性 可見性 видимость การมองเห็น")
_LONGEST_WORD = 100  # signs; no word above is as long, so a longer text is compared with none of them
_NO = _set("""false no off 0 null none ~ nein non não нет いいえ 否 아니오 아니요 لا नहीं ไม่ ninguno falsch faux falso ложь خطأ असत्य 不 しない 不可
    안_함 안함 ไม่ใช่""")


# These keys ask who sees the note. `privacy: no` opens it, and `sharing: no` closes it.
_WHO_SEES = _SEEN | {"sharing"}
_NOBODY = (_NO | _set("keine aucune ninguna nessuna nenhuma 无 無 없음")) - {"null", "~"}


_YES = _set("true yes y on 1 ja oui sí si sim да はい 是 예 네 نعم हाँ हां ใช่ wahr vrai verdadero verdadeiro vero правда истина صحيح सत्य จริง 真")


def _is_no(value) -> bool:
    return value is None or value is False or isinstance(value, str) and (not value.strip() or plain(value) in _NO)


def _opens(label, *, level: bool) -> bool:
    """Whether this value opens the note. `-public` and `public'` are words that nobody knows."""
    if label is None or isinstance(label, bool):
        return not label
    word = label.strip()
    if len(word) > 1 and word[0] == word[-1] and word[0] in "\"'":
        word = word[1:-1].strip()
    if any(edge in "-_\"'#" for edge in word[:1] + word[-1:]):
        return False
    return _is_no(word) or level and plain(word) in OPEN


def _holds_closed_word(value) -> bool:
    if not isinstance(value, str):
        return False
    for label in re.split(r"[,;、，]", value.strip().strip("[]")):
        whole = plain(label)
        if whole in CLOSED or any(plain(part) in CLOSED for part in label.replace(":", "/").split("/")):
            return True
        if " " in label.strip() and "#" in label and any(plain(part) in CLOSED for part in label.split()):
            return True
    return False


def unknown_level(entries: dict) -> str | None:
    """The `key: word` that keeps a note private only because nobody knows the word.
    Behind a flag the word can be a secret itself (`secret: hunter2`), so only the key is given."""
    for key, value in entries.items():
        if plain(key) not in LEVELS | CLOSED_FLAGS:
            continue
        for label in re.sub(r"\s#.*", "", str(value)).strip(" []").split(","):
            label = label.strip(" \"'")
            if not _is_no(label) and plain(label) not in KNOWN_LEVELS | _YES:
                return f"{key}: {label[:40]}" if plain(key) in LEVELS else str(key)
    return None


def closing_words(key) -> frozenset:
    """The known words that keep a note private under `key`, for a text that can be ordinary writing."""
    name = plain(key)
    return _CLOSING_LEVELS - _DEGREES if name in _SEEN else _CLOSING_LEVELS if name in LEVELS | DEGREES else _YES if name in CLOSED_FLAGS | YES_FLAGS else _NO if name in OPEN_FLAGS else (
        CLOSED if name in GENERAL else frozenset())


def is_one_of(label: str, words: frozenset) -> bool:
    return len(label) <= _LONGEST_WORD and plain(label) in words


def closes(key, labels: list) -> bool:
    """Whether the entry `key: labels` keeps a note private. A label is a text, a bool or None; anything else closes."""
    name = plain(key)
    odd = any(label is not None and not isinstance(label, (str, bool)) for label in labels)
    if name in LEVELS:
        if name in _WHO_SEES and any(label is False or isinstance(label, str) and plain(label) in _NOBODY for label in labels):
            return True
        return odd or any(not _opens(label, level=True) and not (name == "sharing" and (label is True or plain(label) in _YES)) for label in labels)
    if name in CLOSED_FLAGS:
        return odd or any(not _opens(label, level=False) for label in labels)
    if name in YES_FLAGS:
        return odd or any(label is True or isinstance(label, str) and plain(label) in _YES | CLOSED for label in labels)
    if name in DEGREES:
        return odd or any(isinstance(label, str) and plain(label) in _CLOSING_LEVELS for label in labels)
    if name in OPEN_FLAGS:
        return any(isinstance(label, (str, bool)) and (label is False or bool(str(label).strip()) and _is_no(label)
                                                     or _holds_closed_word(label)) for label in labels)
    return name in GENERAL and any(_holds_closed_word(label) for label in labels)
