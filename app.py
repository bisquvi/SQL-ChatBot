import os
import uuid
from flask import Flask, request, jsonify, render_template, session, redirect, url_for
from dotenv import load_dotenv
from db_manager import DatabaseManager
import ollama
import unicodedata
import re
from difflib import get_close_matches
from typing import Tuple

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3:8b")
DEBUG_MODE = os.getenv("FLASK_DEBUG", "False").lower() in ("true", "1", "t")

ACTIVE_CONNECTIONS = {}

@app.before_request
def init_session():
    if 'session_id' not in session:
        session['session_id'] = str(uuid.uuid4())

def get_db():
    session_id = session.get("session_id")
    if not session_id:
        return None
    if session_id not in ACTIVE_CONNECTIONS:
        ACTIVE_CONNECTIONS[session_id] = DatabaseManager()
    return ACTIVE_CONNECTIONS[session_id]

# string normalizasyon
def normalize(text: str) -> str:
    if text is None:
        return ""
    text = str(text)
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.lower().strip()

# schema okuma
def get_db_schema():
    db = get_db()
    if not db or db.conn is None:
        return {}
    
    return db.get_schema()

# kelime tokenizer
SIMPLE_TURKISH_PLURAL_SUFFIXES = ("lar", "ler")

def tokens_from_text(text):
    raw = re.findall(r"[A-Za-zÇçĞğİıÖöŞşÜü0-9]+", text)
    return [normalize(t) for t in raw if t]

# eşleştirme
def candidate_table_for_token(token, schema_norm_map):
    if token in schema_norm_map:
        return schema_norm_map[token]

    for suf in SIMPLE_TURKISH_PLURAL_SUFFIXES:
        if token.endswith(suf):
            base = token[:-len(suf)]
            if base in schema_norm_map:
                return schema_norm_map[base]

    if token.endswith("s") and token[:-1] in schema_norm_map:
        return schema_norm_map[token[:-1]]

    matches = get_close_matches(token, list(schema_norm_map.keys()), n=1, cutoff=0.6)
    if matches:
        return schema_norm_map[matches[0]]

    return None

def match_tables_from_user_text(user_text: str, schema: dict):
    if not schema:
        return {}

    norm_map = {normalize(k): k for k in schema.keys()}
    tokens = tokens_from_text(user_text)
    found = {}
    for tok in tokens:
        cand = candidate_table_for_token(tok, norm_map)
        if cand:
            found[cand] = cand

    lowered = normalize(user_text)
    for t in schema.keys():
        if normalize(t) in lowered and t not in found:
            found[t] = t

    return found

# sql temizleme
def clean_sql(text: str) -> str:
    if text is None:
        return ""
    
    s = str(text)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    
    # Code block işaretlerini temizle
    s = re.sub(r"```(?:sql)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*```$", "", s, flags=re.IGNORECASE)
    s = s.replace("`", "")
    
    # SQL komutunu bul
    m = re.search(r"(?i)(select|insert|update|delete|create|alter|drop)\b", s)
    if m:
        s = s[m.start():].strip()
    
    # SQL komutundan sonra gelen açıklamaları temizle
    if ';' in s:
        s = s.split(';')[0].strip() + ';'
    
    # Satır başında veya sonunda gelen açıklamaları temizle
    lines = s.split('\n')
    cleaned_lines = []
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith('--'):
            continue
        if '--' in line:
            line = line.split('--')[0].strip()
        
        cleaned_lines.append(line)
    
    s = ' '.join(cleaned_lines)
    
    # Çift boşlukları tek boşluğa çevir
    s = re.sub(r'\s+', ' ', s)
    
    # Gereksiz açıklama metinlerini temizle
    s = re.sub(r'\s+(this|that|the|it|will|would|should)\s+', ' ', s, flags=re.IGNORECASE)
    
    # Sondaki açıklama cümlelerini temizle
    if '.' in s and not s.endswith(');'):
        parts = s.split('.')
        if len(parts) > 1:
            last_part = parts[-1].strip().lower()
            if any(word in last_part for word in ['sql', 'command', 'update', 'query', 'statement', 'execute']):
                s = '.'.join(parts[:-1])
    
    s = s.strip()
    if s and not s.endswith(';'):
        s += ';'
    
    return s

# validasyon
def validate_sql(sql_text: str) -> Tuple[bool, str]:
    if "```" in sql_text or "`" in sql_text:
        return False, "SQL içinde code block/backtick tespit edildi."
    
    sql_lower = sql_text.lower().strip()
    
    if not sql_lower.startswith("select"):
        return False, "Güvenlik politikası gereği sadece SELECT sorgularına izin verilmektedir (Read-Only Mode)."
        
    forbidden_keywords = ['insert', 'update', 'delete', 'drop', 'alter', 'create', 'truncate', 'replace', 'grant', 'revoke', 'exec']
    for keyword in forbidden_keywords:
        if re.search(r'\b' + keyword + r'\b', sql_lower):
            return False, f"Güvenlik politikası gereği '{keyword.upper()}' işlemi kullanılamaz."
    
    explanation_keywords = ['this sql', 'bu sql', 'command will', 'query will', 'statement will', 
                           'this will', 'it will', 'to update', 'updates the', 'aşağıdaki sql',]
    
    for keyword in explanation_keywords:
        if keyword in sql_lower:
            return False, f"SQL içinde açıklama metni tespit edildi: '{keyword}'"
    
    return True, ""

# yetki hatası formatlama
def format_permission_error(raw_error: str, sql_query: str) -> str:
    raw_error_lower = str(raw_error).lower()
    
    # Veritabanı motorlarının yetki hatası anahtar kelimeleri
    permission_keywords = [
        "permission denied", "access denied", "command denied", 
        "table rewrite denied", "denied on the object", "yetkisi yok"
    ]
    
    if any(k in raw_error_lower for k in permission_keywords):
        sql_upper = sql_query.upper().strip()
        
        if sql_upper.startswith("SELECT"):
            action_name = "Okuma"
        elif sql_upper.startswith("UPDATE"):
            action_name = "Güncelleme"
        elif sql_upper.startswith("INSERT"):
            action_name = "Ekleme"
        elif sql_upper.startswith("DELETE"):
            action_name = "Silme"
        elif any(sql_upper.startswith(x) for x in ["DROP", "TRUNCATE"]):
            action_name = "Silme/Kaldırma (DROP/TRUNCATE)"
        elif any(sql_upper.startswith(x) for x in ["ALTER", "CREATE"]):
            action_name = "Tablo Yapılandırma (ALTER/CREATE)"
        else:
            action_name = "İşlem"
            
        return f"{action_name} yetkisine sahip olmadığınız için işlem reddedildi."
    
    return str(raw_error)

# sql operatör seçimi
def get_case_insensitive_operator(db_type):
    if db_type == "postgres":
        return "ILIKE"
    else:
        return "LIKE"

# güvenli exec
def safe_execute(query):
    db = get_db()
    if not db or db.conn is None:
        return False, Exception("Veritabanı bağlantısı yok. Lütfen yeniden bağlanın.")
    
    conn = db.conn
    try:
        cur = conn.cursor()
    except Exception as e:
        return False, Exception(f"Cursor oluşturulamadı: {str(e)}. Bağlantı kopmuş olabilir.")
    
    try:
        conn.rollback()
    except Exception:
        pass

    try:
        cur.execute(query)
        return True, cur
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return False, e

# llm sorgu düzeltme
def fix_sql_with_llm(bad_sql: str, schema_text: str, sql_dialect: str) -> str:
    prompt = f"""
Aşağıda {sql_dialect} için geçersiz bir SQL var. 
Sadece geçerli {sql_dialect} SQL üret.

ÖNEMLİ KURALLAR:
1. Sadece SQL sorgusu yaz, hiçbir açıklama ekleme
2. Code block kullanma (``` veya ` işaretleri kullanma)
3. SQL sorgusundan sonra açıklama yazma
4. "This SQL command..." gibi metinler ekleme
5. Noktalı virgül ile bitir

Geçersiz SQL:
{bad_sql}

Şema:
{schema_text}

Sadece düzeltilmiş SQL sorgusunu yaz:
"""
    try:
        response = ollama.chat(model=OLLAMA_MODEL,
                               messages=[{"role": "user", "content": prompt}])
        fixed = clean_sql(response["message"]["content"])
        return fixed
    except Exception:
        return ""

# sorgulama endpoint
@app.route("/ask", methods=["POST"])
def ask():
    if not session.get("connected"):
        return jsonify({"error": "Veritabanı bağlantısı yok. Lütfen önce bağlantı kurun."}), 403

    user_message = request.json.get("message", "")
    db_type = session.get("db_type", "postgres")

    sql_dialects = {
        "postgres": "PostgreSQL",
        "mysql": "MySQL",
        "sqlite": "SQLite",
        "mssql": "MS SQL Server"
    }
    sql_name = sql_dialects.get(db_type, "SQL")

    schema = get_db_schema()
    table_mappings = match_tables_from_user_text(user_message, schema)

    schema_text = "\n".join([
        f"{t} ({', '.join([f'{c}:{d}' for c, d in cols.items()])})"
        for t, cols in schema.items()
    ]) if schema else "(Şema kullanılamıyor)"

    mapping_text = "\n".join([f'"{k}" → {v}' for k, v in table_mappings.items()]) if table_mappings else "(eşleşme yok)"

    operator = get_case_insensitive_operator(db_type)
    
    auto_increment_extra = ""
    auto_increment_cols = []
    for table_name, cols in schema.items():
        for col_name, col_type in cols.items():
            if any(marker in col_type for marker in ["AUTO_INCREMENT", "IDENTITY", "SERIAL", "AUTOINCREMENT"]):
                auto_increment_cols.append(f"{table_name}.{col_name}")
    
    if auto_increment_cols:
        auto_increment_extra = f"\n\nOTOMATIK ARTIŞLI SÜTUNLAR: Aşağıdaki sütunlar otomatik olarak değer atanıyor:\n  {', '.join(auto_increment_cols)}\n  INSERT yaparken bu sütunları HARIÇ TUTUMUŞ YERİNE sadece diğer sütunları belirt. Eğer belirtmezsen bu sütunlar için NULL gönderme."
    
    prompt = f"""
Aşağıda {sql_name} veritabanı için tablo şeması:

{schema_text}

Kullanıcının yazdığı tabloların eşleşmeleri:
{mapping_text}

ÖNEMLİ KURALLAR:
1. Sadece geçerli {sql_name} SQL sorgusu üret
2. Hiçbir açıklama yazma
3. Code block kullanma (``` veya ` işaretleri kullanma)
4. Tek bir SQL sorgusu ver
5. SQL sorgusundan sonra açıklama ekleme
6. "This SQL command..." gibi metinler yazma
7. Noktalı virgül ile bitir
8. String karşılaştırmalarında büyük/küçük harf duyarsız arama için {operator} kullan{auto_increment_extra}

Kullanıcının isteği:
{user_message}

Sadece SQL sorgusunu yaz:
"""

    try:
        response = ollama.chat(model=OLLAMA_MODEL,
                               messages=[{"role": "user", "content": prompt}])
        raw_sql = response["message"]["content"]
    except Exception as e:
        return jsonify({"error": f"LLM hatası: {e}"}), 500

    sql_query = clean_sql(raw_sql)

    # Validasyon
    ok, reason = validate_sql(sql_query)
    if not ok:
        fixed = fix_sql_with_llm(sql_query, schema_text, sql_name)
        if not fixed:
            return jsonify({"error": "Geçersiz SQL", "reason": reason, "sql": sql_query}), 400
        sql_query = fixed
        
        ok, reason = validate_sql(sql_query)
        if not ok:
            return jsonify({"error": "Geçersiz SQL", "reason": reason, "sql": sql_query}), 400

    # sql çalıştır
    success, exec_result = safe_execute(sql_query)

    if not success:
        # Hata durumunda LLM ile bir kez düzeltme dene
        fixed = fix_sql_with_llm(sql_query, schema_text, sql_name)
        if fixed:
            success2, exec_result2 = safe_execute(fixed)
            if success2:
                sql_query = fixed
                exec_result = exec_result2
            else:
                # Düzeltilmiş sorgu da hata verirse (örneğin yetki hatası)
                error_msg = format_permission_error(exec_result2, fixed)
                return jsonify({"error": error_msg, "sql": fixed}), 400
        else:
            # Düzeltme yapılamadıysa orijinal hatayı formatla ve dön
            error_msg = format_permission_error(exec_result, sql_query)
            return jsonify({"error": error_msg, "sql": sql_query}), 400

    # SELECT ise sonucu çek
    if re.match(r"(?i)^select", sql_query):
        cur = exec_result
        rows = cur.fetchall()
        columns = [c[0] for c in cur.description] if cur.description else []
        result = [dict(zip(columns, row)) for row in rows]
        cur.close()
    else:
        db = get_db()
        if db and db.conn:
            db.conn.commit()
        cur = exec_result
        count = cur.rowcount
        cur.close()
        
        if count == 0:
            result = "Sorgu çalıştı fakat kayıt bulunamadı."
        else:
            result = f"Sorgu başarıyla çalıştı. {count} kayıt etkilendi."

    return jsonify({"sql": sql_query, "result": result})

# pages
@app.route("/")
def index():
    if session.get("connected"):
        return render_template("chat.html")
    return redirect(url_for("connect_page"))

@app.route("/chat")
def chat():
    if not session.get("connected"):
        return redirect(url_for("connect_page"))
    return render_template("chat.html")

@app.route("/connect_page")
def connect_page():
    return render_template("connect.html")

# bağlantı ayarları
@app.route("/connect", methods=["POST"])
def connect_db():
    data = request.json
    try:
        db = get_db()
        if not db:
            return jsonify({"success": False, "message": "Oturum oluşturulamadı."})
        
        db.connect(
            db_type=data["db_type"],
            host=data.get("host", ""),
            port=data.get("port", ""),
            user=data.get("user", ""),
            password=data.get("password", ""),
            dbname=data["dbname"],
            use_windows_auth=data.get('use_windows_auth', False)
        )
        session["db_type"] = data["db_type"]
        session["connected"] = True
        return jsonify({"success": True, "message": "Bağlantı başarılı!"})
    except Exception as e:
        return jsonify({"success": False, "message": f"Bağlantı hatası: {str(e)}"})

# bağlantı kes
@app.route("/disconnect")
def disconnect():
    session_id = session.get("session_id")
    if session_id and session_id in ACTIVE_CONNECTIONS:
        db = ACTIVE_CONNECTIONS[session_id]
        if db.conn:
            try:
                db.conn.close()
            except:
                pass
        del ACTIVE_CONNECTIONS[session_id]
        
    session.clear()
    return redirect(url_for("connect_page"))

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", 5000))
    print(f"Sunucu çalışıyor: http://{host}:{port}")
    app.run(host=host, port=port, debug=DEBUG_MODE)
