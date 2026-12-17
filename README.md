# Kent Sorun Bildirim Sistemi (Denizli)

YBS-305 Grup A projesi. Vatandaşlar şehirdeki sorunları (çukur, su kaçağı, çöp vb.) fotoğraf ve konumla bildirir. Belediye birimleri kayıtları aciliyete göre görür ve saha ekiplerine atar. Saha ekipleri işi telefondan kapatır.

**Teknolojiler:** Django 5.2, Bootstrap 5, Leaflet + OpenStreetMap, Chart.js. Veritabanı geliştirmede ve PythonAnywhere'de SQLite; PostgreSQL'e geçmek için yalnızca `DATABASES` ayarı değişir.

## Kullanıcı rolleri

| Rol | Giriş | Ekranlar |
|---|---|---|
| Vatandaş | Ad, soyad, telefon veya e-posta + 6 haneli doğrulama kodu | Yeni bildirim, Bildirimlerim, puanlama, Yardım |
| Birim yöneticisi | E-posta + şifre | İş listesi, Harita, Saha ekipleri, Raporlar |
| Saha ekibi | E-posta + şifre | Görevlerim, Görev detayı (çözüm fotoğrafı ile kapatma) |
| Sistem yöneticisi | E-posta + şifre | Raporlar, Kategoriler, Birimler, Kullanıcılar, Saha ekipleri, İşlem kayıtları, Giden SMS/E-posta, Ayarlar, Yedek |

## İş kuralları

- **Aciliyet puanı (0–100):** kategori önemi %50 + bildirim sayısı %50.
  - Kategori puanı: yüksek riskli 50, normal 20.
  - Bildirim puanı: her bildirim 10, en fazla 50.
  - Puanlar Ayarlar ekranından değiştirilebilir.
- **Çözüm süresi (SLA):** çok acil (≥75) 24 sa, acil (50–74) 48 sa, normal 72 sa.
- **Mükerrer kayıt:** aynı kategoride, 50 m içinde ve hâlâ açık bir kayıt varsa yeni bildirim o kayda eklenir. Süre sınırı yoktur.
- **Durumlar:** Alındı → Birimde → (Beklemede) → Atandı → Çözüldü → Kapatıldı.
  - "Çözüldü": saha ekibi işi fotoğraf ve notla bitirmiştir.
  - "Kapatıldı": birim yöneticisi kaydı sistemde kapatmıştır.
- **Ekip ataması:** yalnızca "Müsait" ekiplere iş atanabilir. Müsait ekip yoksa kayıt beklemeye alınır.
- **Reddetme:** kayıt başka birime yönlendirilir ya da gerekçesiyle kapatılır. Vatandaşa bildirim gider.
- **Gizlilik:** yüklenen fotoğrafların konum/EXIF bilgisi silinir ve fotoğraflar yeniden boyutlandırılır.

### Doğrulama kodu hakkında

Bu sürüm gerçek SMS ya da e-posta göndermez. Kod giriş ekranında **gösterilmez**; kutular boş kalır. Gönderilen her mesaj (kod dahil) sistem yöneticisinin **Giden SMS/E-posta** ekranına düşer.

Demo yaparken vatandaş girişinden sonra kodu oradan okuyun. Gerçek SMS servisi (ör. Netgsm, İleti Merkezi) bağlamak için yalnızca `sikayet/services.py` içindeki `mesaj_gonder` fonksiyonu değişir.

## Bilgisayarda çalıştırma

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py ornek_veri --sifre "Deneme2026!"
DJANGO_DEBUG=1 python manage.py runserver
```

Ardından tarayıcıda http://127.0.0.1:8000 adresini açın.

Testleri çalıştırmak için: `python manage.py test sikayet`

## İnternette yayınlama (PythonAnywhere, ücretsiz)

1. https://www.pythonanywhere.com adresinden ücretsiz ("Beginner") hesap açın. Kullanıcı adınız site adresiniz olur: `kullaniciadi.pythonanywhere.com`.
2. Sağ üstteki **Account** sayfasında **API token** sekmesine girin ve **Create a new API token** düğmesine basın. (Bu yapılmazsa kurulum "Could not find your API token" hatası verir.)
3. **Consoles → Bash** ile yeni bir konsol açın ve şunu çalıştırın:
   ```bash
   pip3.10 install --user pythonanywhere
   pa_autoconfigure_django.py --python=3.12 https://github.com/tubakiilic7-commits/kent-sorun-bildirim.git
   ```
   Bu komut bir süre çalışır. Sanal ortamı kurar, veritabanını oluşturur ve web uygulamasını ayarlar. Süper kullanıcı sorarsa istediğiniz bilgileri girebilirsiniz; bu hesap uygulamada kullanılmaz.
4. Aynı konsolda örnek verileri yükleyin:
   ```bash
   cd ~/KULLANICI.pythonanywhere.com
   python manage.py ornek_veri --sifre "KendiGüçlüŞifreniz"
   ```
5. **Web** sekmesinde **Reload** düğmesine basın. Site `https://KULLANICI.pythonanywhere.com` adresinde açılır.

### Otomatik kurulum 403 hatası verirse: elle kurulum

`pa_autoconfigure_django.py` "GET to check webapp existence via API failed, got <Response [403]>" hatası verirse, hesabın API izni yoktur. O zaman aynı işi Web sekmesinden elle yapın (`KULLANICI` yerine kendi kullanıcı adınızı yazın):

1. Bash konsolunda:
   ```bash
   git clone https://github.com/tubakiilic7-commits/kent-sorun-bildirim.git
   cd kent-sorun-bildirim
   mkvirtualenv --python=python3.12 kent
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py ornek_veri --sifre "KendiGüçlüŞifreniz"
   ```
2. **Web** sekmesi → **Add a new web app** → **Next** → **Manual configuration** → **Python 3.12** → **Next**.
3. Açılan sayfada:
   - **Source code:** `/home/KULLANICI/kent-sorun-bildirim`
   - **Virtualenv:** `/home/KULLANICI/.virtualenvs/kent`
   - **Static files:** URL `/static/` → Directory `/home/KULLANICI/kent-sorun-bildirim/static`
   - **Static files:** URL `/media/` → Directory `/home/KULLANICI/kent-sorun-bildirim/media`
4. **WSGI configuration file** bağlantısını açın, içindekilerin tamamını silin ve şunu yapıştırıp kaydedin:
   ```python
   import os, sys
   sys.path.insert(0, '/home/KULLANICI/kent-sorun-bildirim')
   os.environ['DJANGO_SETTINGS_MODULE'] = 'kentsorun.settings'
   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```
5. Sayfanın üstündeki **Reload** düğmesine basın.

Sonraki bir konsolda sanal ortamı açmak için `workon kent` yazın.

Güncelleme yapınca konsolda şunları çalıştırın, ardından Web sekmesinde **Reload**'a basın:

```bash
git pull
python manage.py migrate
python manage.py collectstatic --noinput
```

**Ücretsiz hesap sınırları:**
- Uygulama üç ayda bir Web sekmesinden "Run until 3 months from today" ile uzatılmalıdır.
- Disk alanı 512 MB'tır.
- Harita kutucukları ve adres arama (OpenStreetMap/Nominatim) tarayıcıdan çağrıldığı için çalışır.

## Örnek hesaplar (`ornek_veri` komutu)

Personel e-postaları `kullaniciadi@kentsorun.test` biçimindedir. Hepsinin şifresi komutta verdiğiniz şifredir. Komut çıktısı tam listeyi yazdırır.

| Rol | E-posta |
|---|---|
| Sistem yöneticisi | bilgiislem@kentsorun.test |
| Fen İşleri yöneticisi | fenisleri@kentsorun.test |
| DESKİ yöneticisi | deski@kentsorun.test |
| Asfalt Ekibi 1 | asfalt1@kentsorun.test |

Diğer birimler: ulasim, temizlik, cevre, sifiratik, parkbahce, imar, veteriner, saglik, zabita, itfaiye, afet.

Örnek vatandaş telefonları: 0500 000 00 01 … 0500 000 00 08.
