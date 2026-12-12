# DBSearch · Fiyat Takip ve Alarm Sistemi

Satıcıların rakip ve tedarikçi fiyatlarını takip ettiği, fiyat hedefe geldiğinde
veya ani değiştiğinde Telegram'dan haber aldığı web uygulaması.
Hedef pazar: Türkiye (Trendyol, Hepsiburada, n11 ve herhangi bir e-ticaret / tedarikçi sitesi).

## İnternette yayına alma (tek tık)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/dogankku/DBSearch)

1. Butona tıkla, Render'a **GitHub hesabınla** giriş yap
2. Telegram alanlarını şimdilik boş bırakabilirsin → **Apply**
3. Birkaç dakika sonra `https://dbsearch-xxxx.onrender.com` gibi bir adres verilir.
   Bilgisayardan da telefondan da bu adresten girilir.

Ücretsiz planın sınırları: 15 dk ziyaret olmazsa sunucu uyur (taramalar da durur),
ilk açılış ~1 dk sürer; ücretsiz veritabanı süreli. Sürekli çalışması için
`render.yaml` içinde web planını `starter`, veritabanını ücretli plana çevir.

## Özellikler (Faz 1)

- Hesap oluşturma / giriş
- Ürün linki ile takip ekleme (paket bazlı ürün limiti ve tarama sıklığı)
- Fiyat çıkarma, katmanlı yapı:
  1. Kullanıcının verdiği CSS seçici
  2. schema.org JSON-LD (çoğu e-ticaret sitesi)
  3. Meta etiketleri (`product:price:amount`, `itemprop=price`)
  4. Siteye özel adaptörler (Trendyol gömülü JSON, Hepsiburada/n11 DOM)
- Alarm kuralları: hedef fiyat, eşik üstü (zam), % ani düşüş, % ani artış,
  her değişim, stoğa girdi, stok bitti
- Durum kuralları tekrar tekrar mesaj atmaz; koşul bozulunca sıfırlanır
- Telegram botu ile bildirim ve tek tıkla hesap bağlama
- Fiyat geçmişi grafiği, en düşük / en yüksek / ortalama
- Aynı URL'yi takip eden tüm kullanıcılar için sayfa **tek kez** taranır
- Hatalı sayfalarda üstel geri çekilme (backoff)

## Proje yapısı

```
app/
  main.py          Web paneli (FastAPI + Jinja2)
  worker.py        Tarama işçisi (zamanı gelen ürünleri tarar, alarmları gönderir)
  rules.py         Alarm motoru (saf fonksiyonlar)
  models.py        Veritabanı modelleri
  scrapers/        İndirici, fiyat ayrıştırıcı, site adaptörleri
  notify/          Telegram
  templates/       HTML sayfaları
tests/             pytest testleri
```

## En kolay başlatma

- **Windows:** klasördeki `baslat.bat` dosyasına çift tıkla
- **macOS / Linux:** `bash baslat.sh`

Paketleri kurar, paneli (http://localhost:8000) ve tarama işçisini açar.
Önce [Python 3.11+](https://www.python.org/downloads/) kurulu olmalı (Windows'ta "Add python.exe to PATH" işaretli).

## Yerelde çalıştırma (elle)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # SECRET_KEY ve Telegram bilgilerini doldur

python -m uvicorn app.main:app --reload # panel: http://localhost:8000
python -m app.worker          # ayrı terminalde tarama işçisi
pytest                        # testler
```

## Docker ile (sunucu)

```bash
cp .env.example .env
docker compose up -d --build
```

PostgreSQL + web paneli + işçi birlikte ayağa kalkar.

## Telegram botu kurulumu

1. Telegram'da **@BotFather** → `/newbot` → token'ı al
2. `.env` içine `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_BOT_USERNAME` (@ olmadan) yaz
3. Panelde "Telegram'ı bağla" butonuna tıkla, botta **Başlat**'a bas

## Bilinen sınırlar / sıradaki işler

- Trendyol ve Hepsiburada bot korumalı; canlıda **proxy havuzu** ve gerekirse
  **Playwright** gerekecek (`app/scrapers/fetcher.py`)
- Site yapıları değiştikçe adaptörler güncellenmeli; gerçek sayfa örnekleri
  `tests/` altına eklenip test edilmeli

## Yol haritası

- **Faz 2:** Excel ile toplu ürün ekleme, komisyon + kargo + KDV dahil kâr hesabı,
  tedarikçi zam alarmı, e-posta bildirimi, ödeme (iyzico/PayTR)
- **Faz 3:** Bayi girişli tedarikçi siteleri, XML feed takibi, barkodla ürün eşleştirme,
  rakip satıcı karşılaştırma, PWA / Android uygulaması, Chrome eklentisi
- **Faz 4:** Trendyol/Hepsiburada API ile otomatik fiyatlama, bayi fiyat disiplini
  (distribütör paketi), yapay zekâ ile fiyat çıkarma ve tahmin

## eticaret-bot (Modül 1)

`eticaret-bot/` klasöründe tedarikçi XML okuyucu, fiyat motoru ve stok güvenliği var. Ayrıntılar için `eticaret-bot/README.md` dosyasına bak.
