# Arayüz

[![Setuav Studio penceresi, bölümleri numaralı](images/interface.webp)](images/interface.webp)

1. [**Araç çubuğu**](#toolbar) — model parçaları ve analizler ekler.
2. [**Proje Gezgini**](#project-explorer) — projedeki her şeyi listeler.
3. [**Görünüm alanı**](#view-area) — sekmeler halinde 3B Görüntüleyici, tablolar,
   grafikler ve betikler.
4. [**Görüntüleyici çubuğu**](#3d-viewer) — modelin nasıl çizildiği.
5. [**Görünüm küpü**](#3d-viewer) — modele nereden bakıldığı.
6. [**Özellikler**](#properties) — seçili öğeyi düzenler.
7. [**Durum çubuğu**](#status-bar) — sorunlar, iletiler ve çalışan görevler.

## Araç çubuğu {#toolbar}

![Araç çubuğu, grupları numaralı](images/toolbar.webp)

1. **Dosya** — Yeni Proje, Proje Aç ve Kaydet.
2. **Düzen** — Geri Al ve Yinele.
3. **Parametreler** — Sabit Ekle, Formül Yardımcısı ve Kısıt Ekle.
4. **Model** — Gövde, Taşıyıcı Yüzey, Kontrol Yüzeyi, Pod, Boom, İtki Ünitesi,
   Batarya ve Noktasal Kütle ekler.
5. **Analiz** — her analiz türü için bir düğme, ardından **Analizi Çalıştır**.
6. **Betikler** — Yeni Betik, Betiği Çalıştır ve Betiği Farklı Kaydet.

## Proje Gezgini {#project-explorer}

Ağaçta şu gruplar vardır:

- **Araç** — uçağın bileşenleri. Kontrol yüzeyleri, kök uzantıları ve uç
  kapakları taşıyıcı yüzeylerinin, motor ve pervane itki ünitelerinin altında
  görünür.
- **Sabitler**, **Denklemler** ve **Kısıtlar** — adı olan değerler, formülü
  olanlar ve tasarım kuralları. Bkz. [Parametrik Model](parametric-model.md).
- **Analizler** — her analiz; çalıştıktan sonra altında **Tablolar** ve
  **Grafikler** olur.
- **Çıktılar** — bir eklentinin projeden oluşturduğu dosyalar: her çıktının altında
  adımları, adımların altında **Tablolar** vardır. Özetini görmek ve dosyalarını
  **… Dosyasını Farklı Kaydet** ile kaydetmek için bir adımı seçin. Çıktılar proje
  dosyasında saklanır. Bir adım silinince ondan oluşturulan adımlar da silinir. Bir
  çıktının veya adımın silinmesi geri alınamaz.
- **Betikler** — projenin betikleri; her birinin altında kaydettiği tablolar ve
  grafikler vardır. Bkz. [Betikler](scripts.md).

**Araç** dışındakiler, projede öyle bir öğe olunca görünür. Bir öğeyi adıyla bulmak
için arama kutusunu, bütün ağacı genişletmek veya daraltmak için yanındaki düğmeleri
kullanın. Yeniden adlandırmak, silmek veya çalıştırmak için öğeye sağ tıklayın.

## Özellikler {#properties}

Özellikler paneli, ağaçta veya 3B Görüntüleyici'de seçili öğeyi düzenler. Sayı
alanlarına bir sayı ya da proje sabitlerini kullanan bir formül yazılır; bkz.
[Parametrik Model](parametric-model.md).

Bir bileşenin dört sekmesi vardır:

![Özellikler panelinde bir bileşenin sekmeleri, numaralı](images/properties.webp){ width="512" }

1. **Parametreler** — bileşenin kendi geometrisi veya elektriksel ayarları.
2. **Yerleşim** — bağlantısı, konumu, dönmesi ve çizildiği renk.
3. **Zarf** — bileşeni yerel eksenlerinde saran hacim. Geometri bileşenlerinde
   şekilden türetilir; geometrisi olmayan bileşenlere (noktasal kütle gibi)
   **Boyutlar** ve **Yerel Kaydırma** ile bir **Kutu**, **Silindir** veya **Küre**
   tanımlayabilirsiniz. Bataryanın şekli ve boyutları, **Paket Biçimi** **Yok**
   değilse onu izler.
4. **Kütle** — bileşenin kütlesi, yerel ağırlık merkezi ve atalet tensörü (bkz.
   [Kütle ve Denge](../modeling/mass-balance.md)).

Yalnızca geometri olan alt parçalar (**Uç Kapağı** ve **Kök Uzantısı**) sadece
parametrelerini gösterir; taşıyıcı yüzeyleriyle birlikte taşınır, renklenir ve
tartılırlar.

**Araç** seçilince bileşen sayısı, toplam kütle ve ağırlık merkezi görünür.

## Görünüm alanı {#view-area}

3B Görüntüleyici, açık tablolar, grafikler ve betikler birer sekmedir. Bir tabloyu,
grafiği veya betiği açmak için onu Proje Gezgini'nde seçin; sonuç sekmelerini
[Analizler](../analyses/index.md) sayfası anlatır.
**Görünüm → 3B Görüntüleyici**, 3B Görüntüleyici'yi kapatır ve yeniden açar.

## 3B Görüntüleyici {#3d-viewer}

Çevresinde dönmek için sol düğmeyle, kaydırmak için orta düğmeyle sürükleyin;
yakınlaşmak için sağ düğmeyi veya tekerleği kullanın. Bir parçayı seçmek için
tıklayın.

![3B Görüntüleyici çubuğu, düğmeleri numaralı](images/viewer-bar.webp){ width="319" }

1. Dolu yüzey
2. Tel kafes: **Kapalı**, **Ana Kenarlar** veya **Tüm Ağ**
3. Saydamlık
4. Bileşen renkleri
5. Tek renk
6. Referans ızgarası
7. Perspektif veya ortografik izdüşüm
8. Katmanlar
9. Ağırlık merkezi
10. Ekran görüntüsü kaydetme

Köşedeki küpün bir yüzüne, kenarına veya köşesine tıklayınca oradan bakarsınız.
Altındaki düğmeler izometrik görünümü gösterir, modeli görünüme sığdırır (**F**) ve
görünümü 90° döndürür.

### Bileşen renkleri {#component-colors}

Her bileşen kendi rengiyle, varsayılan olarak gri çizilir. Değiştirmek için
bileşenin **Yerleşim** sekmesinde **Görünüm** altındaki renge tıklayın ya da Proje
Gezgini'nde bileşene sağ tıklayıp **Renk Seç…** deyin. Açılan renk seçicide Carbon
paletinden bir renk veya son kullandıklarınızdan birini seçin, onaltılık kodunu
yazıp Enter'a basın ya da **Diğer…** ile ton ve doygunluğa göre istediğiniz rengi
seçin. Seçicideki **Varsayılan** (veya özel bir renk varken sağ tık menüsündeki
**Rengi Sıfırla**) griye döndürür. Kendi rengi olmayan bir alt parça (**Kontrol
Yüzeyi**, **Uç Kapağı**, **Kök Uzantısı**) ait olduğu yüzeyin rengiyle çizilir;
ayrıca tıklanıp renklendirilebilir. Simetrik yarı, kopyaladığı bileşenin rengiyle
çizilir. 3B Görüntüleyici'nin tek renk düğmesi bütün parçaları aynı renkle çizer.

## Durum çubuğu {#status-bar}

Pencerenin altındaki çubukta şunlar vardır:

- **Sorun göstergesi** (solda) — hata ve uyarıların o anki sayısı; tıklayınca
  **Sorunlar** penceresi açılır.
- **Durum iletisi** — düzenlemelerin, dosya işlemlerinin ve analizlerin son
  bildirimi.
- **Arka plan görevleri** (sağda, görev çalışırken) — bir ilerleme çubuğu, başka
  görevler de çalışıyorsa `+N` düğmesi ve iptal düğmesi.
- **Güncelleme var** (sağda, yalnızca varken) — yeni bir Setuav Studio veya eklenti
  sürümü çıktı; tıklayıp Studio'yu güncelleyin veya **Eklenti Yöneticisi**'ni açın.
- **Araç düğmeleri** (en sağda) — **Komut Paleti**, **Görev Yöneticisi** ve
  **Günlük** penceresi.

## Ayarlar {#settings}

**Düzen → Ayarlar…** penceresinde şu sayfalar ve eklentilerin ekledikleri vardır:

- **Genel** — Studio yeniden başlayınca değişen **Dil**, Studio'nun son projeyi açıp
  açmayacağı, son açılanlardan kaçını listeleyeceği, güncellemelere bakıp bakmayacağı
  ve geçerli olmayan bir proje dosyasında **Şema Doğrulaması**'nın ne yapacağı.
  **Sistem**, Studio'yu bilgisayarınızın dilinde, o dil yoksa İngilizce gösterir.
  Proje, formüller ve betikler her dilde aynıdır.
- **Görünüm** — **Görünüm → Tema** menüsünde de bulunan **Renk Teması** (**Açık**,
  **Açık Gri**, **Koyu Gri** veya **Koyu**) ve Studio yeniden başlayınca değişen
  **Yazı Boyutu** (**Küçük**, **Varsayılan** veya **Büyük**).
- **Birimler** — bir **Birim Takımı** (**Metrik (SI)**, **Havacılık** veya
  **İngiliz (ABD)**) ya da her büyüklük için istediğiniz birim ve sonuçların kaç
  basamakla gösterileceği. Bunlar projeyi değil, değerlerin gösterilişini ve
  yazdığınız sayının nasıl okunacağını değiştirir; bkz.
  [Birimler](parametric-model.md#units).

## Güncellemeler {#updates}

**Yardım → Güncellemeleri Denetle…**, Setuav Studio'nun ve kurulu eklentilerin yeni
sürümlerine bakar. Studio başlarken en çok günde bir kez kendisi de bakar: GitHub'daki
sürüm listesini ve eklentilerin paket dizinini okur, kendiliğinden bir şey kurmaz.
Ayarlardaki **Genel → Güncellemeler** bunu kapatır.

**Güncelle ve Yeniden Başlat**, yeni Studio'yu arka planda indirir ve yayımlanan
sağlama toplamıyla karşılaştırır. Hazır olunca **Şimdi Yeniden Başlat**, kaydedilmemiş
değişiklikleri sorar, Studio'yu kapatır, yeni sürümü kurar ve başlatır; **Sonra**
derseniz indirilen dosya saklanır. Windows'ta bu, kurulum programıyla kurulmuş Studio
için çalışır ve Windows yönetici izni ister. Linux'ta AppImage için çalışır; dosyanın
adı değişmez. Diğer Studio'larda bunun yerine **İndirme Sayfasını Aç** vardır.

## Kısayollar {#shortcuts}

| Kısayol | İşlem |
|---|---|
| Ctrl+Shift+P veya F1 | Komut Paleti |
| Ctrl+T | Görev Yöneticisi |
| Ctrl+P | Eklenti Yöneticisi |
| Ctrl+N / Ctrl+O | Yeni proje / proje aç |
| Ctrl+S / Ctrl+Shift+S | Kaydet / Farklı Kaydet |
| Ctrl+Z | Geri Al |
| Ctrl+Shift+Z, Windows'ta Ctrl+Y de | Yinele |
| Delete | 3B Görüntüleyici'de seçili parçayı sil |
| F | Modeli görünüme sığdır |
| F5 | Açık sekmedeki betiği çalıştır |
| Ctrl+Space | Betikte ad öner |
| Ctrl+/ | Betikte seçili satırları yoruma çevir veya geri al |
