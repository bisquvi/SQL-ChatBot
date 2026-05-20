# SQL ChatBot

Doğal dil kullanarak veritabanınızı sorgulamanızı sağlayan yapay zeka destekli web uygulaması.

## Özellikler

- **Çoklu Veritabanı Desteği:** PostgreSQL, MySQL, MS SQL Server ve SQLite ile uyumludur.
- **Yapay Zeka Destekli SQL Dönüşümü:** Yerel `Ollama` servisi kullanılarak kullanıcı cümleleri SQL'e dönüştürülür.
- **Güvenli (Read-Only) Mod:** Varsayılan olarak yalnızca `SELECT` sorgularına izin verilir, yıkıcı (DROP, DELETE, UPDATE) işlemler engellenir.
- **Kullanıcı Bazlı İzolasyon:** Her kullanıcının veritabanı bağlantısı kendi oturumuna (session) özel olarak yönetilir.

## Gereksinimler

- Python 3.9+
- [Ollama](https://ollama.com/) (Yapay zeka motoru)

## Kurulum

1. Repoyu bilgisayarınıza indirin:
   ```bash
   git clone <repo-url>
   cd sql-chatbot
   ```

2. Gerekli kütüphaneleri yükleyin:
   ```bash
   pip install -r requirements.txt
   ```

3. Çevre değişkenlerini ayarlayın:
   `.env.example` dosyasını kopyalayarak `.env` isimli yeni bir dosya oluşturun ve içindeki değerleri kendi ortamınıza göre güncelleyin.

4. Ollama modelini indirin:
   ```bash
   ollama run llama3:8b
   ```

## Çalıştırma

Projeyi başlatmak için aşağıdaki komutu kullanın:
```bash
python app.py
```
Sunucu çalıştıktan sonra tarayıcınızdan `http://127.0.0.1:5000` adresine gidebilirsiniz.

## Güvenlik Uyarıları
- Bu uygulama **Read-Only** modda çalışacak şekilde yapılandırılmıştır ve veritabanına zarar verebilecek komutları engeller.
- Uygulamayı dış ağa açmadan önce her zaman güvenli ağ (VPN) ve yetkilendirmesi sınırlandırılmış (sadece okuma yetkisi olan) veritabanı kullanıcıları kullandığınızdan emin olun.

