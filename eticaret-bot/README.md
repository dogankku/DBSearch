# E-ticaret Senkron Botu — Modül 1

Tedarikçi XML'lerini okur, pazaryeri fiyatını hesaplar, stok güvenliğini uygular ve değişiklikleri kaydeder.

## Kurulum
Python 3.11+ yeterli, ek paket gerekmez.

```bash
python3 testler/test_bot.py      # testler
python3 calistir.py --rapor      # çalıştır + cikti/fiyat_raporu.csv
```

## Dosyalar
- `ayarlar.toml` — kâr, kargo, komisyon, stok eşiği, tedarikçi tanımları
- `bot/tedarikci.py` — XML okuyucu (dosya veya URL, her tedarikçi için alan eşleme)
- `bot/fiyat.py` — fiyat motoru: `satış = (alış + kargo + hizmet + kâr) / (1 − komisyon)`
- `bot/depo.py` — SQLite: değişiklik takibi, XML'den kaybolan ürünü kapatma
- `calistir.py` — ana program

## Rakip fiyat (DBSearch bağlantısı)
Bot, DBSearch'ün takip ettiği rakip fiyatlarını okur ve fiyatını rakibin 1 TL altına çeker; ama taban fiyatın (min kâr) altına asla inmez.

- **Otomatik eşleşme:** DBSearch'teki ürünün barkodu (sku) seninkiyle aynıysa.
- **Elle eşleşme:** `veri/rakip_eslestirme.csv` → `barkod_veya_kod;rakip_url`
- Stokta olmayan, 24 saatten eski ve kendi mağazana ait fiyatlar dikkate alınmaz.
- Veritabanı: `DATABASE_URL` ortam değişkeni, yoksa repo kökündeki `fiyattakip.db`.
- Gereken paketler: `pip install -r ../requirements.txt` (sadece rakip özelliği için)
- Kapatmak için: `ayarlar.toml` → `[rakip] aktif = false`

## Yeni tedarikçi eklemek
`ayarlar.toml` dosyasına yeni bir `[[tedarikci]]` bloğu ekle. Onların XML etiket adlarını `alanlar` kısmına yaz.

## Güvenlik kuralları
- Tedarikçi XML'i okunamazsa o tedarikçinin ürünlerine dokunulmaz.
- XML boş gelirse toplu kapatma yapılmaz.
- Fiyat hiçbir zaman taban fiyatın (min kâr) altına inmez.

## Sonraki modüller
2. Trendyol / Hepsiburada API gönderici (`degisiklikler` tablosundaki gönderilmemiş kayıtlar)
3. Sipariş → tedarikçiye yönlendirme
4. ~~Rakip fiyat~~ ✓ DBSearch'e bağlandı
