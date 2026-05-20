import psycopg2
import sqlite3
import mysql.connector
import pyodbc
import os


class DatabaseManager:

    def __init__(self):
        self.conn = None
        self.db_type = None

    #conn sql
    def connect(self, db_type, host="", port="", user="", password="", dbname="", use_windows_auth=False):
        self.db_type = db_type

        if db_type == "postgres":
            if not all([host, port, user, password, dbname]):
                raise Exception("PostgreSQL için tüm bağlantı bilgileri gerekli")
            
            self.conn = psycopg2.connect(
                dbname=dbname,
                user=user,
                password=password,
                host=host,
                port=int(port)
            )

        elif db_type == "mysql":
            if not all([host, port, user, password, dbname]):
                raise Exception("MySQL için tüm bağlantı bilgileri gerekli")
            
            self.conn = mysql.connector.connect(
                database=dbname,
                user=user,
                password=password,
                host=host,
                port=int(port)
            )

        elif db_type == "sqlite":
            # SQLite için tam dosya yolu gerekli
            if not dbname:
                raise Exception("SQLite için veritabanı dosya yolu gerekli")
            
            db_path = dbname.strip()
            
            # Dosya var mı kontrol et
            if not os.path.isfile(db_path):
                raise Exception(f"SQLite dosyası bulunamadı: {db_path}")
            
            # Dosya boş mu kontrol et
            if os.path.getsize(db_path) == 0:
                raise Exception(f"SQLite dosyası boş veya geçersiz: {db_path}")
            
            try:
                # Bağlantı yap
                self.conn = sqlite3.connect(db_path, check_same_thread=False)
                
                # Bağlantıyı test et
                cur = self.conn.cursor()
                cur.execute("SELECT 1")
                cur.close()
                
            except sqlite3.DatabaseError as e:
                raise Exception(f"SQLite dosyası geçersiz veya bozuk: {str(e)}")
            except Exception as e:
                raise Exception(f"SQLite bağlantısı başarısız: {str(e)}")

        elif db_type == "mssql":
            # Temel kontroller
            if not all([host, port, dbname]):
                raise Exception("MS SQL Server için Host, Port ve Veritabanı adı gerekli")
            
            if use_windows_auth:
                conn_str = (
                    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                    f"SERVER={host},{port};"
                    f"DATABASE={dbname};"
                    f"Trusted_Connection=yes;"
                )
            else:
                if not all([user, password]):
                    raise Exception("MS SQL Server için kullanıcı adı ve şifre gerekli")
                
                conn_str = (
                    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                    f"SERVER={host},{port};"
                    f"DATABASE={dbname};"
                    f"UID={user};"
                    f"PWD={password};"
                )
            
            self.conn = pyodbc.connect(conn_str)

        else:
            raise Exception("Bilinmeyen veritabanı tipi")

        return True

#schema bilgisini oku
    def get_schema(self):
        """Tüm veritabanları için şema bilgisini okur"""
        if self.conn is None:
            return {}

        schema = {}

        try:
            if self.db_type == "postgres":
                schema = self._get_schema_postgres()
            elif self.db_type == "mysql":
                schema = self._get_schema_mysql()
            elif self.db_type == "sqlite":
                schema = self._get_schema_sqlite()
            elif self.db_type == "mssql":
                schema = self._get_schema_mssql()
        except Exception as e:
            print(f"Şema okuma hatası: {e}")
            schema = {}

        return schema

    def _get_schema_postgres(self):
        """PostgreSQL şema bilgisi - Rollback ve SERIAL algısı ile"""
        schema = {}
        try:
            self.conn.rollback()
        except:
            pass

        cur = self.conn.cursor()
        try:
            # Tüm tabloları listele
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """)
            tables = [r[0] for r in cur.fetchall()]

            # Her tablo için kolon bilgisini al
            for table_name in tables:
                cur.execute("""
                    SELECT column_name, data_type, column_default
                    FROM information_schema.columns
                    WHERE table_name = %s
                    ORDER BY ordinal_position
                """, (table_name,))
                cols = {}
                for col, dtype, default in cur.fetchall():
                    # SERIAL veya SERIAL-derived türü algıla
                    if 'serial' in dtype.lower() or (default and 'nextval' in str(default).lower()):
                        dtype = dtype + " (SERIAL)"
                    cols[col] = dtype
                schema[table_name] = cols

        finally:
            cur.close()

        return schema

    def _get_schema_mysql(self):
        """MySQL şema bilgisi - SQL Injection koruması ve AUTO_INCREMENT algısı ile"""
        schema = {}
        try:
            self.conn.rollback()
        except:
            pass

        cur = self.conn.cursor()
        
        try:
            # Tüm tabloları listele (parametreli sorgu)
            cur.execute("""
                SELECT TABLE_NAME 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_SCHEMA = DATABASE() 
                AND TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """)
            tables = [row[0] for row in cur.fetchall()]

            # Her tablo için kolon bilgisini al (parametreli sorgu ile SQL injection koruması)
            for table_name in tables:
                cur.execute("""
                    SELECT COLUMN_NAME, COLUMN_TYPE, EXTRA 
                    FROM INFORMATION_SCHEMA.COLUMNS 
                    WHERE TABLE_SCHEMA = DATABASE() 
                    AND TABLE_NAME = %s
                    ORDER BY ORDINAL_POSITION
                """, (table_name,))
                cols = {}
                for col_name, col_type, extra in cur.fetchall():
                    # AUTO_INCREMENT algısı
                    if extra and 'auto_increment' in extra.lower():
                        col_type = col_type + " (AUTO_INCREMENT)"
                    
                    cols[col_name] = col_type
                schema[table_name] = cols

        finally:
            cur.close()

        return schema

    def _get_schema_sqlite(self):
        """SQLite şema bilgisi - Parametreli sorgu ve AUTOINCREMENT algısı ile"""
        schema = {}
        try:
            self.conn.rollback()
        except:
            pass

        cur = self.conn.cursor()
        
        try:
            # Tüm tabloları listele
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            tables = [row[0] for row in cur.fetchall()]

            # Her tablo için kolon bilgisini al (parametreli sorgu ile SQL injection koruması)
            for table_name in tables:
                safe_table_name = table_name.replace('"', '""')
                cur.execute(f'PRAGMA table_info("{safe_table_name}")')
                cols = {}
                for row in cur.fetchall():
                    col_name = row[1]
                    col_type = row[2]
                    pk = row[5]  # Primary Key bayrağı
                    
                    # SQLite'da INTEGER PRIMARY KEY AUTOINCREMENT algısı
                    if pk == 1 and col_type.upper() == "INTEGER":
                        col_type = col_type + " (AUTOINCREMENT)"
                    
                    cols[col_name] = col_type
                schema[table_name] = cols

        finally:
            cur.close()

        return schema

    def _get_schema_mssql(self):
        """MS SQL Server şema bilgisi - SQL Injection koruması ve IDENTITY algısı ile"""
        schema = {}
        try:
            self.conn.rollback()
        except:
            pass

        cur = self.conn.cursor()
        
        try:
            # Tüm tabloları listele
            cur.execute("""
                SELECT TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """)
            tables = [row[0] for row in cur.fetchall()]

            # Her tablo için kolon bilgisini al (parametreli sorgu ile SQL injection koruması)
            for table_name in tables:
                cur.execute("""
                    SELECT COLUMN_NAME, DATA_TYPE, COLUMNPROPERTY(OBJECT_ID(TABLE_NAME), COLUMN_NAME, 'IsIdentity') as IsIdentity
                    FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_NAME = ?
                    ORDER BY ORDINAL_POSITION
                """, (table_name,))
                cols = {}
                for row in cur.fetchall():
                    col_name = row[0]
                    col_type = row[1]
                    is_identity = row[2] if len(row) > 2 else 0
                    
                    # IDENTITY bilgisini tipe ekle
                    if is_identity:
                        col_type = col_type + " (IDENTITY)"
                    
                    cols[col_name] = col_type
                schema[table_name] = cols

        finally:
            cur.close()

        return schema

#start sql
    def execute(self, sql_query):

        if self.conn is None:
            raise Exception("Veritabanı bağlantısı kurulmadı.")

        cur = self.conn.cursor()
        cur.execute(sql_query)

        # SELECT ise veri döndür
        if sql_query.strip().lower().startswith("select"):
            rows = cur.fetchall()

            # Kolon isimleri
            if self.db_type == "sqlite":
                columns = [desc[0] for desc in cur.description]
            elif self.db_type == "mssql":
                columns = [desc[0] for desc in cur.description]
            else:
                columns = [desc[0] for desc in cur.description]

            result = [dict(zip(columns, row)) for row in rows]

        else:
            self.conn.commit()
            result = "Sorgu başarıyla çalıştırıldı."

        cur.close()
        return result

#close conn
    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None
            self.db_type = None
