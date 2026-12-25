# murasil · مُراسِل

**تشغيل ملفات طلبات HTTP والتحقق من الردود من التيرمنال: مجموعة طلبات في ملف واحد، متغيّرات، سلسلة قيم من رد للي بعده، وassertions — كلها في الملف وبتشتغل في الـCI.**

**Run HTTP request files from the terminal and check what came back: a whole collection in one file, variables, values captured from one response and used in the next, and assertions — all in the file, all runnable in CI.**

بيتنافس مع **Postman** و**Insomnia** (مقفولين وبفلوس للفرق)، وبيقف جنب أدوات التيرمنال اللي الناس بتستخدمها فعلًا: **curl** و**httpie** (مفتوحين ومعروفين — مفيش ادعاء إنهم مقفولين).
*Competes with Postman and Insomnia (closed source, paid per team), and sits next to the terminal tools people already rely on: curl and httpie (open source and established - no claim otherwise).*

- **إحنا أحسن في**: مجموعة طلبات كاملة في ملف نصي واحد بيدخل في git، سلسلة قيم (`# @capture token = json.token` وبعدها `Authorization: Bearer {{token}}`)، assertions جوه الملف نفسه (status/header/json/زمن)، تشغيل متوازي، ومخرجات JSON وكود خروج مناسب للـCI — من غير حساب ولا سحابة.
- **إحنا أقل في**: مفيش واجهة رسومية ولا مزامنة مجموعات، مفيش WebSocket، مفيش GraphQL schema validation، مفيش OAuth flows تفاعلية، ومفيش تشفير لمتغيّرات البيئة.
- *Better than them at: a whole collection as one text file that lives in git, chaining (`# @capture token = json.token`, then `Authorization: Bearer {{token}}`), assertions in the file itself, parallel runs, and JSON output with a CI-friendly exit code - no account, no cloud.*
- *Behind them at: no GUI or collection sync, no WebSocket, no GraphQL schema validation, no interactive OAuth flows, no encrypted environment files.*

---

## جرّبه في ٣٠ ثانية · Try it in 30 seconds

```bash
git clone https://github.com/shenoudaemad/murasil
cd murasil
python3 testserver.py 8099 &          # the demo server that ships with the repo
python3 murasil.py run demo.http
```

بايثون ٣.٨+، مفيش `requests` ولا أي مكتبة برّه الستاندرد لايبراري.
*Python 3.8+. No requests, no third-party package at all.*

## شكل الملف · The request file

```http
@base = http://127.0.0.1:8099

###
# @name login
# @capture token = json.token
# @assert status == 200
# @assert json.token exists
POST {{base}}/login
Content-Type: application/json

{"user": "shenouda"}

###
# @name use the token
# @assert status == 200
# @assert time < 500
GET {{base}}/secure
Authorization: Bearer {{token}}
```

| الحاجة · Thing | الشكل · Syntax |
| --- | --- |
| متغيّر · variable | `@base = http://...` ثم `{{base}}` |
| التقاط قيمة · capture | `# @capture token = json.token` (أو `header x-token` أو `body`) |
| تأكيد · assertion | `# @assert status == 200` · `json.items length == 3` · `header content-type contains json` · `body contains "ok"` · `time < 500` |

## الصور · Screenshots

**١. تشغيل ملف فيه ٥ طلبات: واحد بيتعمّد يفشل، والباقي بيعدّي، والقيمة اللي اتلقطت من الـlogin دخلت الطلب اللي بعده.**

![murasil run with assertions](assets/murasil-run.png)

**٢. التحقق نفسه: المقارنة مع curl، والـassertions، والسلسلة، والتوازي — بالأرقام.**

![murasil verify output](assets/murasil-verify.png)

**٣. نفس التشغيل بمخرجات JSON للـCI.**

![murasil json output](assets/murasil-json.png)

## الأرقام · The numbers

`python3 verify.py` بيشغّل سيرفر محلي جوه العملية، ويقارن. النتيجة:

| الاختبار · Test | murasil | التاني · other | النتيجة |
| --- | --- | --- | --- |
| ٩ طلبات مختلفة (GET/POST، 200/401/404، نص وJSON): نفس الـstatus ونفس بايتات الجسم | مطابق | `curl` | **٩/٩** |
| suite فيها ٩ طلبات و١٢ assertion، الإجابة الصحيحة معروفة (٦ يعدّوا و٣ يفشلوا) | ٦ ok / ٣ فشل، exit=1 | — | **بالظبط الصح** |
| قيمة اتلقطت من رد الـlogin استُخدمت في الطلب اللي بعده | الطلب نجح 200 | نفس الطلب من غير الهيدر: 401 | **السلسلة شغالة** |
| ١٠ طلبات، كل واحد بينام ١٠٠ ms على السيرفر | متوازي ٠.٢٥ ثانية | متسلسل ١.٠٥ ثانية | **أسرع ٤.٣×** |

*`verify.py` starts a local server in-process, sends every request both ways, and prints both sides. 9/9 answers identical to curl; assertions land exactly on the known-good set; the captured token is what unlocks the next request; parallel is 4.3x faster on a server that sleeps 100 ms.*

## الحدود الصادقة · Honest limits

- **مفيش واجهة رسومية ولا مزامنة مجموعات** زي Postman — الملف نص في git، وده المقصود.
- **HTTP وHTTPS بس.** مفيش WebSocket، مفيش gRPC، مفيش GraphQL schema validation.
- **مفيش OAuth تفاعلي** (فتح متصفح وموافقة)؛ التوكن تاخده بمتغيّر أو من رد سابق.
- **الـparallel مش بيسلسل القيم**: في وضع `--parallel` مفيش capture شغال بين الطلبات.
- **مفيش تشفير لمتغيّرات البيئة** — بتتمرر بـ`--env` أو في الملف، وبتتخزن زي ما هي.
- **مفيش retries ولا backoff**؛ اللي السيرفر ردّه هو اللي بيظهر.
- **مفيش diff بين ردين** (ده شغل farq).

## الرخصة · Licence

MIT.
