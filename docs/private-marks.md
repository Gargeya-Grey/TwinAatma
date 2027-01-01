# Private marks in twelve languages

A note stays private when one of these lines stands in its metadata, the lines between two `---` at the top of the file.
An AI model that had not seen the program wrote how people mark a note in each language, and each line here is checked
(`tests/test_privacy_marks.py`). Count on no other. When you miss a word, use the English mark, which works in every note.

Large and small letters and accents make no difference. A plain no opens a note again (`privat: nein`).

The tag `personal` is no mark, because people file ordinary notes about their life under it. The usual tag for that in German (`privat`),
Russian (`личное`), Hindi (`निजी`), Thai (`ส่วนตัว`), Chinese (`私密`) and Japanese (`プライベート`) is the word for private, so there it keeps the note back.

## German

- `private: true`: `privat: true`, `privat: ja`, `privat: wahr`
- `confidential: true`: `vertraulich: true`, `vertraulich: ja`, `vertraulich: wahr`
- `secret: yes`: `geheim: ja`, `geheim: true`, `Geheimnis: ja`
- `personal: true`: `persönlich: true`, `persönlich: ja`, `persoenlich: true`
- `visibility: private`: `sichtbarkeit: privat`, `sichtbarkeit: nicht öffentlich`
- `sensitivity: high`: `sensibilität: hoch`, `vertraulichkeit: hoch`, `Schutzbedarf: hoch`
- `access: private`: `zugriff: privat`, `zugang: privat`, `Zugriff: eingeschränkt`
- `status: private`: `status: privat`, `status: vertraulich`
- `tags: [private]`: `tags: [privat]`, `schlagwörter: [privat]`, `schlagworte: [privat]`
- `public: false`: `öffentlich: false`, `öffentlich: nein`
- `share: no`: `teilen: nein`, `teilen: false`, `freigeben: nein`

## French

- `private: true`: `privé: true`, `privé: oui`, `privée: oui`, `privé: vrai`
- `confidential: true`: `confidentiel: true`, `confidentiel: oui`, `confidentielle: oui`, `confidentiel: vrai`
- `secret: yes`: `secret: oui`, `secret: true`, `secrète: oui`
- `personal: true`: `personnel: true`, `personnel: oui`, `personnelle: oui`, `perso: oui`
- `visibility: private`: `visibilité: privé`, `visibilité: privée`, `visibilité: restreinte`
- `sensitivity: high`: `sensibilité: élevée`, `sensibilité: haute`, `sensibilité: forte`, `confidentialité: élevée`
- `access: private`: `accès: privé`, `accès: restreint`
- `status: private`: `statut: privé`, `statut: privée`, `état: privé`
- `tags: [private]`: `tags: [privé]`, `étiquettes: [privé]`, `mots-clés: [privé]`, `tags: [privée]`
- `public: false`: `public: false`, `public: non`, `publique: non`, `public: faux`
- `share: no`: `partager: non`, `partage: non`, `partager: false`, `partageable: non`

## Spanish

- `private: true`: `privado: true`, `privado: sí`, `privada: true`, `privada: sí`
- `confidential: true`: `confidencial: true`, `confidencial: sí`, `confidencial: verdadero`
- `secret: yes`: `secreto: sí`, `secreto: true`, `secreta: sí`
- `personal: true`: `personal: true`, `personal: sí`, `personal: verdadero`
- `visibility: private`: `visibilidad: privada`, `visibilidad: privado`, `visibilidad: restringida`
- `sensitivity: high`: `sensibilidad: alta`, `confidencialidad: alta`, `sensibilidad: alto`
- `access: private`: `acceso: privado`, `acceso: restringido`
- `status: private`: `estado: privado`, `estado: privada`, `estatus: privado`
- `tags: [private]`: `etiquetas: [privado]`, `tags: [privado]`, `etiquetas: [privada]`
- `public: false`: `público: false`, `público: no`, `pública: no`, `publico: false`
- `share: no`: `compartir: no`, `compartir: false`, `compartido: no`

## Portuguese

- `private: true`: `privado: true`, `privado: sim`, `privada: sim`
- `confidential: true`: `confidencial: true`, `confidencial: sim`, `confidencial: verdadeiro`
- `secret: yes`: `secreto: sim`, `segredo: sim`, `secreta: sim`, `secreto: true`
- `personal: true`: `pessoal: true`, `pessoal: sim`, `pessoal: verdadeiro`
- `visibility: private`: `visibilidade: privada`, `visibilidade: privado`, `visibilidade: restrita`
- `sensitivity: high`: `sensibilidade: alta`, `confidencialidade: alta`, `sensibilidade: elevada`
- `access: private`: `acesso: privado`, `acesso: restrito`
- `status: private`: `status: privado`, `estado: privado`, `situação: privado`
- `tags: [private]`: `tags: [privado]`, `etiquetas: [privado]`, `tags: [privada]`, `marcadores: [privado]`
- `public: false`: `público: false`, `público: não`, `pública: não`, `publico: false`
- `share: no`: `compartilhar: não`, `partilhar: não`, `compartilhar: false`

## Italian

- `private: true`: `privato: true`, `privato: sì`, `privata: sì`, `privato: vero`
- `confidential: true`: `riservato: true`, `riservato: sì`, `confidenziale: sì`, `confidenziale: true`
- `secret: yes`: `segreto: sì`, `segreto: true`, `segreta: sì`
- `personal: true`: `personale: true`, `personale: sì`, `personale: vero`
- `visibility: private`: `visibilità: privata`, `visibilità: privato`, `visibilità: riservata`
- `sensitivity: high`: `sensibilità: alta`, `riservatezza: alta`, `sensibilità: elevata`
- `access: private`: `accesso: privato`, `accesso: riservato`
- `status: private`: `stato: privato`, `stato: privata`, `stato: riservato`
- `tags: [private]`: `tag: [privato]`, `tags: [privato]`, `etichette: [privato]`, `tag: [privata]`
- `public: false`: `pubblico: false`, `pubblico: no`, `pubblica: no`, `pubblico: falso`
- `share: no`: `condividere: no`, `condividi: no`, `condivisione: no`, `condividere: false`

## Russian

- `private: true`: `приватно: true`, `приватно: да`, `личное: да`, `приватная: да`
- `confidential: true`: `конфиденциально: true`, `конфиденциально: да`, `конфиденциальная: да`
- `secret: yes`: `секретно: да`, `секрет: да`, `секретно: true`
- `personal: true`: `личное: true`, `личное: да`, `личная: да`
- `visibility: private`: `видимость: приватная`, `видимость: приватно`, `видимость: личное`, `видимость: только я`
- `sensitivity: high`: `конфиденциальность: высокая`, `чувствительность: высокая`, `секретность: высокая`
- `access: private`: `доступ: приватный`, `доступ: личный`
- `status: private`: `статус: приватный`, `статус: личное`, `статус: приватно`
- `tags: [private]`: `теги: [личное]`, `теги: [приватное]`, `теги: [приватно]`, `метки: [личное]`
- `public: false`: `публично: false`, `публично: нет`, `публичная: нет`, `публичный: нет`
- `share: no`: `делиться: нет`, `поделиться: нет`, `общий доступ: нет`, `делиться: false`

## Arabic

- `private: true`: `خاص: true`, `خاص: نعم`, `خاصة: نعم`, `خاص: صحيح`
- `confidential: true`: `سري: true`, `سري: نعم`, `سرية: نعم`, `سرّي: نعم`
- `secret: yes`: `سر: نعم`, `سري: نعم`, `سرّي: نعم`, `سري: true`
- `personal: true`: `شخصي: true`, `شخصي: نعم`, `شخصية: نعم`, `شخصي: صحيح`
- `visibility: private`: `الظهور: خاص`, `الرؤية: خاص`, `الرؤية: خاصة`, `مستوى الظهور: خاص`
- `sensitivity: high`: `الحساسية: عالية`, `حساسية: عالية`, `مستوى الحساسية: عالي`, `درجة السرية: عالية`
- `access: private`: `الوصول: خاص`, `وصول: خاص`, `صلاحية الوصول: خاص`, `الوصول: مقيد`
- `status: private`: `الحالة: خاص`, `الحالة: خاصة`, `حالة: خاص`, `الوضع: خاص`
- `tags: [private]`: `الوسوم: [خاص]`, `وسوم: [خاص]`, `علامات: [خاص]`, `تاغات: [خاص]`
- `public: false`: `عام: false`, `عام: لا`, `عامة: لا`, `علني: لا`
- `share: no`: `مشاركة: لا`, `المشاركة: لا`, `مشاركة: false`, `للمشاركة: لا`

## Hindi

- `private: true`: `निजी: true`, `निजी: हाँ`, `निजी: हां`, `प्राइवेट: हाँ`
- `confidential: true`: `गोपनीय: true`, `गोपनीय: हाँ`, `गोपनीय: हां`, `गोपनीय: सत्य`
- `secret: yes`: `गुप्त: हाँ`, `गुप्त: हां`, `गुप्त: true`, `सीक्रेट: हाँ`
- `personal: true`: `व्यक्तिगत: true`, `व्यक्तिगत: हाँ`, `निजी: हाँ`, `पर्सनल: हाँ`
- `visibility: private`: `दृश्यता: निजी`, `दृश्यता: प्राइवेट`, `विज़िबिलिटी: निजी`, `दृश्यता: गोपनीय`
- `sensitivity: high`: `संवेदनशीलता: उच्च`, `संवेदनशीलता: अधिक`, `संवेदनशीलता: ज़्यादा`, `गोपनीयता: उच्च`
- `access: private`: `पहुंच: निजी`, `पहुँच: निजी`, `एक्सेस: निजी`, `एक्सेस: प्राइवेट`
- `status: private`: `स्थिति: निजी`, `स्टेटस: निजी`, `स्टेटस: प्राइवेट`, `स्थिति: गोपनीय`
- `tags: [private]`: `टैग: [निजी]`, `टैग्स: [निजी]`, `टैग: [प्राइवेट]`
- `public: false`: `सार्वजनिक: false`, `सार्वजनिक: नहीं`, `पब्लिक: नहीं`, `सार्वजनिक: असत्य`
- `share: no`: `साझा करें: नहीं`, `साझा: नहीं`, `शेयर: नहीं`, `शेयर करें: नहीं`

## Thai

- `private: true`: `ส่วนตัว: true`, `ส่วนตัว: ใช่`, `เป็นส่วนตัว: ใช่`, `ส่วนตัว: จริง`
- `confidential: true`: `ความลับ: true`, `เป็นความลับ: ใช่`, `ข้อมูลลับ: ใช่`, `ลับ: true`
- `secret: yes`: `ลับ: ใช่`, `ความลับ: ใช่`, `เป็นความลับ: ใช่`, `ลับ: true`
- `personal: true`: `ส่วนตัว: true`, `ส่วนตัว: ใช่`, `ส่วนบุคคล: ใช่`, `เรื่องส่วนตัว: ใช่`
- `visibility: private`: `การมองเห็น: ส่วนตัว`, `การมองเห็น: เฉพาะฉัน`, `การแสดงผล: ส่วนตัว`, `การเปิดเผย: ส่วนตัว`
- `sensitivity: high`: `ความอ่อนไหว: สูง`, `ระดับความลับ: สูง`, `ความละเอียดอ่อน: สูง`, `ระดับความอ่อนไหว: สูง`
- `access: private`: `การเข้าถึง: ส่วนตัว`, `การเข้าถึง: เฉพาะฉัน`, `สิทธิ์การเข้าถึง: ส่วนตัว`
- `status: private`: `สถานะ: ส่วนตัว`, `สถานะ: เป็นส่วนตัว`, `สถานะ: ลับ`, `สถานะ: ไม่เผยแพร่`
- `tags: [private]`: `แท็ก: [ส่วนตัว]`, `แท็ก: [เรื่องส่วนตัว]`, `ป้ายกำกับ: [ส่วนตัว]`, `แท็ก: [ลับ]`
- `public: false`: `สาธารณะ: false`, `สาธารณะ: ไม่`, `สาธารณะ: ไม่ใช่`
- `share: no`: `แชร์: ไม่`, `แชร์: false`, `แบ่งปัน: ไม่`, `การแชร์: ไม่`

## Chinese

- `private: true`: `私密: true`, `私密: 是`, `私人: 是`, `隐私: 是`
- `confidential: true`: `机密: true`, `机密: 是`, `保密: 是`, `機密: 是`
- `secret: yes`: `秘密: 是`, `保密: 是`, `机密: 是`, `秘密: true`
- `personal: true`: `个人: true`, `个人: 是`, `私人: 是`, `個人: 是`
- `visibility: private`: `可见性: 私密`, `可见性: 私有`, `可见范围: 仅自己可见`, `可見性: 私人`
- `sensitivity: high`: `敏感度: 高`, `敏感性: 高`, `敏感级别: 高`, `敏感程度: 高`
- `access: private`: `访问权限: 私密`, `访问: 私有`, `访问权限: 私有`, `存取權限: 私人`
- `status: private`: `状态: 私密`, `状态: 私有`, `狀態: 私密`, `狀態: 私人`
- `tags: [private]`: `标签: [私密]`, `标签: [私人]`, `標籤: [私密]`, `標籤: [私人]`
- `public: false`: `公开: false`, `公开: 否`, `公開: 否`, `是否公开: 否`
- `share: no`: `分享: 否`, `共享: 否`, `分享: false`, `是否分享: 否`

## Japanese

- `private: true`: `非公開: true`, `プライベート: true`, `非公開: はい`, `プライベート: はい`
- `confidential: true`: `機密: true`, `機密: はい`, `社外秘: true`, `極秘: true`
- `secret: yes`: `秘密: はい`, `秘密: true`, `シークレット: はい`, `極秘: はい`
- `personal: true`: `個人用: true`, `個人: true`, `個人用: はい`, `個人的: はい`
- `visibility: private`: `公開範囲: 非公開`, `公開設定: 非公開`, `公開範囲: 自分のみ`, `表示: 非公開`
- `sensitivity: high`: `機密度: 高`, `機密性: 高`, `機密レベル: 高`
- `access: private`: `アクセス: 非公開`, `アクセス権: 非公開`, `アクセス: プライベート`, `アクセス: 自分のみ`
- `status: private`: `ステータス: 非公開`, `状態: 非公開`, `ステータス: プライベート`, `状態: プライベート`
- `tags: [private]`: `タグ: [非公開]`, `タグ: [プライベート]`, `タグ: [秘密]`
- `public: false`: `公開: false`, `公開: いいえ`, `公開: しない`, `公開: 不可`
- `share: no`: `共有: しない`, `共有: いいえ`, `共有: 不可`, `共有: false`

## Korean

- `private: true`: `비공개: true`, `비공개: 예`, `개인: true`, `프라이빗: true`
- `confidential: true`: `기밀: true`, `기밀: 예`, `대외비: true`, `대외비: 예`
- `secret: yes`: `비밀: 예`, `비밀: true`, `비밀: 네`, `시크릿: 예`
- `personal: true`: `개인: true`, `개인: 예`, `개인용: 예`, `개인적: 예`
- `visibility: private`: `공개범위: 비공개`, `공개 범위: 비공개`, `공개 여부: 비공개`, `공개 범위: 나만 보기`
- `sensitivity: high`: `민감도: 높음`, `민감도: 상`, `보안등급: 높음`, `기밀성: 높음`
- `access: private`: `접근: 비공개`, `접근 권한: 비공개`, `접근권한: 비공개`, `액세스: 비공개`
- `status: private`: `상태: 비공개`, `상태: 프라이빗`, `상태: 나만 보기`
- `tags: [private]`: `태그: [비공개]`, `태그: [비밀]`, `태그: [프라이빗]`
- `public: false`: `공개: false`, `공개: 아니오`, `공개: 아니요`, `공개 여부: 아니오`
- `share: no`: `공유: 아니오`, `공유: 안 함`, `공유: 아니요`, `공유: false`
