import os, sqlite3, secrets, hmac, uuid, zipfile, json, base64, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime, timezone
from flask import Flask, request, redirect, session, flash, render_template_string, abort
from werkzeug.utils import secure_filename
from cryptography.fernet import Fernet, InvalidToken

BASE=Path(__file__).resolve().parent
DATA=Path(os.getenv("DATA_DIR","data")).resolve()
UPLOADS=DATA/"uploads"
DATA.mkdir(parents=True,exist_ok=True); UPLOADS.mkdir(parents=True,exist_ok=True)
DB=DATA/"launchx.sqlite3"
app=Flask(__name__)
SECRET_KEY=os.getenv("SECRET_KEY","")
ADMIN_USER=os.getenv("ADMIN_USER","")
ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD","")
if len(SECRET_KEY)<40 or len(ADMIN_USER)<4 or len(ADMIN_PASSWORD)<20:
    raise RuntimeError("Set SECRET_KEY (40+ chars), ADMIN_USER (4+ chars), and ADMIN_PASSWORD (20+ chars) in the hosting environment.")
app.secret_key=SECRET_KEY
app.config.update(
    MAX_CONTENT_LENGTH=100*1024*1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE","1")=="1",
    PERMANENT_SESSION_LIFETIME=3600,
)
PROVIDERS=["Render","Vercel","Netlify","Cloudflare Pages","GitHub Pages","Railway","Custom"]
CREDENTIAL_FIELDS={
 "Render":[("api_key","Render API Key")],
 "Vercel":[("token","Vercel Access Token")],
 "Netlify":[("token","Netlify Personal Access Token")],
 "Cloudflare Pages":[("api_token","Cloudflare API Token"),("account_id","Cloudflare Account ID")],
 "GitHub Pages":[("token","GitHub Personal Access Token")],
 "Railway":[("token","Railway API Token")],
}
def vault():
    # Derive a domain-separated encryption key; never store provider secrets in plaintext.
    raw=hmac.new(SECRET_KEY.encode(),b"LaunchX provider credential vault v1",__import__("hashlib").sha256).digest()
    return Fernet(base64.urlsafe_b64encode(raw))
def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def conn():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init_db():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,source_type TEXT NOT NULL,source TEXT NOT NULL,provider TEXT NOT NULL,status TEXT NOT NULL,notes TEXT,created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id TEXT NOT NULL,message TEXT NOT NULL,created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS provider_credentials(provider TEXT PRIMARY KEY,encrypted_payload BLOB NOT NULL,updated_at TEXT NOT NULL)""")
init_db()
def log(pid,msg):
    with conn() as c: c.execute("INSERT INTO activity(project_id,message,created_at) VALUES(?,?,?)",(pid,msg,now()))
def auth():
    if session.get("user") != ADMIN_USER: return redirect("/login")
    return None
STYLE="""<style>
*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#edf2ff;font:15px Arial,sans-serif}a{color:#9fc3ff;text-decoration:none}.top{padding:18px 5%;background:#121c33;border-bottom:1px solid #293958;display:flex;justify-content:space-between;align-items:center}.logo{font-size:25px;font-weight:800;color:#80aaff}.wrap{max-width:1100px;margin:28px auto;padding:0 16px}.hero,.card{background:#141f37;border:1px solid #2b3b5e;border-radius:16px;padding:20px;margin:14px 0}.hero{background:linear-gradient(120deg,#1b3158,#121b30)}h1{margin-top:0}p{color:#bdc9df;line-height:1.7}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.btn{display:inline-block;border:0;border-radius:9px;padding:11px 16px;background:#3979ee;color:white;font-weight:bold;cursor:pointer}.secondary{background:#2b3b59}.danger{background:#a43d52}input,select,textarea{width:100%;padding:12px;margin:7px 0 15px;background:#0b1427;color:white;border:1px solid #35496e;border-radius:8px}label{color:#dbe5f8}table{width:100%;border-collapse:collapse}td,th{text-align:right;padding:12px;border-bottom:1px solid #2c3b59}.badge{background:#293f66;padding:5px 9px;border-radius:30px}.flash{background:#604523;padding:12px;border-radius:9px;margin:10px 0}.muted{color:#91a4c5;font-size:13px}code{direction:ltr;display:inline-block}
</style>"""
SHELL="""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LaunchX</title>"""+STYLE+"""<header class="top"><div class="logo">⚡ LaunchX</div><div>{% if user %}<a href="/settings">إعدادات الربط</a> · {{user}} · <a href="/logout">تسجيل الخروج</a>{% endif %}</div></header><main class="wrap">{% with ms=get_flashed_messages() %}{% for m in ms %}<div class="flash">{{m}}</div>{% endfor %}{% endwith %}{{body|safe}}</main></html>"""
def page(body,**ctx): return render_template_string(SHELL,body=body,user=session.get("user"),**ctx)
LOGIN="""<div class="card" style="max-width:430px;margin:55px auto"><h1>تسجيل الدخول</h1><form method="post"><label>اسم المستخدم</label><input name="username" required autocomplete="username"><label>كلمة المرور</label><input name="password" type="password" required autocomplete="current-password"><button class="btn">دخول</button></form><p class="muted">اضبط ADMIN_USER وADMIN_PASSWORD وSECRET_KEY قبل النشر.</p></div>"""
HOME="""<section class="hero"><h1>كل مشاريعك في لوحة واحدة</h1><p>LaunchX مركز لإدارة مصادر المشاريع ومزودي النشر. أضف مستودع GitHub أو ارفع أرشيف ZIP، تابع الحالة وسجل النشاط، وجهّز المشروع للربط بمزود الاستضافة.</p><a class="btn" href="/projects/new">＋ مشروع جديد</a></section>
<div class="grid"><div class="card"><h2>{{total}}</h2><div class="muted">المشاريع المسجلة</div></div><div class="card"><h2>ZIP · GitHub</h2><div class="muted">مصادر المشاريع</div></div><div class="card"><h2>{{providers|length}}</h2><div class="muted">مزودو النشر ضمن القائمة</div></div></div>
<div class="card"><h2>مشاريعك</h2>{% if projects %}<table><tr><th>الاسم</th><th>المصدر</th><th>المزود</th><th>الحالة</th><th></th></tr>{% for p in projects %}<tr><td>{{p.name}}</td><td>{{p.source_type}}</td><td>{{p.provider}}</td><td><span class="badge">{{p.status}}</span></td><td><a href="/projects/{{p.id}}">فتح</a></td></tr>{% endfor %}</table>{% else %}<p>لا توجد مشاريع بعد.</p>{% endif %}</div>
<div class="card"><h2>مزودو النشر</h2><div class="grid">{% for p in providers %}<div>◈ {{p}}</div>{% endfor %}</div><p class="muted">القائمة لا تعني أن التكامل أو النشر التلقائي مفعّل؛ كل مزود يحتاج إعداد API وصلاحياته.</p></div>"""
NEW="""<div class="card"><h1>إضافة مشروع</h1><form method="post" enctype="multipart/form-data"><label>اسم المشروع</label><input name="name" maxlength="70" required><label>نوع المصدر</label><select name="kind"><option value="github">GitHub</option><option value="zip">ملف ZIP</option></select><label>رابط المستودع</label><input name="repo" placeholder="https://github.com/owner/repository"><label>ملف ZIP</label><input type="file" name="archive" accept=".zip"><label>مزود الاستضافة</label><select name="provider">{% for p in providers %}<option>{{p}}</option>{% endfor %}</select><label>ملاحظات أو أمر البناء</label><textarea name="notes" rows="3" placeholder="مثال: npm run build"></textarea><button class="btn">حفظ المشروع</button> <a class="btn secondary" href="/">رجوع</a></form></div>"""
DETAIL="""<div class="card"><h1>{{p.name}}</h1><p>المصدر: {{p.source}} · المزود: {{p.provider}}</p><p>الحالة: <span class="badge">{{p.status}}</span></p><p>{{p.notes or "لا توجد ملاحظات."}}</p><h3>سجل النشاط</h3>{% for e in events %}<p class="muted">{{e.created_at}} — {{e.message}}</p>{% else %}<p>لا يوجد نشاط بعد.</p>{% endfor %}<form method="post" action="/projects/{{p.id}}/activity"><label>إضافة ملاحظة</label><input name="message" required><button class="btn">حفظ</button></form><form method="post" action="/projects/{{p.id}}/delete" onsubmit="return confirm('حذف المشروع من لوحة LaunchX؟')"><button class="btn danger">حذف المشروع من اللوحة</button></form><p class="muted">لا يؤدي ذلك إلى حذف المستودع الأصلي أو موارد مزود الاستضافة.</p><a href="/">العودة للوحة</a></div>"""

SETTINGS="""<section class="hero"><h1>إعدادات ربط منصات النشر</h1><p>أدخل مفاتيح حساباتك هنا مباشرة. تُشفّر قبل تخزينها ولا نعرض قيمها مرة أخرى. اترك الحقل فارغًا عند التعديل إذا لم تكن تريد استبدال المفتاح؟ استخدم زر الحفظ بعد إدخال جميع الحقول المطلوبة.</p></section>
<div class="grid">{% for item in items %}<div class="card"><h2>{{item.name}}</h2><p>{% if item.connected %}<span class="badge">تم حفظ بيانات الربط</span>{% else %}<span class="badge">غير مربوط</span>{% endif %}</p><form method="post" action="/settings">
<input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="provider" value="{{item.name}}">
{% for key,label in item.fields %}<label>{{label}}</label><input name="{{key}}" type="password" autocomplete="new-password" placeholder="{% if item.connected %}اتركه فارغًا للاحتفاظ بالقيمة الحالية{% else %}أدخل {{label}}{% endif %}" {% if not item.connected %}required{% endif %}>{% endfor %}
<button class="btn">حفظ بيانات الربط</button> <button class="btn secondary" formaction="/settings/test" formmethod="post">اختبار الاتصال</button></form>
{% if item.connected %}<form method="post" action="/settings"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="provider" value="{{item.name}}"><input type="hidden" name="action" value="remove"><button class="btn danger">إزالة الربط</button></form>{% endif %}
</div>{% endfor %}</div>
<div class="card"><h3>مهم قبل النشر</h3><p>هذه الصفحة تحفظ المفاتيح بأمان. اختبار الصلاحيات وتنفيذ عمليات البناء والنشر لكل مزود مرحلة منفصلة؛ لن نعرض المشروع على أنه منشور إلا بعد تأكيد المزود وإرجاع رابط صالح.</p><a class="btn secondary" href="/">العودة للوحة</a></div>"""
@app.route("/settings",methods=["GET","POST"])
def settings():
    if not session.get("user"): return redirect("/login")
    if "csrf" not in session: session["csrf"]=secrets.token_urlsafe(32)
    if request.method=="POST":
        supplied=request.form.get("csrf","")
        if not hmac.compare_digest(supplied,session["csrf"]): abort(400)
        provider=request.form.get("provider","")
        if provider not in CREDENTIAL_FIELDS: abort(400)
        with conn() as c:
            old=c.execute("SELECT encrypted_payload FROM provider_credentials WHERE provider=?",(provider,)).fetchone()
            if request.form.get("action")=="remove":
                c.execute("DELETE FROM provider_credentials WHERE provider=?",(provider,))
                flash("تمت إزالة بيانات ربط "+provider+".")
                return redirect("/settings")
            current={}
            if old:
                try: current=json.loads(vault().decrypt(old["encrypted_payload"]).decode())
                except (InvalidToken,ValueError,TypeError): 
                    flash("تعذر فك بيانات الربط الحالية. لم يتم تعديلها.")
                    return redirect("/settings")
            updated={}
            for key,label in CREDENTIAL_FIELDS[provider]:
                value=request.form.get(key,"").strip()
                if value: updated[key]=value
                elif key in current: updated[key]=current[key]
                else:
                    flash("أكمل جميع الحقول المطلوبة لمنصة "+provider+".")
                    return redirect("/settings")
            encrypted=vault().encrypt(json.dumps(updated,separators=(",",":")).encode())
            c.execute("INSERT INTO provider_credentials(provider,encrypted_payload,updated_at) VALUES(?,?,?) ON CONFLICT(provider) DO UPDATE SET encrypted_payload=excluded.encrypted_payload,updated_at=excluded.updated_at",(provider,encrypted,now()))
        flash("تم حفظ بيانات ربط "+provider+" مشفّرة.")
        return redirect("/settings")
    with conn() as c:
        saved={r["provider"] for r in c.execute("SELECT provider FROM provider_credentials").fetchall()}
    items=[{"name":p,"fields":CREDENTIAL_FIELDS[p],"connected":p in saved} for p in CREDENTIAL_FIELDS]
    return page(SETTINGS,items=items,csrf=session["csrf"])


@app.post("/settings/test")
def test_provider():
    if not session.get("user"): return redirect("/login")
    if not hmac.compare_digest(request.form.get("csrf",""),session.get("csrf","")): abort(400)
    provider=request.form.get("provider","")
    if provider not in CREDENTIAL_FIELDS: abort(400)
    with conn() as c:
        row=c.execute("SELECT encrypted_payload FROM provider_credentials WHERE provider=?",(provider,)).fetchone()
    if not row:
        flash("احفظ بيانات "+provider+" أولًا قبل اختبار الاتصال.")
        return redirect("/settings")
    try:
        data=json.loads(vault().decrypt(row["encrypted_payload"]).decode())
        token=data.get("api_key") or data.get("api_token") or data.get("token")
        if provider=="Render":
            url="https://api.render.com/v1/services?limit=1"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
        elif provider=="Vercel":
            url="https://api.vercel.com/v2/user"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
        elif provider=="Netlify":
            url="https://api.netlify.com/api/v1/user"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"User-Agent":"LaunchX"})
        elif provider=="Cloudflare Pages":
            url="https://api.cloudflare.com/client/v4/user/tokens/verify"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+data["api_token"]})
        elif provider=="GitHub Pages":
            url="https://api.github.com/user"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
        elif provider=="Railway":
            url="https://backboard.railway.com/graphql/v2"
            payload=json.dumps({"query":"query { me { id } }"}).encode()
            req=urllib.request.Request(url,data=payload,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        else:
            flash("اختبار الاتصال غير متاح لهذا المزود.")
            return redirect("/settings")
        with urllib.request.urlopen(req,timeout=15) as response:
            body=response.read(12000).decode("utf-8","replace")
            parsed=json.loads(body) if body else {}
            if provider=="Cloudflare Pages":
                ok=response.status==200 and parsed.get("success") and parsed.get("result",{}).get("status")=="active"
            elif provider=="Railway":
                ok=response.status==200 and not parsed.get("errors") and bool(parsed.get("data"))
            else:
                ok=response.status==200
        if ok: flash("نجح اختبار الاتصال مع "+provider+". المفتاح صالح للوصول إلى واجهة الحساب.")
        else: flash("وصلنا إلى "+provider+" لكن لم يتم تأكيد صلاحية المفتاح. راجع الصلاحيات.")
    except urllib.error.HTTPError as e:
        flash("فشل اختبار "+provider+" (HTTP "+str(e.code)+"). تحقق من المفتاح وصلاحياته.")
    except Exception:
        flash("تعذر الاتصال بـ "+provider+". قد تكون الخدمة غير متاحة مؤقتًا أو بيانات الربط غير صحيحة.")
    return redirect("/settings")
\n@app.get("/health")
def health(): return {"status":"ok","service":"LaunchX"}
@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=request.form.get("username",""); pw=request.form.get("password","")
        if hmac.compare_digest(u,ADMIN_USER) and hmac.compare_digest(pw,ADMIN_PASSWORD):
            session.clear(); session["user"]=ADMIN_USER; return redirect("/")
        flash("بيانات الدخول غير صحيحة.")
    return page(LOGIN)
@app.get("/logout")
def logout(): session.clear(); return redirect("/login")
@app.get("/")
def home():
    if not session.get("user"): return redirect("/login")
    with conn() as c: rows=c.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    return page(HOME,projects=rows,total=len(rows),providers=PROVIDERS)
@app.route("/projects/new",methods=["GET","POST"])
def new_project():
    if not session.get("user"): return redirect("/login")
    if request.method=="POST":
        name=request.form.get("name","").strip(); kind=request.form.get("kind","github"); repo=request.form.get("repo","").strip()
        provider=request.form.get("provider","Render"); notes=request.form.get("notes","").strip()
        if not name: flash("اسم المشروع مطلوب."); return redirect("/projects/new")
        pid=uuid.uuid4().hex[:12]; source=repo
        if kind=="github":
            if not repo.startswith("https://github.com/") or len(repo.split("/"))<5:
                flash("أدخل رابط مستودع GitHub صالحًا."); return redirect("/projects/new")
            source_type="GitHub"
        else:
            f=request.files.get("archive")
            if not f or not f.filename.lower().endswith(".zip"):
                flash("اختر ملف ZIP صالحًا."); return redirect("/projects/new")
            filename=pid+"-"+secure_filename(f.filename); dest=UPLOADS/filename; f.save(dest)
            try:
                with zipfile.ZipFile(dest) as z:
                    infos=z.infolist()
                    if len(infos)>5000 or sum(x.file_size for x in infos)>500*1024*1024: raise ValueError()
                    if any(Path(x.filename).is_absolute() or ".." in Path(x.filename).parts for x in infos): raise ValueError()
                    if z.testzip() is not None: raise ValueError()
            except Exception:
                dest.unlink(missing_ok=True); flash("ملف ZIP تالف أو غير آمن."); return redirect("/projects/new")
            source_type="ZIP"; source="uploads/"+filename
        with conn() as c: c.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?)",(pid,name,source_type,source,provider,"مسجل",notes,now()))
        log(pid,"تم تسجيل المشروع. لم يبدأ البناء أو النشر التلقائي.")
        flash("تم حفظ المشروع بنجاح."); return redirect("/projects/"+pid)
    return page(NEW,providers=PROVIDERS)
@app.get("/projects/<pid>")
def project(pid):
    if not session.get("user"): return redirect("/login")
    with conn() as c:
        p=c.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
        events=c.execute("SELECT * FROM activity WHERE project_id=? ORDER BY id DESC",(pid,)).fetchall()
    if not p: abort(404)
    return page(DETAIL,p=p,events=events)
@app.post("/projects/<pid>/activity")
def add_activity(pid):
    if not session.get("user"): return redirect("/login")
    with conn() as c: exists=c.execute("SELECT 1 FROM projects WHERE id=?",(pid,)).fetchone()
    if not exists: abort(404)
    msg=request.form.get("message","").strip()
    if msg: log(pid,msg[:500])
    return redirect("/projects/"+pid)
@app.post("/projects/<pid>/delete")
def delete_project(pid):
    if not session.get("user"): return redirect("/login")
    with conn() as c:
        row=c.execute("SELECT source FROM projects WHERE id=?",(pid,)).fetchone()
        c.execute("DELETE FROM activity WHERE project_id=?",(pid,)); c.execute("DELETE FROM projects WHERE id=?",(pid,))
    if row and row["source"].startswith("uploads/"):
        (UPLOADS/Path(row["source"]).name).unlink(missing_ok=True)
    flash("تم حذف سجل المشروع وملف ZIP المرفوع."); return redirect("/")
if __name__=="__main__": app.run(host="0.0.0.0",port=int(os.getenv("PORT","3000")))
