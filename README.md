# LaunchX

LaunchX هي لوحة تحكم تأسيسية لإدارة مشاريع الويب ومصادرها ومزودي النشر من مكان واحد.

## التشغيل المحلي
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ADMIN_USER='launchx-admin'
export ADMIN_PASSWORD='ضع-قيمة قوية لا تقل عن 20 حرفًا'
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export COOKIE_SECURE=0 # للتشغيل المحلي عبر HTTP فقط
python app.py
```
افتح المنفذ 3000. مسار فحص الصحة: `/health`.

## إعداد NOCONFIG
- Runtime: Python
- Start command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120`
- أضف المتغيرات: `PORT`, `DATA_DIR`, `SECRET_KEY`, `ADMIN_USER`, `ADMIN_PASSWORD`.
- عيّن `COOKIE_SECURE=1` (أو اتركه افتراضيًا) عند النشر عبر HTTPS.
- التطبيق يرفض التشغيل إذا كانت أسرار الدخول ناقصة أو قصيرة؛ لا توجد كلمة مرور افتراضية.
- استخدم مساحة تخزين دائمة لـ `DATA_DIR` إذا كانت الاستضافة توفرها.

## ما يعمل في هذه النسخة
- لوحة دخول إدارية.
- إضافة مشروع برابط GitHub أو ملف ZIP.
- اختيار مزود استضافة من القائمة.
- حفظ بيانات المشاريع في SQLite.
- سجل نشاط لكل مشروع.
- فحص أساسي لملفات ZIP ومنع مسارات الأرشيف الخارجة عن المجلد.
- نقطة فحص صحة `/health`.

## ما لم يُفعّل بعد
هذه نسخة MVP وليست بديلًا مكتملًا لـ Render أو Vercel. لا تنفذ بعد بناء المشاريع أو نشرها فعليًا، ولا تشغّل حاويات أو أوامر يرفعها المستخدمون. كما أن تكاملات OAuth وواجهات API لكل مزود، وإدارة النطاقات وقواعد البيانات، وعزل عمليات البناء، ما زالت مراحل تطوير لاحقة. اختيار المزود في الواجهة يسجل تفضيلًا فقط ولا ينشئ خدمة استضافة لديه.

## الأمان
- استخدم كلمة مرور قوية و`SECRET_KEY` عشوائيًا طويلًا.
- لا ترفع `data/` أو `.env` إلى GitHub.
- لا تحفظ مفاتيح API داخل المستودع.
- لا تشغّل ملفات ZIP المرفوعة على خادم الويب.
