# İtki Bileşenleri

**İtki Ünitesi**, pervanesiyle birlikte bir motordur; **Batarya**, bir hücre paketidir.
Motorlar ve pervaneler [Bileşen Veritabanı](#component-database)'ndan gelir. Güç
aktarımının analizleri [İtki Analizleri](../analyses/propulsion.md) sayfasında anlatılır.

## İtki Ünitesi {#propulsor}

Araç çubuğunda **İtki Ünitesi Ekle** düğmesine tıklayın. Yeni bir itki ünitesinin motoru
ve pervanesi yoktur; ikisini de kataloglardan seçersiniz.

Proje Gezgini'nde itki ünitesinin altında iki düğüm vardır: **Motor** ve **Pervane**. Her
biri Özellikler panelinde kendi sayfasını açar.

3B Görüntüleyici itki ünitesini kendi konumunda çizer; bu nokta pervanenin merkezidir.
Ekseni, itki ünitesinin yerel x eksenidir; motor, pervanenin arkasında +x yönündedir:

- **pervane**, seçildikten sonra: çapında bir halka ve çapına, hatvesine ve pala sayısına
  göre biçimlenen palalar. Katalogda pala şekli yoktur; bu yüzden veter ve kanat profili
  tipik bir pervaneninkidir. İtici bir ünitenin palaları terstir.
- **motor**, [geometrisi](#motor-geometry) belirlendikten sonra.

Motorun (**Gövde Rengi**, **Üst Renk**) ve pervanenin (**Renk**) renkleri, kendi
sayfalarının **Görünüm** kısmındadır. İtki ünitesinin kendi rengi yalnızca halkaya
uygulanır.

### Birleşim {#assembly}

**Birleşim** kısmını görmek için itki ünitesinin kendisini seçin.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Kütle [Motor + Pervane] | g | 0 | Motorun **Kütle** değeri ile pervanenin **Kütle** değerinin toplamı (simetriği alınınca iki katı; bkz. [Simetri](placement.md#mirroring)). Salt okunur. [Kütle ve Denge](mass-balance.md) hesabında kullanılan bileşen kütlesi budur. |
| Motor | — | Seçilmedi | Seçilen motorun model adı. Salt okunur. |
| Pervane | — | Seçilmedi | Seçilen pervanenin katalog kaydı. Salt okunur. |
| İtki Yönü | — | -X (İleri) | İtkinin yönü: ±X, ±Y veya ±Z boyunca. Bunu ayarlamak itki ünitesini döndürür. |
| Düzen | — | Çekici | **Çekici** düzende pervane motorun önünde, **İtici** düzende arkasındadır. Bunu ayarlamak itki ünitesini döndürür. |
| Dönüş Yönü | — | Saat Yönünün Tersi | Milin ucundan motora bakınca dönüş yönü: **Saat Yönünün Tersi** veya **Saat Yönü**. |
| Simetrikte Dönüş | — | Zıt Yönde | Simetrik kopya **Zıt Yönde** veya **Aynı Yönde** döner. Yalnızca simetriği alınan bir itki ünitesinde. |
| Okları Göster | — | Açık | 3B Görüntüleyici'de itki ve dönüş oklarını gösterir. |

İtki Yönü ve Dönüş Yönü analizlere girmez; analizler her itki ünitesinin itkisini ileri
yönde sayar.

### Montaj {#mounting}

Bazı [bağlantı noktalarında](placement.md#anchors) itki ünitesi, başlangıç noktasıyla
değil motorunun montaj yüzüyle yerleştirilir:

| Bağlantı Noktası | Yerleşim |
|---|---|
| Gövde Burnu, Pod Burnu | Montaj yüzü burna oturur. Bu bağlantı noktasını seçmek itki ünitesini ileri yönde çekici yapar. |
| Gövde Kuyruğu, Pod Kuyruğu | Montaj yüzü kuyruğa oturur. Bu bağlantı noktasını seçmek itki ünitesini ileri yönde itici yapar. |
| Boom İstasyonu | Motor boomdan 5 mm açıkta durur. Bu bağlantı noktasını seçmek itkiyi +Z yönüne çevirir. |

Bir boomun iki ucunda (**Boom Oranı** 0 veya 1) **Uç Yerleşimi**, **Boom Üstü / Altı** ya
da motoru boomun ucundan **Uç Kaydırması** kadar (varsayılan 5 mm) öteye koyan **Boom Ucu
(Aynı Eksende)** olur.

### Motor {#motor}

**Motor** düğümünü seçin, ardından **Katalogdan Seç: Motor…** düğmesine tıklayın:

![Motor kataloğu, bölümleri numaralı](images/motor-catalog.webp)

1. Adıyla arayın veya bir üretici seçin.
2. Bir motor seçin.
3. **Uygula** düğmesine tıklayın ya da satıra çift tıklayın.

Bütün değerler katalog kaydından gelir ve **Kütle** dışında salt okunurdur.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Üretici | — | — | Motorun üreticisi. |
| Model | — | — | Motorun model adı. |
| Hız Sabiti (KV) | RPM/V | — | Motorun, volt başına dakikadaki devir olarak hız sabiti. |
| Sargı Direnci (Rm) | Ω | — | Fazlar arası sargı direnci. |
| Boşta Akım (I0) | A | — | Kataloğun deney gerilimindeki boşta akım. |
| En Yüksek Akım | A | — | Motorun en yüksek sürekli akımı. Bunun üstündeki bir nokta uygulanabilir değildir. |
| Kütle | g | — | Motorun katalogdaki kütlesi. Motor seçildikten sonra düzenlenebilir. |

Katalogdaki bazı motorların en yüksek akımı yoktur (0 A). Analizler böyle bir motorda
hatayla durur.

#### Motor geometrisi {#motor-geometry}

Katalogda motor ölçüleri yoktur. **Geometri** kısmında bir **Motor Türü** seçin ve
ölçüleri motorun teknik belgesinden girin. Her tür, o türden yaygın bir motorun
ölçüleriyle başlar; türü değiştirince ölçüler yeniden başlar. Katalogdan başka bir motor
seçmek geometriyi korur. Varsayılan olan **Belirtilmedi** seçiliyken motor çizilmez.

- **Kapalı Gövde**: düz tabanlı uzun bir gövde, örneğin SunnySky X2820.
- **Açık Çan**: dört ayaklı bir taban üzerinde kısa bir çan, örneğin BrotherHobby Avenger
  V3 2812.

| Parametre | Birim | Kapalı Gövde | Açık Çan | Açıklama |
|---|---|---|---|---|
| Gövde Çapı | mm | 35 | 33.9 | Gövdenin veya çanın dış çapı. |
| Gövde Uzunluğu | mm | 40 | 19.5 | Gövdenin veya çanın, mil ve taban hariç uzunluğu. |
| Taban Yüksekliği | mm | — | 6.5 | Çanın arkasından montaj yüzüne kadar. |
| Mil Çapı | mm | 5 | 5 | Milin çapı. |
| Mil Uzunluğu | mm | 18.5 | 16 | Gövdenin önünden milin ucuna kadar. |
| Arka Çıkıntı Çapı | mm | 11 | — | Motor tabanının altındaki yatak çıkıntısı. |
| Arka Çıkıntı Yüksekliği | mm | 2 | — | Çıkıntı yoksa 0. |
| Cıvata Aralığı A, Cıvata Aralığı B | mm | 19, 25 | — | Her köşegendeki iki cıvatanın arası. |
| Cıvata Dairesi | mm | — | 19 | Dört cıvatadan geçen dairenin çapı. |
| Cıvata Çapı | mm | 3 | 3 | Montaj cıvatalarının dişi: M3 için 3. |
| X Bağlantı | — | Doğru | Yanlış | Motor ile gövde arasındaki X biçimli ara plaka. |
| X Bağlantı Delik Aralığı | mm | 44 | 44 | Gövdeye bağlanan karşılıklı deliklerin arası. Sonraki üçü gibi, **X Bağlantı** açıkken gösterilir. |
| X Bağlantı Kalınlığı | mm | 3 | 3 | Plakanın kalınlığı. |
| X Bağlantı Kol Genişliği | mm | 7.5 | 7.5 | Her kolun genişliği. |
| X Bağlantı Deliği | mm | 3.2 | 3.2 | Gövdeye bağlanan deliklerin çapı. |

### Pervane {#propeller}

**Pervane** düğümünü seçin, ardından **Katalogdan Seç: Pervane…** düğmesine tıklayın. Bir
pervane seçip **Uygula** düğmesine tıklayın ya da satıra çift tıklayın. Katalogda pervane
kütlesi yoktur; **Kütle** değerini kendiniz girin. Diğer alanlar salt okunurdur.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Katalog Kaydı | — | — | Pervanenin itki ve güç verilerinin PyThrust katalog kimliği, örneğin `APC_10x10`. |
| Çap | mm | — | Pervanenin katalogdaki çapı. |
| Hatve | mm | — | Pervanenin katalogdaki hatvesi. |
| Pala Sayısı | — | — | Katalogdaki pala sayısı. |
| Kütle | g | — | Pervanenin kütlesi. Elle girin. |

Yeni bir motor veya pervane seçmek o parçanın bütün katalog değerlerini değiştirir. Seçimi
geri alabilirsiniz.

## Batarya {#battery}

Araç çubuğunda **Batarya Ekle** düğmesine tıklayın. Yeni bir batarya, 5000 mAh hücrelerden
oluşan 6S1P bir LiPo pakettir. Hücre özellikleri kimyadan ve hücre kapasitesinden türetilir;
her birinin yerine kendi değerinizi girebilirsiniz. Bileşenin kütlesi **Paket Kütlesi**
değeridir.

Bir batarya, simetriği alınan bir bileşende de tek paket sayılır; bkz.
[Simetri](placement.md#mirroring).

### Genel {#general}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Ad | — | Battery | Bileşenin adı. Düzenlenebilir. |
| Tür | — | — | Bileşenin türü. Salt okunur. |
| Kimya | — | LiPo | Hücre kimyası: **LiPo** veya **Li-Ion**. Deşarj eğrilerini ve ölçekleme kurallarını belirler. Değiştirmek, **Hücre Özellikleri** altında girdiğiniz bütün değerleri siler. |

### Paket Yapısı {#pack-configuration}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Üretici | — | boş | Serbest metin. Analizlerde kullanılmaz. |
| Model | — | boş | Serbest metin. Analizlerde kullanılmaz. |
| Seri Sayısı (S) | S | 6 | Seri bağlı hücreler. Paketin gerilimini belirler. 1 ile 32 arasında tam sayı. |
| Paralel Sayısı (P) | P | 1 | Paralel bağlı hücreler. Paketin kapasitesini belirler. 1 ile 64 arasında tam sayı. |
| Hücre Kapasitesi | mAh | 5000 | Bir hücrenin anma kapasitesi. 100 ile 200000 arasında. |

### Hücre Özellikleri {#cell-properties}

Her satırın etiketinde bir onay kutusu vardır. İşaretli değilken alan, kimyadan türetilen
değeri gösterir ve salt okunurdur. Kendi değerinizi girmek için kutuyu işaretleyin; değer
türetilenden başlar. Türetilen değere dönmek için işareti kaldırın.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Şarj Gerilimi | V | 4.20 (LiPo ve Li-Ion) | Hücrenin tam şarjdaki gerilimi. Hücrenin anma geriliminden en yüksek şarj gerilimine kadar olabilir: LiPo için 3.70 ile 4.35 V, Li-Ion için 3.60 ile 4.20 V arası. Daha düşük bir şarj gerilimi, deşarjı aynı açık devre gerilimi eğrisinin daha aşağısından başlatır. |
| Hücre Direnci (%50 Deşarj) | Ω | türetilir | Hücrenin, kullanılabilir deşarj derinliğinin yarısındaki DC direnci. Özgül direncin Ah olarak hücre kapasitesine bölümüdür: LiPo için 25.0 mΩ·Ah, Li-Ion için 55.2 mΩ·Ah. 0.00001 ile 10 Ω arasında girilebilir. |
| Sürekli C Değeri | C | 15.0 (LiPo), 10.7 (Li-Ion) | Sürekli deşarj hızı. 0.1 ile 500 arasında girilebilir. |
| Paket Kütlesi | g | türetilir | Kablo ve ambalaj dahil paket kütlesi. \(S \cdot P \cdot a \cdot C^{\,b}\) ile türetilir; \(C\), Ah olarak hücre kapasitesidir. LiPo: \(a = 28.76\) g, \(b = 0.859\). Li-Ion: \(a = 16.67\) g, \(b = 1\); bu, paketin diğer parçaları olmadan yalnızca hücrelerin kütlesidir. 1 ile 1000000 g arasında girilebilir. |

### Geometri {#geometry}

Şekil 3B Görüntüleyici'de çizilir ve bataryanın CG'sini ve ataletini verir. İtki analizlerine
girmez.

| Parametre | Birim | Açıklama |
|---|---|---|
| Paket Biçimi | — | Varsayılan **Otomatik (Kimyadan)**: LiPo için kese, Li-Ion için silindirik hücreler. Diğerleri **Kese (LiPo)**, **Silindirik (Li-Ion)** ve hiçbir şey çizmeyen **Yok**. |

Kese paket bir bloktur:

| Parametre | Birim | Açıklama |
|---|---|---|
| Uzunluk (X), Genişlik (Y), Yükseklik (Z) | mm | Paketin kütlesinden türetilir. Birini kendiniz girmek için kutusunu işaretleyin. |
| Köşe Yarıçapı | mm | Kenarların yarıçapı. Varsayılan 4. |

Silindirik paket, seri hücreleri X, paralel hücreleri Y boyunca dizilen bir hücre
ızgarasıdır:

| Parametre | Birim | Açıklama |
|---|---|---|
| Hücre Boyutu | — | **18650**, **21700** veya **26650**. Varsayılan **Otomatik (Kapasiteden)**, 3600 mAh'e kadar 18650, 6000 mAh'e kadar 21700, üstünde 26650 kullanır. |
| Hücre Çapı, Hücre Yüksekliği | mm | Hücre boyutundan türetilir. Birini kendiniz girmek için kutusunu işaretleyin. |
| Hücre Aralığı | mm | Hücrelerin arasındaki boşluk. Varsayılan 1. |
| Uzunluk (X), Genişlik (Y), Yükseklik (Z) | mm | Paketin boyutları. Salt okunur. |

### Paket Performansı {#pack-performance}

Bu değerler salt okunurdur ve yukarıdaki alanlardan hesaplanır.

| Parametre | Birim | Açıklama |
|---|---|---|
| Paket Kapasitesi | mAh | Hücre Kapasitesi × P. |
| Anma Gerilimi | V | Hücrenin anma gerilimi × S. Hücrenin anma gerilimi LiPo için 3.7 V, Li-Ion için 3.6 V'tur. |
| Tam Şarj Gerilimi | V | Şarj Gerilimi × S. |
| Kesme Gerilimi | V | Hücrenin kesme gerilimi × S. Hücrenin kesme gerilimi LiPo için 3.0 V, Li-Ion için 2.5 V'tur. |
| İç Direnç (%50 Deşarj) | Ω | Hücre Direnci × S / P. |
| En Yüksek Sürekli Akım | A | Sürekli C Değeri × Ah olarak hücre kapasitesi × P. |
| Enerji | Wh | Açık devre geriliminin kullanılabilir deşarj boyunca ortalaması × Paket Kapasitesi × S. |

### Kimya verileri {#chemistry-data}

Eklentide her kimyanın bir profil dosyası vardır. Bu dosyada deşarj derinliğine göre açık
devre gerilimi ve direnç eğrisi ile direnç, C değeri ve kütle için yukarıdaki kurallar
bulunur.

- **LiPo**: açık devre gerilimi ve direnç eğrisi, SINTEF'in Melasta SLPBA842124HV LCO kese
  hücresiyle yaptığı deşarj hızı deneyinden gelir (Clark, Guldahl, Tolchard, 2025,
  [doi:10.5281/zenodo.15077312](https://doi.org/10.5281/zenodo.15077312), CC BY 4.0).
  Özgül direnç ve C değeri aynı hücreden gelir. Paket kütlesi kuralı, 3.7 Ah ile 40 Ah
  arasındaki 26 Tattu LCO paketine %6 rms hatayla uydurulmuştur.
- **Li-Ion**: açık devre gerilimi ve direnç, R. A. McDonald'ın
  [bat-perf](https://github.com/ramcdona/bat-perf) çalışmasındaki Molicel INR-21700-P42A
  eğrilerinden gelir. Özgül direnç, C değeri ve kütle aynı hücreden ve teknik belgesinden
  (4.2 Ah, 45 A, 70 g) gelir.

## Bileşen Veritabanı {#component-database}

Motor ve pervane katalogları PyThrust paketiyle gelir. **Araçlar → Elektrikli İtki →
Bileşen Veritabanı…** ikisini de göz atmak için açar; **Motor** ve **Pervane** sayfalarındaki
düğmeler, içinden seçmek için birini açar.

Sıralamak için bir sütun başlığına tıklayın. Süzmek için arama kutusuna yazın; yazdığınız her
sözcük üreticide, adda veya kimlikte geçmelidir.

| Katalog | Sütunlar | Süzgeçler |
|---|---|---|
| Motorlar | Üretici, Model / Ad, KV (RPM/V), En Yüksek Akım (A), En Yüksek Güç (W), Kütle (g), Rm (Ω) | Arama kutusu ve üretici listesi (**Bütün Üreticiler**). Liste en çok 500 eşleşme gösterir. |
| Pervaneler | Üretici, Model, Çap (in), Çap (mm), Hatve (in), Pala Sayısı | Arama kutusu. |

Kataloglarda 129 üreticinin 7,880 motoru ve 441 APC pervanesi vardır. Her pervane kaydında
devire ve ilerleme oranına göre itki ve güç katsayılarının tablosu bulunur. Batarya kataloğu
yoktur; bataryalar kimyalarıyla tanımlanır.

Başka bir veri kümesi kullanmak için `PYTHRUST_DATA_DIR` ortam değişkenine, içinde PyThrust
biçiminde `motors` ve `propellers` alt klasörleri olan bir klasör verin.
