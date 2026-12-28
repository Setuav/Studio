# Parametrik Model

Bir projede adı olan sabitler, sayı alanlarında formüller ve kısıtlar bulunabilir.
Formüller bir alanı sabitlere ve modelin diğer kısımlarına bağlar. Kısıtlar tasarım
kurallarını denetler ve sağlanmayanları durum çubuğunda bildirir.

## Sabitler {#constants}

### Sabit ekleme {#add-a-constant}

- Araç çubuğunun **Parametreler** grubunda **Sabit Ekle**'ye tıklayın veya
- Proje Gezgini'nde **Sabitler** grubuna sağ tıklayıp **Sabit Ekle…** seçin.

Yeni sabitin adı `const_1` (sonra `const_2` ve devamı), değeri `0` olur; Özellikler
panelinde düzenleyebilmeniz için seçili gelir.

Değeri bir formül olan sabit **Denklemler** grubunda listelenir; doğrudan eklemek için
gruba sağ tıklayıp **Denklem Ekle…** seçin. İki grup da projede öyle bir sabit olunca
görünür. Kaydedilmemiş değişikliği olan sabitler vurgu rengiyle gösterilir.

### Sabitin özellikleri {#constant-properties}

**Genel** bölümünde sabitin adı ve büyüklüğü, **Değer** bölümünde değeri vardır.

| Özellik | Anlamı |
|---|---|
| **Ad** | Formüllerin sabiti andığı ad. |
| **Büyüklük** | Fiziksel büyüklük, örneğin **Alan (area)** veya **Uzunluk / Boyut (length)**. **Birimsiz (Yok)**, birimi olmadığı anlamına gelir. |
| **Değer / Formül** | Bir sayı veya `=` ile başlayan bir formül. |
| **Kullanılan Birim** | Büyüklüğün gösterim birimi. Salt okunur. |
| **Hesaplanan Değer** | Kullanılan birimdeki sonuç ya da `#ERR!` ve hata iletisi. Salt okunur. |

Büyüklük seçiliyse yazdığınız sayı o anki gösterim biriminde okunur ve büyüklüğün temel
biriminde saklanır (bkz. [Birimler](#units)). Büyüklüğü değiştirmek saklanan sayıyı
dönüştürmez.

Bir sabitin formülü başka sabitleri, bileşen özelliklerini ve hazır fonksiyonlarla
sabitleri kullanabilir.

### Adlar {#names}

Formüller adları tanımlayıcı olarak okur. Harf, rakam ve alt çizgi kullanın ve ada harfle
başlayın, örneğin `wing_area`. [Formül yazımı](#formula-syntax) altında listelenen hazır
fonksiyon ve sabitlerin adlarını kullanmayın. Studio, bir bileşende, kayıtta veya başka
bir sabitte olan adı kabul etmez.

Bir sabitin adını değiştirmek için **Ad** alanını düzenleyin. Onu kullanan formüller yeni
ada uyar.

### Sabit silme {#delete-a-constant}

Sabite sağ tıklayıp **Sil** seçin. Sabiti kullanan formüller varsa onay penceresi önce
onları listeler. Silindikten sonra o formüller hata verir.

## Sayı alanlarında formüller {#formulas-in-numeric-fields}

Özellikler panelindeki sayı alanlarının çoğuna bir sayı veya bir formül yazılabilir.
Bileşen parametreleri, noktasal kütlenin **Kütle** alanı ve taşıyıcı yüzeyin **Planform**
tablosundaki değerler bunların arasındadır.

### Formül girme {#enter-a-formula}

1. Alana tıklayın.
2. `=` ve ardından ifadeyi yazın, örneğin `=wing_area / 2`.
3. **Enter**'a basın veya alandan çıkın.

Siz yazarken Studio, o anki sözcüğe uyan sabitleri, bileşenleri, bileşen parametrelerini
ve fonksiyonları önerir. Vurgulanan öneriyi eklemek için **Tab**'a, listeyi açmak için
**Ctrl+Space**'e basın.

Alandan çıkınca hesaplanan değer yeşil görünür. Formülü ve hesaplanan değeri görmek için
imleci alanın üzerinde bekletin. Formülü düzenlemek için alana yeniden tıklayın.

Sabit bir değere dönmek için düz bir sayı yazın. Formül kaldırılır.

Sayı alanındaki bir formülün sonucu sonlu bir sayı olmalıdır. Alanın izin verilen
aralığının dışındaki bir sonuç korunur ve uyarı olarak bildirilir. Bileşenin
kullanamayacağı bir değer, örneğin bataryada 0 olan bir Paralel Sayısı, kabul edilmez:
alan son geçerli değerini korur ve hata iletisi alanın adını söyler.

### Formül yazımı {#formula-syntax}

Formülleri, Python ifadelerini hesaplayan `asteval` hesaplar.

| Öğe | Kullanılabilenler |
|---|---|
| Aritmetik | `+`, `-`, `*`, `/`, `**` (üs), `//` (tam bölme), `%` (kalan), parantezler |
| Karşılaştırma ve mantık | `<`, `<=`, `>`, `>=`, `==`, `!=`, `and`, `or`, `not` |
| Sabitler | `pi`, `e`, `g` (9.80665) |
| Trigonometri | `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2(y, x)` |
| Açı dönüşümü | `radians(deg)`, `degrees(rad)` |
| Üs ve logaritma | `sqrt`, `exp`, `log` (doğal), `log10`, `pow(x, y)` |
| Yuvarlama ve sınırlar | `abs`, `min`, `max`, `ceil`, `floor`, `round(x, n)` |

Üs için `**` kullanın: `^` üs işleci değildir. Koşullu ifadeler (`a if c else b`)
desteklenmez; bir değeri sınırlamak için `min` ve `max` kullanın. Trigonometrik
fonksiyonlar radyanla çalışır; derece olarak verilen bir açı için
`sin(radians(angle))` yazın.

### Formülde kullanılabilecek adlar {#names-a-formula-can-use}

| Örnek | Anlamı |
|---|---|
| `wing_area` | Bir proje sabiti. Sabitin adındaki `-`, `_` olarak okunur. |
| `lifting_surface` | Bir bileşen; adı küçük harfle, diğer karakterlerin yerine `_` konarak yazılır: **Main Wing**, `main_wing` olur. Adı değişince formüller güncellenir. |
| `lifting_surface.span` | Bir bileşenin özelliği. |
| `lifting_surface.sections[0].tip_chord` | Taşıyıcı yüzeyin bir bölümünün değeri. Bölümler 0'dan sayılır; `sections[0]`, Bölüm 1'dir. Başka bir bölüm eklenince, taşınınca veya silinince formüller kendi bölümlerini izler. Bölümün kendisi silinince hata gösterirler: `sections[deleted]`. |
| `fuselage.segments[0].sections[1].width` | Gövdenin bir kesitinin değeri; kesitler segmentinin içinde 0'dan sayılır. |
| `total_mass` | Bütün bileşenlerin **Kütle** toplamı, gram cinsinden. |

Bir formül, bileşen düzenleyicisindeki her sayıyı, betiklerin ve işlemlerin de kullandığı
tek adla ve düzenleyicinin gösterdiği değerle okur. Her bileşende `mass`, konum için
`position_x`, `position_y`, `position_z`, dönme için `rotation_roll`, `rotation_pitch`,
`rotation_yaw`, yerel ağırlık merkezi için `cg_x`, `cg_y`, `cg_z` vardır; bir bağlantı
noktasıyla yerleştirilenlerde ona göre kaydırma da vardır: `offset_x`, `offset_y`,
`offset_z`. Uç kapağı gibi yalnızca üzerinde olduğu parçaya şekil veren parçalarda bunlar
yoktur. Taşıyıcı yüzeyin **Planform** ve **Açılar** değerleri `area`, `span`,
`aspect_ratio`, `taper_ratio`, `root_chord`, `tip_chord`, `ave_chord`, `mac`, `sweep`,
`dihedral` ve `twist` adlarını taşır; `sections` içindeki her bölümün kendi `span`,
`root_chord`, `tip_chord`, `area`, `taper_ratio`, `aspect_ratio`, `sweep`, `dihedral` ve
`twist` değerleri, `profiles` içindeki, yani bölümlerin aralarında uzandığı istasyonların
ise `chord`, `x`, `y`, `z`, `roll` ve `twist` değerleri vardır. Gövde ve podda `length`,
`width` ve `height` bulunur; podda ayrıca `sections`, gövdede ise `segments` ve her birinin
`sections` listesi vardır. Kesitler profillerinin ölçülerini taşır, örneğin dairenin
`diameter`, elipsin `width` ve `height` değerini. Eklentilerin bir bileşene eklediği yapısal
kabuk ve sinir gibi özelliklere kimlikleriyle ulaşılır, örneğin
`main_wing_skin.thickness`. [Formül Yardımcısı](#formula-assistant) bütün adları o anki
değerleriyle listeler.

### Birimler {#units}

Formüller saklanan değerlerle çalışır. Her büyüklüğün, **Düzen → Ayarlar**'da seçilen
gösterim birimlerinden bağımsız, saklandığı bir temel birimi vardır:

| Büyüklük | Temel birim |
|---|---|
| Uzunluk | mm |
| İrtifa | m |
| Uçulan mesafe | km |
| Süre | min |
| Alan | dm² |
| Hacim | dm³ |
| Kütle | g |
| Açı | deg |
| Hız | m/s |
| Kuvvet | N |
| Güç | W |
| Batarya kapasitesi | mAh |
| Enerji | Wh |
| Atalet momenti | kg·m² |

!!! warning "Formüller temel birimleri kullanır"
    Hangi gösterim birimini seçerseniz seçin, formülün sonucu alanın temel biriminde
    saklanır. Bir **Açıklık** formülü milimetre vermelidir; bu yüzden
    `=sqrt(wing_area * wing_aspect_ratio) * 100`, dm² cinsinden bir alanı mm cinsinden
    bir açıklığa çevirir. Bileşen özellikleri de temel birimlerde okunur, örneğin
    `area` dm² cinsindendir.

Gösterim birimi yalnızca değerin nasıl gösterildiğini ve yazılan sayının nasıl okunduğunu
değiştirir.

### Formüller ne zaman hesaplanır {#when-formulas-are-evaluated}

Studio projedeki bütün formülleri şu durumlarda hesaplar:

- projedeki her değişiklikten sonra,
- bir proje açılınca,
- bir proje kaydedilmeden önce.

Başka formüllere bağlı formüller, değerler oturana kadar yeniden hesaplanır. Ardından
kanadın planform formülleri bölümlerini yeniden şekillendirir; böylece 3B Görüntüleyici ve
analizler yeni geometriyi kullanır.

```mermaid
flowchart LR
    edit["Bir değeri veya<br/>sabiti değiştirin"] --> formulas["Bütün formüller<br/>hesaplanır"]
    formulas --> derive["Geometri ve kütleler<br/>türetilir"]
    derive --> view["3B Görüntüleyici, Özellikler<br/>ve kısıtlar güncellenir"]
```

### Hatalar ve döngüler {#errors-and-cycles}

- Formülü hata veren bir alan `#REF!` ve formülü kırmızı gösterir. Hatayı görmek için
  imleci üzerinde bekletin. Alan son geçerli değerini korur.
- Hesaplanamayan bir formül girerseniz alan kırmızıya döner ve durum çubuğu hatayı
  gösterir. Formül saklanmaz.
- Birbirine döngüyle bağlı sabitler `Circular dependency: a -> b -> a` hatasını verir.
  Onları kullanan sabitler `Depends on invalid parameter` hatasını verir.
- Birbirine döngüyle bağlı bileşen alanları
  `Circular dependency: expression value does not converge` hatasını verir ve
  değişiklikten önceki değerlerini korur.

Bir formül, değerleri saklandıkları birimlerle kullanır: uzunluklar mm, alanlar dm²,
kütleler g, açılar °. Studio, birimleri birbirini tutmayan bir formül için uyarır ve
verdiği değeri korur:

- `=main_wing.mass + main_wing.span`, g ile mm'yi toplar.
- `=main_wing.area / main_wing.span`, dm²/mm verir. Bir uzunluk alanında mm elde etmek
  için 10000 ile çarpın.
- `=sin(main_wing.sweep)` için radyan gerekir:
  `sin(radians(main_wing.sweep))` kullanın.

`=fuselage.length - 210` örneğindeki gibi düz bir sayı her birime uyar. Bir sayıyla
çarpılan değer dönüştürülmüş sayılır, bu yüzden yalnızca türü denetlenir. **Büyüklük**
seçilmemiş bir sabit denetlenmez: deneysel bir katsayıya kendi sabitini verin.

Her hesaplamadan sonra durum çubuğu ilk hatayı
`Expression error at <location>: <message>` biçiminde, başka hatalar da varsa ardından
`(+N more)` ile gösterir. Durum çubuğundaki sorun göstergesi hataları ve uyarıları sayar.
Tıklayınca açılan **Sorunlar** penceresi her sorunu **Önem**, **Kaynak** (`İfade`, `Kısıt`,
`Analiz` veya `Eklenti` gibi), **Sorun** ve **İleti** sütunlarıyla listeler.

## Formül Yardımcısı {#formula-assistant}

Formül Yardımcısı, tek bir formül için daha geniş bir düzenleyicidir.

1. Bir sayı alanına, bir sabitin **Değer / Formül** alanına veya bir kısıtın **İfade**
   alanına tıklayın.
2. Araç çubuğunun **Parametreler** grubunda **Formül Yardımcısı**'na tıklayın. Düğme
   yalnızca böyle bir alan etkinken kullanılabilir.
3. Formülü düzenleyin ve alana koymak için **Tamam**'a tıklayın.

![Formül Yardımcısı, bölümleri numaralı](images/formula-assistant.webp)

1. **İfade** — formül; siz yazarken öneriler sunar, düğmeleri işleçleri ekler.
2. **Ekle** — üç sekme. Bir öğeyi imlecin olduğu yere eklemek için çift tıklayın.
    - **Bileşen Özellikleri**, her bileşeni ve özelliklerini **Değer (Temel)** ve
      **İfadedeki Adı** ile listeler. Bölümler, kesitler ve profil istasyonları klasörlerde
      toplanır.
    - **Proje Sabitleri**, her sabiti **Değer (Temel)** ve **Temel Birim** ile listeler.
    - **Matematik Fonksiyonları**, fonksiyonları ve sabitleri kısa bir açıklamayla
      listeler.
3. **Anlık Sonuç** — siz yazarken formülün sonucu ve kullandığı her adın değeri. Bir kısıt
   için **Koşul Sağlanıyor (Doğru)** veya **Koşul Sağlanmıyor (Yanlış)** gösterir.

Bir sayı alanı için başında `=` olmadan girilen formüle, **Tamam**'a tıklayınca bu işaret
eklenir.

## Kısıtlar {#constraints}

Kısıt, tasarımda doğru olması gereken, adı olan bir koşuldur, örneğin
`total_mass <= 2500`.

### Kısıt ekleme {#add-a-constraint}

- Araç çubuğunun **Parametreler** grubunda **Kısıt Ekle**'ye tıklayın veya
- Proje Gezgini'nde **Kısıtlar** grubuna sağ tıklayıp **Kısıt Ekle…** seçin.

Yeni kısıtın adı `Constraint 1` (sonra `Constraint 2` ve devamı), ifadesi başlangıçta
`total_mass > 0` olur. İfadenin yerine kendi koşulunuzu yazın. **Kısıtlar** grubu projede
bir kısıt olunca görünür.

### Kısıtın özellikleri {#constraint-properties}

**Genel** bölümünde kısıtın kimliği ve önemi vardır:

| Özellik | Anlamı |
|---|---|
| **Ad** | Ağaçta ve Sorunlar penceresinde gösterilen ad. |
| **Açıklama** | Serbest metin. |
| **Önem** | **Uyarı**, **Hata** veya **Bilgi**. |
| **Etkin** | **Evet** veya **Hayır**. Etkin olmayan kısıt denetlenmez. |

**Kural** bölümünde koşul ve sonucu vardır:

| Özellik | Anlamı |
|---|---|
| **İfade** | Bir koşul, örneğin `wing_aspect_ratio <= 10`. Formüllerle aynı adları, işleçleri ve fonksiyonları kullanır. Baştaki `=` isteğe bağlıdır. |
| **Durum** | Sonuç: **Sağlanıyor**, **Sağlanmıyor**, iletisiyle birlikte **Hata** veya **Devre Dışı**. Salt okunur. |

Bir kısıta sağ tıklayınca **Devre Dışı Bırak** / **Etkinleştir** ve **Sil** seçenekleri çıkar.

### Kısıtlar nasıl bildirilir {#how-constraints-are-reported}

Studio kısıtları projedeki her değişiklikten sonra ve proje açılınca denetler. Sağlanmayan
bir kısıt, kaynağı `Kısıt` olan, kendi önemini ve
`1863.02 g, beklenen < 1000 g (863.02 g fazla)` gibi bir iletiyi taşıyan bir sorun ekler.
İfadesi hesaplanamayan kısıt hata olarak bildirilir.

## Uygulamalı örnek {#worked-example}

Bu örnek, bir taşıyıcı yüzeyi kanat alanından ve açıklık oranından boyutlandırır.
Simetrik olan ve 1000 mm açıklık, 220 mm kök veteri, 110 mm uç veteriyle başlayan yeni bir
taşıyıcı yüzeyi, **Metrik (SI)** birim takımında kullanır.

1. **Sabit Ekle**'ye tıklayın. Özellikler panelinde **Ad** alanına `wing_area` yazın,
   **Büyüklük** için **Alan (area)** seçin, **Değer / Formül** alanına `30` yazın.
   **Hesaplanan Değer** `30 dm²` gösterir.
2. Yeniden **Sabit Ekle**'ye tıklayın. **Ad** alanına `wing_aspect_ratio`,
   **Değer / Formül** alanına `8` yazın. **Büyüklük** alanını **Birimsiz (Yok)** olarak
   bırakın.
3. Taşıyıcı yüzeyi seçin. **Parametreler** sekmesindeki **Planform** tablosunda işaretli
   satırlar belirleyici değerlerdir: yeni bir kanatta **Açıklık**, **Kök Veteri** ve
   **Uç Veteri**.
4. Bu üçünün işaretini kaldırın, ardından **Planform Alanı**, **Açıklık Oranı** ve
   **Sivrilme Oranı** satırlarını işaretleyin.
5. **Planform Alanı** için `=wing_area`, **Açıklık Oranı** için `=wing_aspect_ratio`
   girin. **Sivrilme Oranı** 0.5 değerini korur.

Kanat şu değerleri alır:

| Değer | Sonuç |
|---|---|
| Planform Alanı | 30 dm² |
| Açıklık Oranı | 8 |
| Açıklık | 1549.2 mm |
| Kök Veteri | 258.2 mm |
| Uç Veteri | 129.1 mm |

Açıklık şöyle bulunur: \( b = \sqrt{S \cdot AR} = \sqrt{30 \cdot 8}\,\mathrm{dm}
\approx 15.49\,\mathrm{dm} \).

`wing_area` sabitini seçin ve değerini `36` yapın. Studio formülleri yeniden hesaplar:
açıklık 1697.1 mm, kök veteri 282.8 mm, uç veteri 141.4 mm olur; açıklık oranı 8 kalır.

Bir sınırı denetlemek için **Kısıt Ekle**'ye tıklayın, **İfade** alanına
`wing_area >= 25 and wing_aspect_ratio <= 10` yazın ve **Önem** için **Hata** seçin. İki
koşul da sağlandığı sürece **Durum**, **Sağlanıyor** gösterir.

Belirleyici bir değerin işaretini kaldırmak formülünü de kaldırır. Planformun belirleyici
değerleri için bkz. [Taşıyıcı Yüzey](../modeling/lifting-surface.md#planform).
