# Yerleşim ve Bağlama

Her bileşen bir eksen takımında durur: aracınkinde ya da bağlı olduğu bileşeninkinde.
Bu sayfa eksenleri ve birimleri, parçaların nasıl yerleştirildiğini, bağlandığını ve
Araç ağacında nasıl gösterildiğini anlatır.

## Koordinatlar ve birimler {#coordinates-and-units}

Bütün geometri tek bir sağ el eksen takımı kullanır:

| Eksen | Yön |
|---|---|
| +X | Geri, burundan kuyruğa doğru. |
| +Y | İleri bakarken sağ (sancak). Taşıyıcı yüzey +Y boyunca oluşturulur. |
| +Z | Yukarı. |

<figure>
--8<-- "docs/modeling/images/axes.tr.svg"
</figure>

Her bileşenin kendi eksen takımı vardır. Başka bir bileşene bağlı olmayan bileşen,
aracın eksen takımına yerleştirilir. **Gövde Ekle** ile oluşturulan gövdenin burnu
X = 0'dadır.

Proje uzunlukları milimetre, açıları derece, alanları desimetrekare olarak saklar.
Özellikler paneli değerleri **Düzen → Ayarlar → Birimler** altında seçilen birimlerle
gösterir. Varsayılan takım olan **Metrik (SI)** mm, dm² ve derece kullanır.

## Parçaları yerleştirme ve bağlama {#placing-and-attaching-parts}

Bir bileşeni seçin ve **Yerleşim** sekmesini açın:

![Yerleşim sekmesi, değerleri numaralı](images/transform.webp){ width="547" }

1. **Bağlı Olduğu Parça** — **Araç** ya da bu bileşenin eksen takımına yerleştirildiği
   bileşen.
2. **Bağlantı Noktası** — konumun, o bileşen üzerinde ölçülmeye başlandığı yer. Bkz.
   [Bağlantı noktaları](#anchors).
3. **Simetri** — bkz. [Simetri](#mirroring).
4. **Konum** — bileşenin başlangıç noktasının, bağlı olduğu eksen takımındaki yeri;
   her eksende en çok 100 m. Bağlantı noktası varken satırın adı **Kaydırma** olur ve
   değer o noktadan ölçülür.
5. **Dönme** — X ekseni çevresinde yuvarlanma, Y ekseni çevresinde yunuslama ve Z
   ekseni çevresinde sapma. Pozitif yunuslama burnu veya hücum kenarını kaldırır.
6. **Renk** — bileşenin 3B Görüntüleyici'deki rengi. **Varsayılan**, türünün rengine
   döndürür.

Dönmeler sapma, yunuslama, yuvarlanma sırasıyla uygulanır: \(R = R_z R_y R_x\).
Kanadın oturma açısını Dönme Y ile verin. Dönme X = 90°, bir taşıyıcı yüzeyin +Y
yönündeki açıklığını +Z'ye çevirir; örneğin dikey stabilize için.

Bileşenlerin başlangıç noktaları:

- **Gövde**: kesit konumlarının ölçüldüğü nokta.
- **Taşıyıcı yüzey**: kök profilinin hücum kenarı.
- **İtki ünitesi**: pervanenin merkezi.
- **Kontrol yüzeyi**: yerini taşıyıcı yüzeyi belirler, bu değiştirilemez.

### Bağlama {#attachment}

Başka bir bileşene bağlı bileşen, onunla birlikte taşınır ve döner. Tipik bir uçakta
parçalar gövdeye bağlanır:

```mermaid
flowchart TD
    vehicle["Araç eksen takımı"] --> fuselage["Fuselage"]
    fuselage --> wing["Main Wing"]
    fuselage --> tail["V-Tail"]
    fuselage --> propulsor["Propulsor"]
    wing --> aileron["Aileron<br/>(kontrol yüzeyi)"]
    vehicle --> battery["Battery"]
```

Bağlantıyı değiştirmek için **Bağlı Olduğu Parça** listesinden başka birini seçin.
Bileşen 3B Görüntüleyici'deki yerini korur; Studio, Konum ve Dönme değerlerini yeni
eksen takımına göre yeniden hesaplar. Bileşenler gövdelere, taşıyıcı yüzeylere,
boomlara ve podlara bağlanır. Listede bileşenin kendisi ve ona bağlı olanlar yer
almaz. Gövde her zaman **Araç**'a bağlıdır.

Bir taşıyıcı yüzeyin kökü bağlı olduğu gövdeye ulaşmıyorsa bir
[kök uzantısı](lifting-surface.md#tip-cap-and-root-extension) ekleyin.

### Bağlantı noktaları {#anchors}

**Bağlantı Noktası** **Başlangıç Noktası** iken konum, bağlı olunan bileşenin başlangıç
noktasından ölçülür. Diğer bağlantı noktaları o bileşenin üzerinde birer yerdir ve
bileşenin şekli değişince onunla birlikte yer değiştirir.

| Bağlı olduğu parça | Bağlantı noktası | Alanlar |
|---|---|---|
| Taşıyıcı yüzey | Kanat Yüzeyi | **Açıklık Ölçüsü**: **Oran** veya **Uzunluk**; kökten ölçülen **Açıklıktaki Oran** veya **Açıklıktaki Konum**; **Veter Bağlantısı**: **Hücum Kenarı**, **Veter Oranı** veya **Firar Kenarı**; **Veter Oranı**; **Dikey Taraf**: **Üst**, **Orta** veya **Alt** |
| Gövde | Gövde Burnu, Gövde Kuyruğu | — |
| Pod | Pod Burnu, Pod Kuyruğu | — |
| Pod | Pod İstasyonu | **Pod Oranı**: burunda 0, kuyrukta 1 |
| Boom | Boom İstasyonu | **Boom Oranı**: ön uçta 0, arka uçta 1 |
| XZ'ye göre simetriği olan boom veya pod | Boomlar Arası, Podlar Arası | Yalnızca taşıyıcı yüzeyler için; aşağıya bakın |

**Üst** ve **Alt**, bileşenin başlangıç noktasını yüzeyden yüksekliğinin yarısı kadar
yukarıya veya aşağıya koyar; böylece bileşen taşıyıcı yüzeye değer.

**Boomlar Arası** ve **Podlar Arası**, bir taşıyıcı yüzeyi iki kopyanın ortasındaki
düzleme yerleştirir; örneğin çift boom üzerindeki bir kuyruk:

| Alan | Açıklama |
|---|---|
| Boom Oranı, Pod Oranı | Boom veya pod boyunca istasyon. |
| Açıklık Uydurma | **Otomatik**, açıklığı iki kopya arasındaki uzaklığa uydurur. **Elle**, yüzeyin açıklığını korur. |
| Taşma | **Otomatik** iken yüzeyin kopyaları ne kadar aştığı. |
| Veter Hizası | Veterin istasyona gelen yeri: **Hücum Kenarı**, **Veter Ortası** veya **Firar Kenarı**. |

İtki ünitesinin bağlantı noktalarında başka kurallar da vardır; bkz.
[Montaj](propulsion-components.md#mounting).

### Simetri {#mirroring}

Bir taşıyıcı yüzey, boom, pod veya itki ünitesi simetrik bir çift olabilir. **Yerleşim**
sekmesinde **Simetri** değerini seçin:

| Simetri | Simetrik kopya |
|---|---|
| Tek | Yok. |
| Simetri XZ (sol ve sağ) | Aracın XZ düzlemine göre: Y, −Y olur. |
| Simetri XY (üst ve alt) | Aracın XY düzlemine göre: Z, −Z olur. |
| Simetri YZ (ön ve arka) | Aracın YZ düzlemine göre: X, −X olur. |

Bileşen neye bağlı olursa olsun düzlem her zaman aracın başlangıç noktasından geçer.
Simetriği olan bir bileşene bağlı her şeyin de aynı düzleme göre simetriği oluşur:
simetrik kanattaki boom, o boom üzerindeki pod veya itki ünitesi ve kanadın kontrol
yüzeyleri. Bunların **Simetri** değeri o düzlemi gösterir ve salt okunurdur. Birbirine
bağlı bileşenler zincirinde tek bir simetri düzlemi olur; bu yüzden Studio, zincirin
devamında seçilmiş olandan farklı bir düzlemi kabul etmez.

Bataryaların ve noktasal kütlelerin simetrik kopyası olmaz. Simetriği olan bir
bileşenin üzerindeyken kütleleri bir kez, simetri düzleminin üzerinde sayılır ve
analizler tek batarya paketi kullanır. Simetrik iki podun her birinde bir paket için
araca bağlı iki batarya ekleyin.

### Araç ağacı {#vehicle-tree}

Proje Gezgini'nde bileşenler, neye bağlı olurlarsa olsunlar doğrudan **Araç** altında
listelenir. Kontrol yüzeyleri, uç kapakları ve kök uzantıları taşıyıcı yüzeylerinin
altında listelenir ve onunla birlikte silinir. Silinen bir bileşene bağlı diğer
bileşenler, bulundukları yerde araca bağlanır.
